"""Fixed quarterly development replay with four leave-family-out XGBoost fits."""

from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from phase3a.access import read_development_table
from phase3a.sources import checked, read_json
from phase4.baselines import ridge_pipeline, scoring_rows
from phase4.design import DAILY, END, HOURLY, START, TARGET, folds, release
from phase4.evaluate import RESULTS as HISTORICAL_FOLDS, metrics, severe_threshold, validation_dates
from phase5.models import constrain, encode_categories, regression_estimator
from phase5b.models import SEVERE_WEIGHT
from phase5b.scoring import alert_scores
from .build import OUTPUT, WEATHER_SHA
from .features import FAMILIES, columns

RESULTS = Path(__file__).resolve().parent / "results"
MODELS = ("ridge", "xgboost", "weighted_xgboost")


def variants(name, base):
    yield "baseline", base, MODELS
    full = base + columns(name)
    yield "weather", full, MODELS
    for family, fields in FAMILIES.items():
        if family == "wind":
            fields = (*fields, "ventilation_m2s")  # Derived from both wind and mixing depth.
        excluded = set(columns(name, fields))
        yield "without_" + family, [c for c in full if c not in excluded], ("xgboost",)


def fit_variant(name, models, training, actual, validation):
    if "ridge" in models:
        ridge = ridge_pipeline(training.columns).fit(training, actual)
        yield "ridge", constrain(name, ridge.predict(validation))
    training, validation = encode_categories(training, validation)
    for model in models:
        if model == "ridge":
            continue
        weights = None
        if model == "weighted_xgboost":
            weights = np.where(actual > severe_threshold(name), SEVERE_WEIGHT, 1.0)
        estimator = regression_estimator(name).fit(training, actual, sample_weight=weights)
        yield model, constrain(name, estimator.predict(validation).astype(float))


def summarize(name, rows, predictions):
    dates = validation_dates(name, rows)
    if not predictions.index.equals(rows.index) or not np.isfinite(predictions.to_numpy()).all():
        raise ValueError("Missing, nonfinite or misaligned scheduled prediction")
    groups = [("overall", "all", rows.index)]
    for label, values in (("quarter", dates.dt.quarter), ("season", rows.season)):
        groups.extend((label, key, idx) for key, idx in rows.groupby(values).groups.items())
    records = []
    for breakdown, group, idx in groups:
        actual = rows.loc[idx, "actual"].dropna()
        severe = actual.to_numpy() > severe_threshold(name)
        for (feature_set, model), series in predictions.items():
            estimated = series.loc[actual.index].to_numpy()
            records.append(dict(product=name, features=feature_set, model=model,
                                breakdown=breakdown, group=group, scheduled=len(idx),
                                predicted=int(series.loc[idx].count()), scored=len(actual),
                                prediction_coverage=series.loc[idx].count()/len(idx),
                                label_coverage=len(actual)/len(idx),
                                **metrics(actual.to_numpy(), estimated),
                                **alert_scores(severe, estimated > severe_threshold(name))))
    return pd.DataFrame(records)


def replay(name):
    manifest = read_json(OUTPUT / "manifest.json")
    if manifest["weather_manifest_sha256"] != WEATHER_SHA or manifest["delay_hours"] != 3:
        raise ValueError("Unexpected Phase 3B input release")
    path = OUTPUT / f"{name}.parquet"
    checked(path, manifest["files"][path.name])
    frame = read_development_table(path, END[name] if name == DAILY else START[name])
    _, phase3a = release(3)
    base = phase3a["products"][name]["feature_columns"]
    entry = manifest["products"][name]
    if base != entry["base_features"] or columns(name) != entry["weather_features"]:
        raise ValueError("Unexpected predictor allowlist")
    rows = scoring_rows(frame, frame[base], name)
    options = list(variants(name, base))
    keys = [(variant, model) for variant, _, models in options for model in models]
    predictions = pd.DataFrame(np.nan, index=rows.index, columns=pd.MultiIndex.from_tuples(keys))
    actual = frame[TARGET[name]].to_numpy(dtype=float, na_value=np.nan)
    splits = list(folds(frame, name, 3))
    receipts = pd.DataFrame([dict(product=name, delay_hours=3, **r) for _, _, r in splits])
    previous = pd.read_csv(HISTORICAL_FOLDS / "folds.csv")
    expected = previous[previous["product"].eq(name) & previous.delay_hours.eq(3)]
    pd.testing.assert_frame_equal(receipts, expected.reset_index(drop=True))
    for train, valid, receipt in splits:
        for variant, features, models in options:
            print(f"{name} Q{receipt['quarter']} {variant}", flush=True)
            inputs = frame[features]
            for model, pred in fit_variant(name, models, inputs.iloc[train], actual[train], inputs.iloc[valid]):
                predictions.loc[valid, (variant, model)] = pred
    return summarize(name, rows, predictions), receipts


def main():
    outputs = [replay(name) for name in (DAILY, HOURLY)]
    RESULTS.mkdir(exist_ok=True)
    for filename, tables in zip(("development_metrics.csv", "folds.csv"), zip(*outputs)):
        dest = RESULTS / filename
        temp = dest.with_suffix(".writing")
        pd.concat(tables, ignore_index=True).to_csv(temp, index=False, float_format="%.8f", lineterminator="\n")
        temp.replace(dest)


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        main()
