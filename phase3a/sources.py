"""Read and validate the frozen inputs to the Phase 3A replay."""

from collections import defaultdict
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from phase2.common import ROOT, SPECIES, ZONE, digest
from .access import require_full_release_access

PHASE = Path(__file__).resolve().parent
EXPERIMENTAL = ROOT / "data/experimental"
HISTORICAL = ROOT / "historical/manifests"
CALENDAR = ROOT / "phase2d/data/calendar"
YEARS = (2023, 2024, 2025)
HOUR = pd.Timedelta(hours=1)
DAY = pd.Timedelta(days=1)
COORDINATE_SHA256 = "80a50a9b24ee22a4cdc473ea712b86b75be324fde86bb29335831a56c536b9bf"


def local_grid(first, last, frequency):
    return pd.date_range(first, last, freq=frequency, tz=ZONE, inclusive="left")


def read_json(path):
    return json.loads(path.read_bytes())


def checked(path, expected):
    actual = digest(path)
    if actual != expected:
        raise ValueError(f"Source hash mismatch: {path}")
    return actual


def parquet_columns(path, columns):
    return pq.ParquetFile(path).read(columns, use_threads=False).to_pandas(
        ignore_metadata=True
    )


def unknown_receipts(frame, source):
    # v2/v1 have no measured receipt times. Fail closed if a new vintage arrives.
    if frame.available_at_utc.notna().any():
        raise ValueError(f"Measured receipt times require a new policy: {source}")


def check_clock(actual, expected, description):
    actual = pd.DatetimeIndex(actual)
    expected = pd.DatetimeIndex(expected)
    if actual.tz is None or expected.tz is None or not actual.tz_convert("UTC").equals(
        expected.tz_convert("UTC").as_unit(actual.unit)
    ):
        raise ValueError(f"Incorrect {description}")


def release_manifest(version, provenance):
    path = HISTORICAL / f"{version}.json"
    base = EXPERIMENTAL / version
    provenance[path.relative_to(ROOT).as_posix()] = checked(
        base / "manifest.json", digest(path)
    )
    manifest = read_json(path)
    if manifest["version"] != version:
        raise ValueError(f"Incorrect release version: {path}")
    return base, manifest


def load_calendar(provenance):
    manifest_path = CALENDAR / "manifest.json"
    manifest = read_json(manifest_path)
    provenance[manifest_path.relative_to(ROOT).as_posix()] = digest(manifest_path)
    ledger = ROOT / "phase2d/delhi_holidays.csv"
    provenance[ledger.relative_to(ROOT).as_posix()] = checked(
        ledger, manifest["holiday_ledger_sha256"]
    )
    daily_days = local_grid("2023", "2026", "D")
    hours = local_grid("2023", "2026", "h")
    products = []
    for name, starts, bounds in (
        ("daily_aqi", daily_days, ("window_start_ist", "window_end_ist")),
        ("hourly_pm25", hours, ("interval_start_ist", "interval_end_ist")),
    ):
        path = CALENDAR / f"{name}.csv"
        entry = manifest["files"][path.name]
        provenance[path.relative_to(ROOT).as_posix()] = checked(path, entry["sha256"])
        frame = pd.read_csv(path, dtype={"bulletin_date_ist": "string"})
        if len(frame) != entry["rows"]:
            raise ValueError(f"Incorrect calendar length: {path}")
        frame["issue_time_utc"] = pd.to_datetime(frame.issue_time_utc, utc=True)
        for col in bounds:
            frame[col] = pd.to_datetime(frame[col], utc=True).dt.tz_convert(ZONE)
        issue = starts.normalize() - 2 * HOUR
        check_clock(frame.issue_time_utc, issue, f"{name} issue times")
        if name == "daily_aqi":
            np.testing.assert_array_equal(frame.bulletin_date_ist, starts.strftime("%Y-%m-%d"))
            check_clock(frame.window_end_ist, starts + 16 * HOUR, "bulletin window ends")
            check_clock(frame.window_start_ist, starts - 8 * HOUR, "bulletin window starts")
        else:
            np.testing.assert_array_equal(frame.hour, starts.hour)
            check_clock(frame.interval_start_ist, starts, "PM2.5 interval starts")
            check_clock(frame.interval_end_ist, starts + HOUR, "PM2.5 interval ends")
        products.append(frame)
    return tuple(products)


