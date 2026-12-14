"""Build or verify the immutable Phase 3A datasets with pinned local inputs."""

import argparse
import json
from pathlib import Path
import platform
import tempfile
from time import perf_counter, process_time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import tzdata

from .access import add_holdout_access_flag, require_full_release_access
from .features import (
    BULLETIN_DELAY,
    MIN_CITY_STATIONS,
    OBSERVATION_TIMES,
    city_history,
    daily_product,
    station_product,
)
from .sources import (
    EXPERIMENTAL,
    HOUR,
    checked,
    digest,
    load_bulletin,
    load_calendar,
    load_observations,
)

DAILY_KEYS = ("issue_time_utc", "bulletin_date_ist", "window_start_ist", "window_end_ist")
HOURLY_KEYS = ("issue_time_utc", "interval_start_ist", "interval_end_ist")
HOURLY_ORDER = ("issue_time_utc", "station_id", "interval_start_ist")
PRODUCTS = ("daily_aqi", "hourly_pm25")


def peak_rss_bytes():
    if platform.system() != "Windows":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if platform.system() == "Darwin" else peak * 1024

    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD
    ]
    if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.PeakWorkingSetSize


def validate_frames(daily, hourly, delay):
    for frame in (daily, hourly):
        if not frame.obs_latest_eligible_end_utc.eq(frame.issue_time_utc - delay).all():
            raise ValueError("Observation cutoff does not match issue time minus delay")
        latest_available = frame.pm25_latest_assumed_available_at_utc
        if (latest_available.gt(frame.issue_time_utc).any()
                or not latest_available.equals(frame.pm25_latest_end_utc + delay)):
            raise ValueError("Observation availability exceeds issue time")
    if len(daily) != 1096 or daily.duplicated("issue_time_utc").any():
        raise ValueError("Expected one national AQI target per date")
    if (hourly.duplicated(["station_id", "interval_start_ist"]).any()
            or len(hourly) % 24
            or not (hourly.lead_hours.to_numpy().reshape(-1, 24) == np.arange(2, 26)).all()):
        raise ValueError("Expected 24 unique, ordered leads per station and issue")
    group = hourly.groupby(["station_id", "issue_time_utc"], sort=False)
    sizes = group.size()
    if not sizes.eq(24).all():
        raise ValueError("Incomplete forecast issue")
    obs_features = [c for c in hourly if c.startswith(("pm25_", "obs_")) or c.endswith("_mean_24h")]
    if group[obs_features].nunique(dropna=False).gt(1).any().any():
        raise ValueError("Observational features must be fixed across leads")


def write_product(frame, name, keys, target, year, folder):
    metadata = [*keys, *OBSERVATION_TIMES]
    features = [column for column in frame if column not in (*metadata, target)]
    frame = frame[[*metadata, *features, target]].copy()
    for column in features:
        if frame[column].dtype == "float64":
            frame[column] = frame[column].astype("float32")
    path = folder / f"{name}.parquet"
    table = pa.Table.from_pandas(frame, preserve_index=False)
    pq.write_table(table, path, compression="zstd", compression_level=3, row_group_size=65536)

    def coverage(group):
        return {"rows": int(group["size"]), "targets": int(group["count"])}

    by_year = frame[target].groupby(year).agg(["size", "count"])
    summary = {
        **coverage(frame[target].agg(["size", "count"])),
        "coverage_by_target_year": {str(k): coverage(v) for k, v in by_year.iterrows()},
        "columns": {field.name: str(field.type) for field in table.schema},
        "feature_columns": features,
        "metadata_columns": metadata,
        "target_column": target,
        "null_count_by_column": frame.isna().sum().to_dict(),
        "sha256": digest(path),
        "bytes": path.stat().st_size,
    }
    if "station_id" in frame:
        by_station_year = frame[target].groupby([frame.station_id, year]).agg(["size", "count"])
        summary["coverage_by_station_year"] = {
            f"{sid}/{station_year}": coverage(v) for (sid, station_year), v in by_station_year.iterrows()
        }
    return summary


