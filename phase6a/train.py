"""Package one existing development candidate without scoring any targets."""

import argparse
from datetime import datetime, timezone
import re

import numpy as np
from threadpoolctl import threadpool_limits

from phase4.baselines import ridge_pipeline
from phase4.design import (
    DAILY, HOURLY, RELEASES, TARGET, development_data, folds, model_inputs,
)
from phase4.evaluate import severe_threshold
from phase5.models import CATEGORICAL, encode_categories, regression_estimator
from phase5b.models import SEVERE_WEIGHT, severe_estimator
from .artifacts import ARTIFACT_ROOT, publish_bundle, runtime_versions
from .contracts import VERSION_PATTERN

PM25_SIGNAL = ("pm25_at_cutoff", "pm25_lag_24h", "pm25_lag_168h", "pm25_mean_24h", "pm25_mean_168h")
FAMILIES = ("ridge", "xgboost", "weighted_xgboost")


def describe_features(training, entry):
    features = []
    for name in training.columns:
        arrow_type = entry["columns"][name]
        if arrow_type == "string":
            kind = "text"
        elif arrow_type.startswith(("int", "uint")):
            kind = "integer"
        elif arrow_type in {"float", "double"}:
            kind = "number"
        else:
            raise ValueError(f"Unsupported feature type for {name}: {arrow_type}")
        categories = training[name].astype("category").cat.categories.tolist() if name in CATEGORICAL else None
        features.append(dict(name=name, kind=kind, categories=categories))
    return features


def xgb_config(estimator):
    # XGBoost represents its default missing sentinel as NaN, which is outside JSON.
    return {key: value for key, value in estimator.get_params().items()
            if value is not None and key != "missing"} | {"missing": "NaN"}


def build(product, family, delay, quarter, version, with_classifier):
    if product not in TARGET or family not in FAMILIES or delay not in RELEASES or quarter not in (1, 2, 3, 4):
        raise ValueError("Use a supported product, estimator, station delay and 2024 quarter")
    if not re.fullmatch(VERSION_PATTERN, version) or version.endswith("."):
        raise ValueError("Invalid artifact version")
    destination = ARTIFACT_ROOT / product / version
    if destination.exists():
        raise FileExistsError(f"Artifact version already exists: {destination}")
    frame, entry = development_data(product, delay)
    train, _, receipt = next(folds(frame, product, delay, quarters=(quarter,)))
    training = model_inputs(frame.iloc[train], entry)
    actual = frame[TARGET[product]].iloc[train].to_numpy(dtype=float)
    features = describe_features(training, entry)
    severe = actual > severe_threshold(product)
    classifier = None
    if family != "ridge" or with_classifier:
        trees, _ = encode_categories(training, training)
    with threadpool_limits(limits=2):
        if family == "ridge":
            regressor = ridge_pipeline(training.columns).fit(training, actual)
            configuration = dict(
                estimator=regressor[-1].get_params(), imputation="training median",
                scaling="standard", encoding="one-hot with unknown categories ignored",
            )
        else:
            regressor = regression_estimator(product)
            weight = SEVERE_WEIGHT if family == "weighted_xgboost" else 1.0
            sample_weights = np.where(severe, weight, 1.0) if weight != 1 else None
            regressor.fit(trees, actual, sample_weight=sample_weights)
            configuration = dict(estimator=xgb_config(regressor), severe_training_weight=weight)
        if with_classifier:
            if not severe.any() or severe.all():
                raise ValueError("Classifier needs severe and non-severe training labels")
            classifier = severe_estimator(product).fit(trees, severe.astype(int))
    signals = PM25_SIGNAL + (("aqi_lag_2d", "aqi_lag_7d") if product == DAILY else ())
    metadata = dict(
        format_version=1, version=version, product=product, family=family,
        feature_schema="phase3a-v1", features=features, signal_features=list(signals),
        station_delay_hours=delay, release_manifest_sha256=RELEASES[delay][1],
        release_product_sha256=entry["sha256"], training=receipt,
        created_at_utc=datetime.now(timezone.utc), versions=runtime_versions(),
        regression_config=configuration,
        classifier_config=xgb_config(classifier) if classifier is not None else None,
        station_ids=sorted(frame.station_id.unique()) if product == HOURLY else [],
    )
    publish_bundle(destination, metadata, regressor, classifier)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=(DAILY, HOURLY))
    parser.add_argument("--family", required=True, choices=FAMILIES)
    parser.add_argument("--delay", type=int, choices=(3, 6), default=3)
    parser.add_argument("--quarter", type=int, choices=(1, 2, 3, 4), required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--classifier", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(VERSION_PATTERN, args.version) or args.version.endswith("."):
        parser.error("Use an artifact version with letters, numbers, dots, underscores or hyphens")
    print(build(args.product, args.family, args.delay, args.quarter, args.version, args.classifier))


if __name__ == "__main__":
    main()
