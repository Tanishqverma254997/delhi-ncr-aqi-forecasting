"""Frozen Phase 3A inputs and issue-level development folds."""

import numpy as np
import pandas as pd

from phase3a.access import DEVELOPMENT_YEARS, read_development_table, require_development_targets
from phase3a.sources import EXPERIMENTAL, HOUR, ZONE, checked, read_json

DAILY = "daily_aqi"
HOURLY = "hourly_pm25"
RELEASES = {
    3: ("phase3a_v1", "b853066e42c8e32d618fa1b80db918c36eb1fea7b4e01045bb8cd48b184ea1c3"),
    6: ("phase3a_v1_delay6h", "813a7059b57452c5971eae265cc04585c8500ed5644e9154f978d05b528b81f9"),
}
TARGET = {DAILY: "target_national_aqi", HOURLY: "target_pm25"}
START = {DAILY: "window_start_ist", HOURLY: "interval_start_ist"}
END = {DAILY: "window_end_ist", HOURLY: "interval_end_ist"}


def release(delay):
    folder, checksum = RELEASES[delay]
    base = EXPERIMENTAL / folder
    checked(base / "manifest.json", checksum)
    manifest = read_json(base / "manifest.json")
    latency = manifest["latency"]
    if (latency["station_delay_hours_after_interval_end"] != delay or
            latency["bulletin_delay_hours_after_window_end"] != 24):
        raise ValueError("Unexpected latency policy")
    return base, manifest


def model_inputs(frame, product):
    features = product["feature_columns"]
    forbidden = set(product["metadata_columns"]) | {product["target_column"]}
    if len(set(features)) != len(features) or forbidden.intersection(features):
        raise ValueError("Invalid manifest feature allowlist")
    return frame.loc[:, features]


def development_data(name, delay):
    base, manifest = release(delay)
    entry = manifest["products"][name]
    path = base / f"{name}.parquet"
    checked(path, entry["sha256"])
    # The late 2024 issue for January 1 belongs to the 2025 target year.
    date_key = END[name] if name == DAILY else START[name]
    frame = read_development_table(path, date_key)
    target_year = frame[date_key].dt.tz_convert(ZONE).dt.year
    for year in DEVELOPMENT_YEARS:
        group = frame.loc[target_year.eq(year), TARGET[name]]
        if {"rows": len(group), "targets": group.count()} != entry["coverage_by_target_year"][str(year)]:
            raise ValueError(f"Incomplete development input: {name}/{year}")
    return frame, entry


def folds(frame, name, delay, *, validation_year=2024, quarters=(1, 2, 3, 4)):
    """Freeze one training population before the first 22:00 issue of each quarter."""
    if validation_year not in DEVELOPMENT_YEARS:
        raise ValueError("Fold validation year must be in development")
    target_times = frame[END[name] if name == DAILY else START[name]]
    require_development_targets(target_times)
    dates = target_times.dt.tz_convert(ZONE).dt.normalize()
    issue = frame.issue_time_utc
    if not (dates - 2 * HOUR).eq(issue).all():
        raise ValueError("Target date and issue disagree")
    last_end = frame[END[name]].groupby(issue).transform("max")
    available = last_end + (24 if name == DAILY else delay) * HOUR
    for quarter in quarters:
        valid = dates.dt.year.eq(validation_year) & dates.dt.quarter.eq(quarter)
        first_issue = issue[valid].min()
        first_start = frame.loc[valid, START[name]].min()
        if pd.isna(first_issue):
            raise ValueError("Missing validation quarter")
        prior = issue < first_issue
        train = prior & (last_end <= first_start) & (available <= first_issue)
        if not train.any():
            raise ValueError("Empty training history")
        receipt = dict(
            quarter=quarter, first_validation_issue_utc=first_issue.isoformat(),
            first_validation_start=first_start.isoformat(), last_train_end=last_end[train].max().isoformat(),
            last_train_available=available[train].max().isoformat(),
            training_issues=issue[train].nunique(), purged_issues=issue[prior & ~train].nunique(),
            training_labels=int(frame.loc[train, TARGET[name]].count()),
            validation_issues=issue[valid].nunique(), validation_rows=int(valid.sum()),
        )
        yield np.flatnonzero(train & frame[TARGET[name]].notna()), np.flatnonzero(valid), receipt
