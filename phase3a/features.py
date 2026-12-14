"""Causal feature calculations for a fixed-delay historical replay."""

from itertools import groupby

import numpy as np
import pandas as pd

from .sources import DAY, HOUR, SPECIES

MIN_CITY_STATIONS = 5
BULLETIN_DELAY = DAY
OTHER_POLLUTANTS = ("pm10", "no2", "so2", "nh3", "co", "ozone")
OBSERVATION_COUNTS = ("pm25_valid_hours_24h", "pm25_valid_hours_168h")
OBSERVATION_TIMES = (
    "obs_latest_eligible_end_utc",
    "pm25_latest_end_utc",
    "pm25_latest_assumed_available_at_utc",
)
DAILY_CALENDAR = (
    "bulletin_day_of_week", "bulletin_season", "bulletin_days_from_diwali",
    "public_holiday_hours", "diwali_hours", "diwali_evening_hours",
    "rush_am_hours", "rush_pm_hours",
)
HOURLY_CALENDAR = (
    "day_of_week", "season", "public_holiday", "days_from_diwali",
    "diwali_evening", "rush_am", "rush_pm",
)


def consecutive_runs(years):
    """Keep a December–January boundary only where both station-years passed."""
    for _, group in groupby(enumerate(sorted(years)), lambda pair: pair[1] - pair[0]):
        yield tuple(year for _, year in group)


def paired_ratio(frame):
    return frame.pm25 / frame.pm10.where(frame.pm10.gt(0))


def city_history(histories):
    """An hourly equal-weight network, with a pollutant-specific coverage floor."""
    station_series = {
        station: pd.concat(list(years.values())).sort_index() for station, years in histories.items()
    }
    city = {}
    for pollutant in (*SPECIES, "pm25_pm10_ratio"):
        readings = pd.concat(
            {
                sid: paired_ratio(frame) if pollutant == "pm25_pm10_ratio" else frame[pollutant]
                for sid, frame in station_series.items()
            },
            axis=1,
        )
        count = readings.count(axis=1)
        city[pollutant] = readings.median(axis=1).where(count >= MIN_CITY_STATIONS)
        if pollutant == "pm25":
            city["network_pm25_station_count_at_cutoff"] = count
    return pd.DataFrame(city).sort_index()


def hourly_feature_grid(history):
    """Represent each consecutive accepted hour, with nulls for missing readings."""
    if (history.empty or not history.index.is_unique
            or not (history.index[1:] - history.index[:-1] == HOUR).all()):
        raise ValueError("Feature calculation requires a consecutive observation segment")
    pm = history.pm25
    rolling_24 = pm.rolling(24, min_periods=18)
    rolling_168 = pm.rolling(168, min_periods=126)
    end = pd.Series(history.index.tz_convert("UTC") + HOUR, index=history.index)
    # Carry the timestamp for the age diagnostic only. Concentrations stay null.
    latest_end = end.where(pm.notna()).ffill(limit=167)
    features = {
        "pm25_at_cutoff": pm,
        "pm25_lag_24h": pm.shift(24),
        "pm25_lag_168h": pm.shift(168),
        "pm25_mean_24h": rolling_24.mean(),
        "pm25_min_24h": rolling_24.min(),
        "pm25_max_24h": rolling_24.max(),
        "pm25_std_24h": rolling_24.std(ddof=0),
        "pm25_mean_168h": rolling_168.mean(),
        "pm25_trend_6h_per_hour": (pm - pm.shift(6)) / 6,
        "pm25_valid_hours_24h": pm.rolling(24, min_periods=1).count(),
        "pm25_valid_hours_168h": pm.rolling(168, min_periods=1).count(),
        "pm25_latest_end_utc": latest_end,
        "pm25_pm10_ratio_at_cutoff": (
            history.pm25_pm10_ratio if "pm25_pm10_ratio" in history else paired_ratio(history)
        ),
    }
    for pollutant in OTHER_POLLUTANTS:
        features[f"{pollutant}_mean_24h"] = history[pollutant].rolling(24, min_periods=18).mean()
    if "network_pm25_station_count_at_cutoff" in history:
        features["network_pm25_station_count_at_cutoff"] = history.network_pm25_station_count_at_cutoff
    return pd.DataFrame(features)


def issue_snapshots(history, issue_times, delay):
    """Freeze features where interval end plus assumed delay is at most issuance."""
    issue = pd.DatetimeIndex(issue_times).tz_convert("UTC")
    if delay < pd.Timedelta(0) or delay % HOUR != pd.Timedelta(0):
        raise ValueError("Observation delay must be a nonnegative whole number of hours")
    eligible_end = issue - delay
    anchors = (eligible_end - HOUR).tz_convert(history.index.tz)
    frame = hourly_feature_grid(history).reindex(anchors)
    frame.index = pd.Index(issue, name="issue_time_utc")
    frame["obs_latest_eligible_end_utc"] = eligible_end
    latest = frame.pm25_latest_end_utc
    frame["pm25_latest_assumed_available_at_utc"] = latest + delay
    frame["pm25_age_hours"] = (frame.index - latest) / HOUR
    if frame.pm25_latest_assumed_available_at_utc.gt(issue).any():
        raise ValueError("Observation used before the assumed availability time")
    for key in (*OBSERVATION_COUNTS, "network_pm25_station_count_at_cutoff"):
        if key in frame:
            frame[key] = frame[key].fillna(0).astype("UInt8")
    return frame


def attach_bulletin_lags(daily, bulletin):
    frame = daily.copy()
    for lag in (2, 7):
        previous_end = frame.window_end_ist - lag * DAY
        eligible = previous_end + BULLETIN_DELAY <= frame.issue_time_utc
        frame[f"aqi_lag_{lag}d"] = bulletin.reindex(previous_end).array
        frame[f"aqi_lag_{lag}d"] = frame[f"aqi_lag_{lag}d"].where(eligible)
    return frame


def daily_product(calendar, bulletin, network, delay):
    keys = ["issue_time_utc", "bulletin_date_ist", "window_start_ist", "window_end_ist"]
    daily = attach_bulletin_lags(calendar[[*keys, *DAILY_CALENDAR]], bulletin)
    snapshot = issue_snapshots(network, daily.issue_time_utc, delay)
    # Attach the official outcome only after producing the issue-time predictors.
    daily = daily.merge(snapshot, on="issue_time_utc", validate="one_to_one")
    daily["target_national_aqi"] = bulletin.reindex(daily.window_end_ist).array
    return daily


def station_product(calendar, year_frames, sid, coordinates, delay):
    keys = ["issue_time_utc", "interval_start_ist", "interval_end_ist"]
    products = []
    for run in consecutive_runs(year_frames):
        history = pd.concat([year_frames[year] for year in run])
        target = calendar.loc[calendar.interval_start_ist.dt.year.isin(run), [*keys, *HOURLY_CALENDAR]]
        issue_times = target.issue_time_utc.drop_duplicates()
        snapshot = issue_snapshots(history, issue_times, delay)
        target = target.merge(snapshot, on="issue_time_utc", validate="many_to_one")
        target["station_id"] = sid
        target["latitude"], target["longitude"] = coordinates.get(sid, (np.nan, np.nan))
        target["lead_hours"] = ((target.interval_start_ist - target.issue_time_utc) / HOUR).astype("uint8")
        target["target_pm25"] = history.pm25.reindex(target.interval_start_ist).array
        products.append(target)
    return pd.concat(products, ignore_index=True)
