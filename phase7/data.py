"""Holdout-guarded development data loading, 3h/6h weather alignment, and fold preparation."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from phase3a.access import require_development_targets, read_development_table
from phase3a.sources import HOUR, ZONE, checked, read_json
from phase3b.build import OUTPUT as PHASE3B_OUTPUT, WEATHER, WEATHER_SHA
from phase3b.features import FAMILIES, columns
from phase4.baselines import scoring_rows
from phase4.design import (
    DAILY,
    END,
    HOURLY,
    RELEASES,
    START,
    TARGET,
    development_data,
    folds,
    release,
)
from phase4.evaluate import RESULTS as PHASE4_RESULTS, severe_episodes, severe_threshold, validation_dates
from phase5.models import encode_categories

from .config import EXPECTED_LABELED, EXPECTED_SCHEDULED, QUARTERS, VALIDATION_YEAR

PHASE3B_MANIFEST_SHA = "728aff3fec414492ef71771d9654ba4e0afd39b63db56fa5498203849505b276"

FORBIDDEN_PREDICTORS = {
    "issue_time_utc",
    "bulletin_date_ist",
    "window_start_ist",
    "window_end_ist",
    "interval_start_ist",
    "interval_end_ist",
    "obs_latest_eligible_end_utc",
    "pm25_latest_end_utc",
    "pm25_latest_assumed_available_at_utc",
    "weather_point_missing",
    TARGET[DAILY],
    TARGET[HOURLY],
}


@dataclass(frozen=True)
class PreparedFold:
    """One chronological expanding-window fold with training-only category encoding."""

    quarter: int
    train_idx: np.ndarray
    valid_idx: np.ndarray
    receipt: dict
    x_train: pd.DataFrame
    y_train: np.ndarray
    x_valid: pd.DataFrame


@dataclass(frozen=True)
class PreparedContext:
    """Validated 2023-2024 development context for one product and observation delay."""

    product: str
    delay_hours: int
    base_features: list[str]
    weather_features: list[str]
    source_digests: dict[str, str]
    frame_index: pd.Index
    raw_inputs: pd.DataFrame
    actual: np.ndarray
    rows: pd.DataFrame
    dates: pd.DatetimeIndex
    severe: np.ndarray
    episode_ids: pd.Series
    onsets: np.ndarray
    labeled_mask: np.ndarray
    folds: tuple[PreparedFold, ...]
    receipts: pd.DataFrame


def target_date_key(product: str) -> str:
    if product not in (DAILY, HOURLY):
        raise ValueError(f"Unsupported product: {product}")
    return END[product] if product == DAILY else START[product]


def feature_columns_for(product: str, feature_set: str, base_features: list[str]) -> list[str]:
    """Return the exact predictor list for 'weather' or a Phase 3B feature-removal variant."""
    weather_cols = list(columns(product))
    full = list(base_features) + weather_cols
    if feature_set == "weather":
        selected = full
    elif feature_set.startswith("without_"):
        family = feature_set.removeprefix("without_")
        if family not in FAMILIES:
            raise ValueError(f"Unsupported weather family removal: {feature_set}")
        fields = FAMILIES[family]
        if family == "wind":
            fields = (*fields, "ventilation_m2s")
        excluded = set(columns(product, fields))
        selected = [col for col in full if col not in excluded]
    else:
        raise ValueError(f"Unsupported feature_set: {feature_set}")

    if len(set(selected)) != len(selected) or FORBIDDEN_PREDICTORS.intersection(selected):
        raise ValueError("Forbidden or duplicate predictor detected")
    return selected


def integrate_delay_weather(
    frame: pd.DataFrame,
    weather_frame: pd.DataFrame,
    product: str,
) -> pd.DataFrame:
    """Attach audited Phase 3B weather predictors onto a matching Phase 3A delay table."""
    keys = ["issue_time_utc"] if product == DAILY else ["issue_time_utc", "station_id", START[product]]
    paired = [END[product], TARGET[product]]
    paired += [START[product]] if product == DAILY else ["latitude", "longitude"]
    weather_cols = list(columns(product))
    subset = weather_frame.loc[:, [*keys, *paired, *weather_cols, "weather_point_missing"]]
    if frame[keys].isna().any().any() or subset[keys].isna().any().any():
        raise ValueError(f"Missing weather join keys for {product}")
    joined = frame.merge(subset, on=keys, how="left", validate="one_to_one", indicator=True, suffixes=("", "_3h"))
    if len(subset) != len(frame) or not joined.pop("_merge").eq("both").all():
        raise ValueError(f"Weather join contains unmatched rows for {product}")
    for column in paired:
        left, right = joined[column], joined.pop(f"{column}_3h")
        same = left.eq(right).fillna(False) | (left.isna() & right.isna())
        if not same.all():
            raise ValueError(f"Observation delays differ in {product} {column}")
    _verify_weather_alignment(joined, product)
    return joined


def _verify_weather_alignment(frame: pd.DataFrame, product: str) -> None:
    missing = frame["weather_point_missing"]
    if not pd.api.types.is_bool_dtype(missing) or missing.isna().any():
        raise ValueError(f"Invalid weather-point flags for {product}")
    if product == DAILY:
        aligned = frame[START[product]].eq(frame.issue_time_utc - 6 * HOUR) & frame[END[product]].eq(
            frame.issue_time_utc + 18 * HOUR
        )
        if missing.any() or not aligned.all():
            raise ValueError("Missing or misaligned Delhi reference weather")
    else:
        no_coords = frame[["latitude", "longitude"]].isna().any(axis=1)
        if not missing.eq(no_coords).all() or frame.loc[missing, columns(product)].notna().any().any():
            raise ValueError("Station weather missingness disagrees with coordinate coverage")
        lead = (frame[START[product]] - frame.issue_time_utc) / HOUR
        if not (lead.eq(frame.lead_hours) & lead.between(2, 25) & lead.mod(1).eq(0)
                & frame[END[product]].eq(frame[START[product]] + HOUR)).all():
            raise ValueError("Misaligned station weather interval")


def load_development_weather_frame(
    product: str,
    delay: int,
) -> tuple[pd.DataFrame, list[str], dict[str, str]]:
    """Load verified 2023-2024 development data with weather features for 3h or 6h delay."""
    if product not in (DAILY, HOURLY):
        raise ValueError(f"Unsupported product: {product}")
    if delay not in (3, 6):
        raise ValueError(f"Unsupported delay_hours: {delay}")

    date_key = target_date_key(product)
    manifest_path = PHASE3B_OUTPUT / "manifest.json"
    checked(manifest_path, PHASE3B_MANIFEST_SHA)
    manifest = read_json(manifest_path)
    if (manifest["weather_manifest_sha256"] != WEATHER_SHA or manifest["delay_hours"] != 3
            or manifest["phase3a_manifest_sha256"] != RELEASES[3][1]):
        raise ValueError("Unexpected Phase 3B input release")
    checked(WEATHER / "manifest.json", WEATHER_SHA)

    weather_path = PHASE3B_OUTPUT / f"{product}.parquet"
    checked(weather_path, manifest["files"][weather_path.name])
    entry_3b = manifest["products"][product]
    expected_weather = list(columns(product))
    if expected_weather != entry_3b["weather_features"]:
        raise ValueError("Unexpected Phase 3B weather allowlist")

    digests = {
        "phase3b_manifest_sha256": PHASE3B_MANIFEST_SHA,
        "phase3b_weather_manifest_sha256": manifest["weather_manifest_sha256"],
        f"phase3b_{product}_parquet_sha256": manifest["files"][weather_path.name],
        "phase3a_manifest_sha256": RELEASES[delay][1],
    }

    if delay == 3:
        frame = read_development_table(weather_path, date_key)
        phase3a_path, phase3a = release(3)
        base_features = list(phase3a["products"][product]["feature_columns"])
        if base_features != entry_3b["base_features"]:
            raise ValueError("Unexpected Phase 3A base predictor allowlist")
        digests[f"phase3a_{product}_parquet_sha256"] = phase3a["products"][product]["sha256"]
        checked(phase3a_path / f"{product}.parquet", digests[f"phase3a_{product}_parquet_sha256"])
        if len(frame) != entry_3b["rows"] or frame[TARGET[product]].count() != entry_3b["labels"]:
            raise ValueError(f"Incomplete Phase 3B development input for {product}")
        _verify_weather_alignment(frame, product)
    else:
        base_frame, entry_3a = development_data(product, 6)
        base_features = list(entry_3a["feature_columns"])
        if base_features != entry_3b["base_features"]:
            raise ValueError("6h Phase 3A base predictors differ from Phase 3B allowlist")
        weather_frame = read_development_table(weather_path, date_key)
        frame = integrate_delay_weather(base_frame, weather_frame, product)
        digests[f"phase3a_{product}_parquet_sha256"] = entry_3a["sha256"]

    require_development_targets(frame[date_key])
    return frame, base_features, digests


def build_context(
    frame: pd.DataFrame,
    product: str,
    delay: int,
    base_features: list[str],
    source_digests: dict[str, str],
    *,
    verify_published_folds: bool = True,
) -> PreparedContext:
    """Prepare chronological folds, scoring rows, and episode metadata for a validated frame."""
    date_key = target_date_key(product)
    require_development_targets(frame[date_key])
    if not frame.index.is_unique:
        raise ValueError("Development rows must have a unique index")
    weather_cols = list(columns(product))
    full_features = feature_columns_for(product, "weather", base_features)

    splits = list(folds(frame, product, delay))
    receipt_rows = [dict(product=product, delay_hours=delay, **receipt) for _, _, receipt in splits]
    receipts = pd.DataFrame(receipt_rows)
    if verify_published_folds:
        published = pd.read_csv(PHASE4_RESULTS / "folds.csv")
        expected = published[published["product"].eq(product) & published.delay_hours.eq(delay)]
        pd.testing.assert_frame_equal(receipts, expected.reset_index(drop=True))

    rows = scoring_rows(frame, frame[base_features], product)
    dates = pd.DatetimeIndex(validation_dates(product, rows))
    actual = frame[TARGET[product]].to_numpy(dtype=float, na_value=np.nan)
    labeled_mask = rows.actual.notna().to_numpy(dtype=bool)
    if np.isinf(actual).any():
        raise ValueError("Development training and validation labels must be finite when present")
    if verify_published_folds and (len(rows), int(labeled_mask.sum())) != (
        EXPECTED_SCHEDULED[product], EXPECTED_LABELED[product]
    ):
        raise ValueError(f"Unexpected scheduled or labeled scoring population for {product}")
    severe_series, episode_ids = severe_episodes(rows, product)

    ordered = episode_ids.loc[rows.sort_values(["station", "start"]).index].dropna()
    onsets = rows.index.isin(ordered.index[~ordered.duplicated()])

    if tuple(r["quarter"] for _, _, r in splits) != QUARTERS:
        raise ValueError("Expected exactly four ordered validation quarters")
    target_dates = frame[date_key].dt.tz_convert(ZONE)
    validation_year = target_dates.dt.year.eq(VALIDATION_YEAR)
    if not rows.index.equals(frame.index[validation_year]):
        raise ValueError("Scheduled scoring rows differ from the validation targets")
    issues = frame.issue_time_utc
    issue_end = frame[END[product]].groupby(issues).transform("max")
    available = issue_end + (24 if product == DAILY else delay) * HOUR
    prepared_folds = []
    full_inputs = frame[full_features]
    for train_idx, valid_idx, receipt in splits:
        quarter = receipt["quarter"]
        expected_valid = np.flatnonzero(validation_year & target_dates.dt.quarter.eq(quarter))
        if not len(expected_valid) or not np.array_equal(valid_idx, expected_valid):
            raise ValueError(f"Invalid validation rows for quarter {quarter}")
        first_issue = issues.iloc[valid_idx].min()
        first_start = frame[START[product]].iloc[valid_idx].min()
        if (not len(train_idx) or (train_idx < 0).any() or (train_idx >= len(frame)).any()
                or len(np.unique(train_idx)) != len(train_idx) or not np.isfinite(actual[train_idx]).all()
                or not issues.iloc[train_idx].lt(first_issue).all()
                or not issue_end.iloc[train_idx].le(first_start).all()
                or not available.iloc[train_idx].le(first_issue).all()
                or len(train_idx) != receipt["training_labels"] or len(valid_idx) != receipt["validation_rows"]):
            raise ValueError(f"Invalid training rows or fold receipt for quarter {quarter}")
        x_train, x_valid = encode_categories(full_inputs.iloc[train_idx], full_inputs.iloc[valid_idx])
        prepared_folds.append(
            PreparedFold(
                quarter=int(receipt["quarter"]),
                train_idx=train_idx,
                valid_idx=valid_idx,
                receipt=receipt,
                x_train=x_train,
                y_train=actual[train_idx],
                x_valid=x_valid,
            )
        )

    return PreparedContext(
        product=product,
        delay_hours=delay,
        base_features=list(base_features),
        weather_features=weather_cols,
        source_digests=dict(source_digests),
        frame_index=frame.index,
        raw_inputs=full_inputs,
        actual=actual,
        rows=rows,
        dates=dates,
        severe=severe_series.to_numpy(dtype=bool),
        episode_ids=episode_ids,
        onsets=np.asarray(onsets, dtype=bool),
        labeled_mask=labeled_mask,
        folds=tuple(prepared_folds),
        receipts=receipts,
    )


def prepare_context(
    product: str,
    delay: int,
    *,
    verify_published_folds: bool = True,
) -> PreparedContext:
    """Load real 2023-2024 development data and build a validated evaluation context."""
    frame, base_features, digests = load_development_weather_frame(product, delay)
    return build_context(
        frame,
        product,
        delay,
        base_features,
        digests,
        verify_published_folds=verify_published_folds,
    )


def verify_matched_population(left: pd.DataFrame, right: pd.DataFrame, product: str) -> None:
    """Require the same targets and outcomes at both observation delays."""
    keys = ["station", "start"]
    columns = [*keys, "issue", "actual", "horizon", "season"]
    if not left[columns].sort_values(keys).reset_index(drop=True).equals(
        right[columns].sort_values(keys).reset_index(drop=True)
    ):
        raise ValueError(f"Observation delays have different scoring populations for {product}")
