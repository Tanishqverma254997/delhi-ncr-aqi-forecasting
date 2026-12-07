"""Compare fixed XGBoost fits with the published Phase 4 baselines on 2024."""

from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from phase4.baselines import reference_forecasts, ridge_pipeline, scoring_rows
from phase4.design import DAILY, HOURLY, START, TARGET, development_data, folds, model_inputs
from phase4.evaluate import (RESULTS as PHASE4_RESULTS, common_population, metrics, score,
                             severe_threshold, validation_dates)
from .models import constrain, xgboost_predictions

RESULTS = Path(__file__).resolve().parent / "results"
BASELINES = ("latest", "seasonal", "rolling", "ridge")
ADDITIONS = ("ridge_constrained", "xgboost_raw", "xgboost_constrained")
FIT_MODELS = ("ridge", *ADDITIONS)
FIT_KEYS = ["product", "delay_hours", "quarter", "model"]


def replay(name, delay):
    frame, entry = development_data(name, delay)
    splits = list(folds(frame, name, delay))
    inputs = model_inputs(frame, entry)
    target = frame[TARGET[name]].astype(float)
    predictions = reference_forecasts(frame[["issue_time_utc", START[name]]], inputs, name, delay)
    predictions[["ridge", *ADDITIONS]] = np.nan
    receipts, fit_errors = [], []
    for train, valid, receipt in splits:
        quarter = receipt["quarter"]
        print(f"  Q{quarter}: {len(train):,} training labels, {len(valid):,} validation rows", flush=True)
        training, validation = inputs.iloc[train], inputs.iloc[valid]
        actual = target.iloc[train].to_numpy()
        ridge = ridge_pipeline(entry["feature_columns"]).fit(training, actual)
        ridge_train, ridge_valid = ridge.predict(training), ridge.predict(validation)
        xgb_train, xgb_valid = xgboost_predictions(name, training, actual, validation)
        for model, fitted, predicted in (
            ("ridge", ridge_train, ridge_valid),
            ("ridge_constrained", constrain(name, ridge_train), constrain(name, ridge_valid)),
            ("xgboost_raw", xgb_train, xgb_valid),
            ("xgboost_constrained", constrain(name, xgb_train), constrain(name, xgb_valid)),
        ):
            predictions.iloc[valid, predictions.columns.get_loc(model)] = predicted
            train_errors = {f"train_{key}": value for key, value in metrics(actual, fitted).items()}
            fit_errors.append(dict(product=name, delay_hours=delay, quarter=quarter, model=model,
                                   train_scored=len(train), **train_errors))
        receipts.append(dict(product=name, delay_hours=delay, **receipt))
    rows = scoring_rows(frame, inputs, name)
    return (rows.reset_index(drop=True), predictions.loc[rows.index].reset_index(drop=True),
            receipts, fit_errors)


def alert_metrics(actual, predicted, threshold):
    severe, alert = actual > threshold, predicted > threshold
    hits = int((severe & alert).sum())
    false_alarms = int((~severe & alert).sum())
    severe_count, non_severe_count = int(severe.sum()), int((~severe).sum())
    under = int((predicted[severe] < actual[severe]).sum())
    return dict(
        scored_severe=severe_count, scored_non_severe=non_severe_count,
        true_positives=hits, false_negatives=severe_count - hits,
        false_positives=false_alarms, true_negatives=non_severe_count - false_alarms,
        recall=hits / severe_count if severe_count else np.nan,
        false_positive_rate=false_alarms / non_severe_count if non_severe_count else np.nan,
        precision=hits / (hits + false_alarms) if hits + false_alarms else np.nan,
        severe_underpredictions=under, severe_underprediction_rate=under / severe_count
        if severe_count else np.nan,
    )


def compare(name, rows, forecasts):
    validation_dates(name, rows)
    baselines = {delay: predictions.loc[:, list(BASELINES)] for delay, predictions in forecasts.items()}
    common = common_population(rows, baselines)
    if not common_population(rows, forecasts).equals(common):
        raise ValueError("A Phase 5 forecast is missing on the fixed Phase 4 scoring population")
    actual = rows.loc[common, "actual"].to_numpy()
    threshold = severe_threshold(name)
    alerts = []
    for delay, predictions in forecasts.items():
        for model, predicted in predictions.items():
            alerts.append(dict(
                product=name, delay_hours=delay, model=model, threshold=threshold,
                scheduled_below_zero=int(predicted.lt(0).sum()),
                scheduled_above_500=int(predicted.gt(500).sum()) if name == DAILY else np.nan,
                **alert_metrics(actual, predicted.loc[common].to_numpy(), threshold),
            ))
    return score(name, rows, forecasts), alerts


def check_phase4(result, receipts):
    published = pd.read_csv(PHASE4_RESULTS / "development_metrics.csv", dtype={"group": str})
    baselines = result.loc[result.model.isin(BASELINES), published.columns].reset_index(drop=True)
    baselines["group"] = baselines.group.astype(str)
    pd.testing.assert_frame_equal(baselines, published, check_dtype=False, atol=1e-8, rtol=1e-8)
    pd.testing.assert_frame_equal(receipts, pd.read_csv(PHASE4_RESULTS / "folds.csv"))


def fit_comparison(result, fit_errors):
    validation = result.loc[result.breakdown.eq("quarter") & result.model.isin(FIT_MODELS),
                            ["product", "delay_hours", "group", "model",
                             "common_scored", "mae", "rmse", "r2", "bias"]].rename(columns={
        "group": "quarter", "common_scored": "validation_scored",
        "mae": "validation_mae", "rmse": "validation_rmse",
        "r2": "validation_r2", "bias": "validation_bias",
    })
    result = fit_errors.merge(validation, on=FIT_KEYS, how="outer", validate="one_to_one")
    if result[["train_scored", "validation_scored"]].isna().any().any():
        raise ValueError("Training and validation folds do not match")
    result["mae_gap"] = result.validation_mae - result.train_mae
    result["rmse_gap"] = result.validation_rmse - result.train_rmse
    return result


def main():
    metric_rows, alert_rows, fold_rows, fit_rows = [], [], [], []
    for name in (DAILY, HOURLY):
        forecasts = {}
        targets = None
        for delay in (3, 6):
            print(f"Replaying {name}, {delay} h", flush=True)
            rows, predictions, receipts, fit_errors = replay(name, delay)
            if targets is None:
                targets = rows
            else:
                pd.testing.assert_frame_equal(targets, rows)
            forecasts[delay] = predictions
            fold_rows.extend(receipts)
            fit_rows.extend(fit_errors)
        development, alerts = compare(name, targets, forecasts)
        metric_rows.extend(development)
        alert_rows.extend(alerts)
    development = pd.DataFrame(metric_rows)
    check_phase4(development, pd.DataFrame(fold_rows))
    fits = fit_comparison(development, pd.DataFrame(fit_rows))
    RESULTS.mkdir(exist_ok=True)
    for filename, table in (
        ("development_metrics.csv", development),
        ("severe_alerts.csv", pd.DataFrame(alert_rows)),
        ("fit_metrics.csv", fits),
    ):
        table.to_csv(RESULTS / filename, index=False, float_format="%.8f", lineterminator="\n")


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        main()
