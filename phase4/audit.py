"""Independently check the frozen feature values and the two national coverage counts.

This is a release integrity check. It never fits a model or scores forecasts.
"""

import argparse
import json
import warnings

import numpy as np
import pandas as pd

from phase2.common import ROOT, SPECIES
from phase3a.access import add_holdout_access_flag, require_full_release_access
from phase3a.sources import (
    DAY, EXPERIMENTAL, HOUR, checked, load_bulletin, load_calendar, load_observations,
)
from .design import DAILY, HOURLY, TARGET, model_inputs, release


def reconcile(*, allow_holdout_labels=False):
    require_full_release_access(allow_holdout_labels)
    census = ROOT / "reports/meteorology/CENSUS_DATES.csv"
    census_hash = json.loads(census.with_name("CENSUS_RESULTS.json").read_bytes())["csv_sha256"]
    checked(census, census_hash)
    ledger = pd.read_csv(census)
    days = pd.to_datetime(ledger.loc[ledger.full_pm_06.isin(["L", "S", "G", "N"]), "issue_date"]) + DAY
    selected = days[days.dt.year.between(2023, 2025)].dt.strftime("%Y-%m-%d")
    labels = pd.read_parquet(EXPERIMENTAL / "bulletin_aqi_v1/delhi_daily.parquet").set_index("date_ist")
    labels = labels.loc[selected]
    old = labels.verification_status.eq("national_verified") & labels.national_aqi.notna()
    new = labels.verification_status.isin(["national_verified", "national_verified_visual"])
    if (len(labels), old.sum(), new.sum()) != (1096, 1093, 1095) or not new.equals(labels.national_aqi.notna()):
        raise ValueError("Coverage discrepancy differs from the audited release")
    expected = {"2023-01-08": (5, 371), "2023-11-15": (4, 398)}
    difference = labels.loc[old != new]
    if difference.index.tolist() != list(expected) or labels.index[~new].tolist() != ["2025-01-01"]:
        raise ValueError("Unexpected national label dates")
    for day, row in difference.iterrows():
        checked(EXPERIMENTAL / f"historical_evidence/pdf/{day}.pdf", row.document_sha256)
        if (row.document_page, row.national_aqi) != expected[day] or row.published_category != "Very Poor":
            raise ValueError(f"National value disagrees with visually audited original: {day}")


def equal(actual, expected, column):
    np.testing.assert_allclose(np.asarray(actual, dtype=float), np.asarray(expected, dtype=float),
                               rtol=2e-6, atol=1e-5, equal_nan=True, err_msg=column)


def audit_snapshot(rows, history, delay):
    """Gather exact clock slots by key and reduce each issue separately."""
    issues = pd.DatetimeIndex(rows.issue_time_utc)
    cutoff = issues - delay * HOUR
    np.testing.assert_array_equal(rows.obs_latest_eligible_end_utc, cutoff)
    starts = cutoff - HOUR
    times = starts.as_unit("ns").asi8[:, None] - np.arange(169) * HOUR.value
    positions = history.index.get_indexer(pd.to_datetime(times.ravel(), utc=True)).reshape(times.shape)

    def slots(key):
        values = np.append(history[key].to_numpy(dtype=float), np.nan)
        return values[positions]  # -1 selects the appended missing slot

    pm = slots("pm25")
    recent, week = pm[:, :24], pm[:, :168]
    count = np.isfinite(recent).sum(axis=1)
    count_week = np.isfinite(week).sum(axis=1)
    age = np.isfinite(week).argmax(axis=1) + delay
    expected_age = np.where(count_week > 0, age, np.nan)
    calculated = dict(
        pm25_at_cutoff=pm[:, 0], pm25_lag_24h=pm[:, 24], pm25_lag_168h=pm[:, 168],
        pm25_age_hours=expected_age, pm25_valid_hours_24h=count, pm25_valid_hours_168h=count_week,
        pm25_trend_6h_per_hour=(pm[:, 0] - pm[:, 6]) / 6,
        pm25_pm10_ratio_at_cutoff=slots("ratio")[:, 0],
    )
    expected_end = issues - pd.to_timedelta(expected_age, unit="h")
    pd.testing.assert_index_equal(pd.DatetimeIndex(rows.pm25_latest_end_utc), expected_end, check_names=False)
    pd.testing.assert_index_equal(pd.DatetimeIndex(rows.pm25_latest_assumed_available_at_utc),
                                  expected_end + delay * HOUR, check_names=False)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-missing windows are intentional
        for stat in ("mean", "min", "max", "std"):
            value = getattr(np, "nan" + stat)(recent, axis=1)
            calculated[f"pm25_{stat}_24h"] = np.where(count >= 18, value, np.nan)
        calculated["pm25_mean_168h"] = np.where(count_week >= 126, np.nanmean(week, axis=1), np.nan)
        for key in SPECIES[1:]:
            recent = slots(key)[:, :24]
            calculated[f"{key}_mean_24h"] = np.where(
                np.isfinite(recent).sum(axis=1) >= 18, np.nanmean(recent, axis=1), np.nan)
    if "network_count" in history:
        calculated["network_pm25_station_count_at_cutoff"] = np.nan_to_num(slots("network_count")[:, 0])
    for key, values in calculated.items():
        equal(rows[key], values, key)
    return list(calculated)


