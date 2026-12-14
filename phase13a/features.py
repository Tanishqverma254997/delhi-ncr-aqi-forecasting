"""Project measured inputs without loading any historical target rows."""

from datetime import date

import numpy as np
import pandas as pd

from phase2.common import ROOT
from phase2d.calendar_features import hour_features
from phase3a.features import (
    DAILY_CALENDAR,
    HOURLY_CALENDAR,
    MIN_CITY_STATIONS,
    attach_bulletin_lags,
    city_history,
    issue_snapshots,
)
from phase3a.sources import ZONE, checked, read_json
from phase3b.features import integrate
from phase4.design import DAILY, HOURLY
from phase6a.contracts import IST, schedule_for
from phase7.data import _verify_weather_alignment
from phase9.config import load_frozen_models

from .collect import COORDS, HOUR, NAMES

# GNCTD general holidays, notification 53/812/GAD/CN/2025 and the 13 Dec amendment.
# The 2027 source is DoPT 12/2/2023-JCA, Annexure I (Delhi central offices).
# Notice dates enter the model at the following IST midnight, as in Phase 2D.
DIWALI = {2026: date(2026, 11, 8), 2027: date(2027, 10, 29)}
DELHI_CENTRAL_2027 = {
    (1, 26): "Republic Day",
    (3, 10): "Id-ul-Fitr",
    (3, 23): "Holi",
    (3, 26): "Good Friday",
    (4, 15): "Ram Navami",
    (4, 19): "Mahavir Jayanti",
    (5, 17): "Bakrid",
    (5, 20): "Buddha Purnima",
    (6, 16): "Muharram",
    (8, 15): "Independence Day and Milad-un-Nabi",
    (8, 25): "Janmashtami",
    (10, 2): "Gandhi Jayanti",
    (10, 9): "Dussehra",
    (10, 29): "Diwali",
    (11, 14): "Guru Nanak Jayanti",
    (12, 25): "Christmas",
}
HOLIDAYS = {
    DIWALI[2026]: date(2025, 12, 5),
    date(2026, 12, 25): date(2025, 12, 5),
    date(2026, 12, 14): date(2026, 12, 14),
    **{date(2027, m, d): date(2026, 7, 17) for m, d in DELHI_CENTRAL_2027},
}


def calendar(target):
    day = schedule_for(DAILY, target)
    hours = schedule_for(HOURLY, target)
    issue = day.issue
    if not date(2026, 12, 1) <= issue.astimezone(IST).date() < target <= date(2027, 12, 31):
        raise ValueError("Update the reviewed Delhi calendar for this issue and target")

    def flags(start):
        result = hour_features(start, issue, HOLIDAYS, DIWALI)
        # Phase 2D masks public_holiday outside 2023–25. Apply its eligibility
        # rule on the new ledger without extending the historical release.
        d = start.date()
        result["public_holiday"] = int(d in HOLIDAYS and HOLIDAYS[d] <= issue.astimezone(IST).date())
        return result

    hourly = pd.DataFrame([flags(t) for t in hours.starts])[list(HOURLY_CALENDAR)]
    hourly["issue_time_utc"] = pd.Timestamp(issue)
    hourly["interval_start_ist"] = pd.DatetimeIndex(hours.starts).tz_convert(ZONE)
    hourly["interval_end_ist"] = pd.DatetimeIndex(hours.ends).tz_convert(ZONE)
    hourly["lead_hours"] = np.arange(2, 26, dtype="uint8")
    window = [flags(day.starts[0] + i * HOUR) for i in range(24)]
    row = {f"bulletin_{k}": hourly[k].iloc[0] for k in ("day_of_week", "season", "days_from_diwali")}
    row.update(
        {
            k + "_hours": sum(r[k] for r in window)
            for k in ("public_holiday", "diwali", "diwali_evening", "rush_am", "rush_pm")
        }
    )
    daily = pd.DataFrame([row])[list(DAILY_CALENDAR)]
    daily["window_start_ist"] = pd.Timestamp(day.starts[0]).tz_convert(ZONE)
    daily["window_end_ist"] = pd.Timestamp(day.ends[0]).tz_convert(ZONE)
    daily["issue_time_utc"] = pd.Timestamp(issue)
    return daily, hourly


def schemas():
    release = ROOT / "phase10/releases/phase10a-v1.json"
    sha = release.with_suffix(".sha256").read_text().strip()
    checked(release, sha)
    models = read_json(release)["models"]
    for key, spec in load_frozen_models().items():
        for delay in (3, 6):
            entry = models[f"{key}_{delay}h"]
            if entry["features"] != list(spec.features) or (
                spec.product == HOURLY and set(entry["categories"]["station_id"]) != set(NAMES)
            ):
                raise ValueError("Inconsistent frozen model schema")
    return models, sha


def snapshots(histories, issue, delay):
    if delay not in (3, 6):
        raise ValueError("Invalid sensor delay")
    # Do not retain replay's hypothetical availability clock as a receipt.
    return (
        pd.concat({sid: issue_snapshots(h, [issue], delay * HOUR) for sid, h in histories.items()})
        .droplevel(1)
        .drop(columns="pm25_latest_assumed_available_at_utc")
    )


def frames(target, delay, histories, sites, bulletin, wx_daily, wx_hourly, models):
    if len(sites) < MIN_CITY_STATIONS:
        raise ValueError("Insufficient city network")
    issue = schedule_for(DAILY, target).issue
    daily, hourly = calendar(target)
    network = city_history({sid: {target.year: histories[sid]} for sid in sorted(sites)})
    city = issue_snapshots(network, [issue], delay * HOUR).drop(
        columns="pm25_latest_assumed_available_at_utc"
    )
    daily = attach_bulletin_lags(daily, bulletin).merge(city, on="issue_time_utc", validate="one_to_one")
    stats = snapshots(histories, issue, delay)
    hourly = pd.concat(
        [hourly.assign(station_id=sid, latitude=y, longitude=x) for sid, (y, x) in COORDS.items()],
        ignore_index=True,
    )
    hourly = hourly.merge(stats, left_on="station_id", right_index=True, validate="many_to_one")
    joined = {
        DAILY: integrate(daily, pd.DataFrame([wx_daily]), DAILY),
        HOURLY: integrate(hourly, wx_hourly, HOURLY),
    }
    for product, frame in joined.items():
        _verify_weather_alignment(frame, product)
        for col in frame.select_dtypes(include=["float64"]):
            frame[col] = frame[col].astype("float32")
        prefix = "daily" if product == DAILY else "hourly"
        for role in ("point", "warning"):
            spec = models[f"{prefix}_{role}_{delay}h"]
            x = frame[spec["features"]]
            if any(not x[k].isin(levels).all() for k, levels in spec["categories"].items()):
                raise ValueError("Unknown model category")
            numeric = x.drop(columns=list(spec["categories"]))
            if (
                not all(pd.api.types.is_numeric_dtype(t) for t in numeric.dtypes)
                or np.isinf(numeric.to_numpy(dtype=float, na_value=np.nan)).any()
            ):
                raise ValueError("Invalid numeric predictor")
    return joined, stats