def load_bulletin(provenance, *, allow_holdout_labels=False):
    require_full_release_access(allow_holdout_labels)
    base, manifest = release_manifest("bulletin_aqi_v1", provenance)
    path = base / "delhi_daily.parquet"
    provenance[path.relative_to(ROOT).as_posix()] = checked(path, manifest["files"][path.name])
    frame = parquet_columns(
        path, ["date_ist", "national_aqi", "window_start_ist", "window_end_ist",
               "verification_status", "available_at_utc"]
    )
    unknown_receipts(frame, path)
    days = local_grid("2016", "2026", "D")
    np.testing.assert_array_equal(frame.date_ist, days.strftime("%Y-%m-%d"))
    check_clock(frame.window_end_ist, days + 16 * HOUR, "national bulletin ends")
    check_clock(frame.window_start_ist, days - 8 * HOUR, "national bulletin starts")
    verified = frame.verification_status.isin(["national_verified", "national_verified_visual"])
    if (len(frame) != manifest["rows"] or int(verified.sum()) != manifest["verified"]
            or not verified.equals(frame.national_aqi.notna())
            or not frame.loc[verified, "national_aqi"].between(0, 500).all()):
        raise ValueError("Invalid national AQI labels")
    return frame.set_index("window_end_ist").national_aqi.astype("Int16")


def load_coordinates(names, provenance):
    path = PHASE / "stations.json"
    provenance[path.relative_to(ROOT).as_posix()] = checked(path, COORDINATE_SHA256)
    records = read_json(path)["stations"]
    coords = {}
    for record in records:
        sid = record["id"]
        lat, lon = record["latitude"], record["longitude"]
        name = f"{record['name']} - {record['agency']}"
        if (sid in coords or name != names.get(sid)
                or not (28.3 <= lat <= 29 and 76.8 <= lon <= 77.5)
                or record["page"] < 1):
            raise ValueError(f"Invalid directory coordinate mapping: {sid}")
        coords[sid] = (lat, lon)
    return coords


def load_observations(provenance, *, allow_holdout_labels=False):
    require_full_release_access(allow_holdout_labels)
    base, manifest = release_manifest("observations_v2", provenance)
    verification = HISTORICAL / "station-verification.json"
    quarantine = HISTORICAL / "quarantine.json"
    for path in (verification, quarantine):
        provenance[path.relative_to(ROOT).as_posix()] = digest(path)
    groups = read_json(verification)["groups"]
    accepted = {(g["id"], g["year"]): g["name"].strip() for g in groups
                if g["mapping"] == "local_start" and g["year"] in YEARS}
    excluded = {(g["id"], g["year"]) for g in read_json(quarantine)}
    partitions = {f"hourly/{sid}_{year}.parquet" for sid, year in accepted}
    released = {key for key in manifest["files"]
                if key.startswith("hourly/") and Path(key).stem.rsplit("_", 1)[-1]
                in {str(year) for year in YEARS}}
    if accepted.keys() & excluded or partitions != released:
        raise ValueError("Hourly partitions differ from the accepted station-year inventory")

    histories = defaultdict(dict)
    names = {}
    for (sid, year), name in sorted(accepted.items()):
        key = f"hourly/{sid}_{year}.parquet"
        path = base / key
        provenance[path.relative_to(ROOT).as_posix()] = checked(path, manifest["files"][key])
        if names.setdefault(sid, name) != name:
            raise ValueError(f"Station identity changed: {sid}")
        frame = parquet_columns(
            path, ["station_id", "start_ist", "start_utc", "end_utc",
                   "available_at_utc", *SPECIES, *(f"{p}_n" for p in SPECIES)]
        )
        unknown_receipts(frame, key)
        starts = pd.DatetimeIndex(frame.start_ist)
        if (not frame.station_id.eq(sid).all() or not len(starts)
                or not (starts.year == year).all() or (starts != starts.floor("h")).any()
                or starts.has_duplicates or not starts.is_monotonic_increasing):
            raise ValueError(f"Invalid observation keys: {key}")
        check_clock(frame.start_utc, starts, f"{key} starts")
        check_clock(frame.end_utc, starts + HOUR, f"{key} ends")
        for pollutant in SPECIES:
            reading, count = frame[pollutant], frame[f"{pollutant}_n"]
            if (not count.between(0, 4).all() or not reading.notna().equals(count.ge(3))
                    or not (np.isfinite(reading.dropna()) & reading.dropna().ge(0)).all()):
                raise ValueError(f"Invalid released {pollutant} values: {key}")
        full_year = local_grid(str(year), str(year + 1), "h")
        histories[sid][year] = frame.set_index("start_ist")[SPECIES].reindex(full_year)
    return histories, load_coordinates(names, provenance)