def audit(*, allow_holdout_labels=False):
    require_full_release_access(allow_holdout_labels)
    provenance = {}
    daily_cal, hourly_cal = load_calendar(provenance)
    national = load_bulletin(provenance, allow_holdout_labels=allow_holdout_labels)
    stations, coordinates = load_observations(provenance, allow_holdout_labels=allow_holdout_labels)
    reconcile(allow_holdout_labels=allow_holdout_labels)
    by_station = {}
    for sid, years in stations.items():
        frame = pd.concat(years.values()).sort_index()
        frame["ratio"] = frame.pm25 / frame.pm10.where(frame.pm10 > 0)
        by_station[sid] = frame
    panel = pd.concat(by_station, names=["station", "start"])
    hourly = panel.groupby(level="start")
    city = hourly.median().where(hourly.count() >= 5)
    city["network_count"] = hourly.pm25.count()
    for delay in (3, 6):
        base, manifest = release(delay)
        if manifest["source_sha256"] != provenance:
            raise ValueError("Release input inventory differs")
        for name in (DAILY, HOURLY):
            entry = manifest["products"][name]
            path = base / f"{name}.parquet"
            checked(path, entry["sha256"])
            rows = pd.read_parquet(path)
            features = set(model_inputs(rows, entry))
            if name == DAILY:
                derived = audit_snapshot(rows, city, delay)
                for lag in (2, 7):
                    ref = rows.window_end_ist - lag * DAY
                    if (ref + DAY > rows.issue_time_utc).any():
                        raise ValueError("Unavailable bulletin")
                    key = f"aqi_lag_{lag}d"
                    equal(rows[key], national.reindex(ref), key)
                    derived.append(key)
                equal(rows[TARGET[name]], national.reindex(rows.window_end_ist), TARGET[name])
                for col in ["issue_time_utc", "bulletin_date_ist", "window_start_ist", "window_end_ist",
                            *sorted(features-set(derived))]:
                    pd.testing.assert_series_equal(rows[col], daily_cal[col], check_dtype=False)
            else:
                if set(rows.station_id) != set(stations):
                    raise ValueError("Station inventory mismatch")
                for sid, part in rows.groupby("station_id"):
                    year_rows = part.interval_start_ist.dt.year
                    if set(year_rows) != set(stations[sid]):
                        raise ValueError(f"Station-year inventory mismatch: {sid}")
                    for year, year_frame in stations[sid].items():
                        grid = part.loc[year_rows == year]
                        np.testing.assert_array_equal(grid.interval_start_ist, year_frame.index)
                        equal(grid[TARGET[name]], year_frame.pm25, TARGET[name])
                        # History for a January issue stops at the first unaccepted prior year.
                        first = year
                        while first-1 in stations[sid]:
                            first -= 1
                        history = by_station[sid].loc[str(first):str(year)]
                        snaps = grid.iloc[::24]
                        derived = audit_snapshot(snaps, history, delay)
                        for key in (*derived, "pm25_latest_end_utc", "obs_latest_eligible_end_utc",
                                    "pm25_latest_assumed_available_at_utc"):
                            pd.testing.assert_series_equal(grid[key].reset_index(drop=True),
                                snaps[key].repeat(24).reset_index(drop=True))
                        cal = hourly_cal.loc[hourly_cal.interval_start_ist.dt.year == year]
                        for key in ["issue_time_utc", "interval_end_ist",
                                    *sorted(features-set(derived)-{"station_id","latitude","longitude","lead_hours"})]:
                            pd.testing.assert_series_equal(grid[key].reset_index(drop=True),
                                                         cal[key].reset_index(drop=True), check_dtype=False)
                        equal(grid.lead_hours, (grid.interval_start_ist-grid.issue_time_utc)/HOUR, "lead")
                        lat, lon = coordinates.get(sid, (np.nan, np.nan))
                        equal(grid.latitude, lat, "latitude")
                        equal(grid.longitude, lon, "longitude")
            print(f"Audited {delay} h {name}: {len(rows):,} rows, {len(features)} allowed features", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_holdout_access_flag(parser)
    args = parser.parse_args()
    try:
        require_full_release_access(args.allow_holdout_labels)
    except PermissionError as exc:
        parser.error(str(exc))
    audit(allow_holdout_labels=args.allow_holdout_labels)


if __name__ == "__main__":
    main()
