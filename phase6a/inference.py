"""Run a point estimator and a separate warning policy on a validated feature batch."""

from collections.abc import Callable

import numpy as np
import pandas as pd

from phase4.design import DAILY
from phase4.evaluate import severe_threshold
from phase5.models import constrain
from .artifacts import Bundle
from .contracts import (
    HOUR, UNITS, ForecastError, ForecastRequest, ForecastResponse, ForecastValue, Policy, WarningResult,
    Schedule, schedule_for,
)
from .inputs import demo_inputs

CLASSIFIER_THRESHOLD = 0.50


def warning_options(bundle: Bundle) -> dict:
    policies = {"point_threshold": {"threshold": severe_threshold(bundle.manifest.product), "comparison": ">"}}
    if bundle.classifier is not None:
        policies["classifier_threshold"] = {"threshold": CLASSIFIER_THRESHOLD, "comparison": ">="}
    return policies


def tree_inputs(frame: pd.DataFrame, bundle: Bundle) -> pd.DataFrame:
    encoded = frame.copy(deep=False)
    for feature in bundle.manifest.features:
        if feature.categories is not None:
            encoded[feature.name] = pd.Categorical(frame[feature.name], categories=feature.categories)
    return encoded


def checked_output(values, size):
    vector = np.asarray(values, dtype=float)
    if vector.shape != (size,) or not np.isfinite(vector).all():
        raise ValueError("Estimator returned invalid outputs")
    return vector


def forecast(
    bundle: Bundle,
    request: ForecastRequest,
    replay: Callable[[Schedule, str | None], pd.DataFrame] | None = None,
) -> ForecastResponse:
    manifest = bundle.manifest
    start, stop = manifest.replay_dates
    if request.mode == "live":
        raise ForecastError(503, "live_unavailable", "Live forecasting requires a verified issue-time feature feed")
    if not start <= request.target_date < stop:
        raise ForecastError(422, "outside_replay_period", "Use a 2024 target date in this model's replay quarter")
    station = getattr(request, "station_id", None)
    if station is not None and station not in manifest.station_ids:
        raise ForecastError(404, "station_not_found", "Station is outside the development inventory")
    policy: Policy = request.warning_policy or "point_threshold"
    options = warning_options(bundle)
    if policy not in options:
        raise ForecastError(422, "policy_unavailable", "This version has no severe classifier")
    schedule = schedule_for(manifest.product, request.target_date)
    if request.mode == "historical_replay":
        if replay is None:
            raise ForecastError(503, "replay_unavailable", "The matching Phase 3A release is unavailable")
        frame = replay(schedule, station)
        source = "phase3a_archive"
    else:
        frame = demo_inputs(manifest, request, station)
        source = "caller_supplied_synthetic"

    names = [feature.name for feature in manifest.features]
    if list(frame.columns) != names or len(frame) != len(schedule.starts):
        raise ValueError("Feature batch does not match the artifact schema")
    missing = frame.isna()
    if missing[manifest.signal_features].all(axis=1).any():
        raise ForecastError(422, "insufficient_features", "Every forecast row needs at least one pollution signal")

    tree_regressor = manifest.family in {"xgboost", "weighted_xgboost"}
    trees = tree_inputs(frame, bundle) if tree_regressor or policy == "classifier_threshold" else None
    raw = bundle.regressor.predict(trees if tree_regressor else frame)
    point = constrain(manifest.product, checked_output(raw, len(frame)))
    threshold = options[policy]["threshold"]
    if policy == "classifier_threshold":
        scores = checked_output(bundle.classifier.predict_proba(trees)[:, 1], len(frame))
        if ((scores < 0) | (scores > 1)).any():
            raise ValueError("Classifier returned a score outside the probability range")
        severe = scores >= threshold
    else:
        scores, severe = point, point > threshold

    results = [
        ForecastValue(
            start_ist=start, end_ist=end, value=value,
            lead_hours=(end - schedule.issue) // HOUR if manifest.product == DAILY
            else (start - schedule.issue) // HOUR,
            missing_features=missing.columns[nulls].tolist(),
            warning=WarningResult(
                policy=policy, severe=bool(flag), score=score, **options[policy],
            ),
        )
        for start, end, value, nulls, score, flag in zip(
            schedule.starts, schedule.ends, point, missing.to_numpy(), scores, severe, strict=True,
        )
    ]
    return ForecastResponse(
        product=manifest.product, mode=request.mode, input_source=source,
        model_version=manifest.version, model_family=manifest.family, feature_schema=manifest.feature_schema,
        target_date=request.target_date, station_id=station, issue_time_utc=schedule.issue,
        assumed_station_delay_hours=manifest.station_delay_hours, unit=UNITS[manifest.product],
        forecasts=results,
    )