def build_into(folder, delay_hours, *, allow_holdout_labels=False):
    require_full_release_access(allow_holdout_labels)
    provenance = {}
    daily_calendar, hourly_calendar = load_calendar(provenance)
    bulletin = load_bulletin(provenance, allow_holdout_labels=allow_holdout_labels)
    histories, coordinates = load_observations(provenance, allow_holdout_labels=allow_holdout_labels)
    network = city_history(histories)
    delay = delay_hours * HOUR
    daily = daily_product(daily_calendar, bulletin, network, delay)
    hourly = (
        pd.concat([station_product(hourly_calendar, frames, sid, coordinates, delay)
                   for sid, frames in histories.items()], ignore_index=True)
        .sort_values(list(HOURLY_ORDER), ignore_index=True)
    )
    validate_frames(daily, hourly, delay)
    daily_year = daily.window_end_ist.dt.year
    hourly_year = hourly.interval_start_ist.dt.year
    products = {
        "daily_aqi": write_product(daily, "daily_aqi", DAILY_KEYS, "target_national_aqi", daily_year, folder),
        "hourly_pm25": write_product(hourly, "hourly_pm25", HOURLY_KEYS, "target_pm25", hourly_year, folder),
    }
    manifest = {
        "version": "phase3a_v1",
        "scenario": "default" if delay_hours == 3 else "longer_delay",
        "target_dates_ist": ["2023-01-01", "2025-12-31"],
        "latency": {
            "historical_receipt_timestamps_known": False,
            "station_delay_hours_after_interval_end": delay_hours,
            "bulletin_delay_hours_after_window_end": BULLETIN_DELAY / HOUR,
            "availability_rule": "assumed available timestamp <= issue time",
        },
        "city_minimum_stations_per_pollutant_hour": MIN_CITY_STATIONS,
        "accepted_station_years": sum(map(len, histories.values())),
        "stations": len(histories),
        "stations_with_directory_coordinates": len(coordinates),
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "pyarrow": pa.__version__,
            "tzdata": tzdata.__version__,
        },
        "source_sha256": provenance,
        "products": products,
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8", newline="\n",
    )
    return manifest


def publish_or_verify(stage, final, manifest):
    try:
        stage.rename(final)
        return "published"
    except OSError:
        if not final.is_dir():
            raise
    if (stage / "manifest.json").read_bytes() != (final / "manifest.json").read_bytes():
        raise ValueError(f"Existing release differs: {final}")
    for name in PRODUCTS:
        checked(final / f"{name}.parquet", manifest["products"][name]["sha256"])
    return "reproduced"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-hours", type=int, choices=(3, 6), default=3)
    add_holdout_access_flag(parser)
    args = parser.parse_args()
    try:
        require_full_release_access(args.allow_holdout_labels)
    except PermissionError as exc:
        parser.error(str(exc))
    final = EXPERIMENTAL / ("phase3a_v1" if args.delay_hours == 3 else "phase3a_v1_delay6h")
    wall_start, cpu_start = perf_counter(), process_time()
    with tempfile.TemporaryDirectory(prefix=".phase3a-", dir=EXPERIMENTAL) as folder:
        stage = Path(folder) / "release"
        stage.mkdir()
        manifest = build_into(stage, args.delay_hours, allow_holdout_labels=args.allow_holdout_labels)
        action = publish_or_verify(stage, final, manifest)
    print(json.dumps({
        "action": action,
        "directory": str(final),
        "wall_seconds": round(perf_counter() - wall_start, 3),
        "cpu_seconds": round(process_time() - cpu_start, 3),
        "peak_rss_bytes": peak_rss_bytes(),
        "parquet_bytes": sum(p["bytes"] for p in manifest["products"].values()),
        "manifest_bytes": (final / "manifest.json").stat().st_size,
    }, indent=2))


if __name__ == "__main__":
    main()
