"""Run the fixed severe-warning comparison on 2024 development targets."""

from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from phase3a.sources import HOUR, ZONE
from phase4.baselines import reference_forecasts, ridge_pipeline, scoring_rows
from phase4.design import DAILY, END, HOURLY, START, TARGET, development_data, folds, model_inputs
from phase4.evaluate import RESULTS as PHASE4_RESULTS, severe_threshold
from phase5.evaluate import BASELINES, RESULTS as PHASE5_RESULTS
from phase5.models import constrain
from .models import point_forecasts, severe_probabilities
from .scoring import POINT_MODELS, PROBABILITY, select_threshold, summarize

RESULTS = Path(__file__).resolve().parent / "results"


def earlier_split(frame, name, delay, first_outer_train):
    fit, candidates, receipt = next(folds(frame, name, delay, validation_year=2023, quarters=(4,)))
    # The Q1 2024 cutoff can exclude labels from the final issue of December.
    selection = np.intersect1d(candidates, first_outer_train, assume_unique=True)
    if not len(selection) or not np.isin(fit, first_outer_train).all():
        raise ValueError("Earlier threshold split is outside the development training history")
    return fit, selection, receipt


def earlier_threshold(frame, inputs, severe, name, delay, first_outer):
    train, valid, outer = first_outer
    fit, selection, inner = earlier_split(frame, name, delay, train)
    if np.intersect1d(selection, valid).size:
        raise ValueError("Threshold selection overlaps the scored validation quarter")
    probabilities = severe_probabilities(name, inputs.iloc[fit], severe[fit], inputs.iloc[selection])
    threshold, candidates = select_threshold(severe[selection], probabilities)
    target_key = END[name] if name == DAILY else START[name]
    days = frame[target_key].iloc[selection].dt.tz_convert(ZONE)
    label_available = frame[END[name]].iloc[selection].max() + (24 if name == DAILY else delay) * HOUR
    records = [dict(
        product=name, delay_hours=delay, fit_labels=len(fit), fit_severe=int(severe[fit].sum()),
        last_fit_label_available=inner["last_train_available"],
        selection_labels=len(selection), selection_severe=int(severe[selection].sum()),
        first_selection_date=days.min().date().isoformat(),
        last_selection_date=days.max().date().isoformat(),
        last_selection_label_available=label_available.isoformat(),
        first_2024_issue_utc=outer["first_validation_issue_utc"],
        **row,
    ) for row in candidates]
    return threshold, records


def replay(name, delay):
    frame, entry = development_data(name, delay)
    splits = list(folds(frame, name, delay))
    inputs = model_inputs(frame, entry)
    actual = frame[TARGET[name]].to_numpy(dtype=float, na_value=np.nan)
    severe = actual > severe_threshold(name)
    threshold, selections = earlier_threshold(frame, inputs, severe, name, delay, splits[0])
    predictions = reference_forecasts(frame[["issue_time_utc", START[name]]], inputs, name, delay)
    columns = ["ridge", "ridge_constrained", "xgboost_raw", "xgboost_weighted", PROBABILITY]
    predictions[columns] = np.nan
    for train, valid, receipt in splits:
        print(f"  Q{receipt['quarter']}: training on {len(train):,} labels", flush=True)
        training, validation = inputs.iloc[train], inputs.iloc[valid]
        ridge = ridge_pipeline(entry["feature_columns"]).fit(training, actual[train]).predict(validation)
        baseline, weighted = point_forecasts(name, training, actual[train], validation, severe[train])
        probability = severe_probabilities(name, training, severe[train], validation)
        predictions.iloc[valid, predictions.columns.get_indexer(columns)] = np.column_stack([
            ridge, constrain(name, ridge), baseline, weighted, probability,
        ])
    rows = scoring_rows(frame, inputs, name)
    receipts = [dict(product=name, delay_hours=delay, **receipt) for _, _, receipt in splits]
    return (rows.reset_index(drop=True), predictions.loc[rows.index].reset_index(drop=True),
            threshold, selections, receipts)


def check_benchmarks(result, receipts):
    keys = ["product", "delay_hours", "model"]
    reference = pd.read_csv(PHASE5_RESULTS / "development_metrics.csv")
    alert_reference = pd.read_csv(PHASE5_RESULTS / "severe_alerts.csv")
    comparison = result[result.quarter.eq("all") & result.model.isin(POINT_MODELS[:-1])]
    indexed = comparison.set_index(keys)
    for group, column, measured in (("all", "mae", "overall_mae"), ("severe", "bias", "severe_bias")):
        expected = reference[reference.group.eq(group)].set_index(keys).loc[indexed.index]
        np.testing.assert_allclose(indexed[measured], expected[column], atol=1e-8, rtol=1e-8)
        counts = "scored" if group == "all" else "severe"
        np.testing.assert_array_equal(indexed[counts], expected.common_scored)
    expected = alert_reference.set_index(keys).loc[indexed.index]
    np.testing.assert_array_equal(indexed[["tp", "fp", "fn", "tn"]], expected[
        ["true_positives", "false_positives", "false_negatives", "true_negatives"]
    ])
    pd.testing.assert_frame_equal(receipts, pd.read_csv(PHASE4_RESULTS / "folds.csv"))


def main():
    metrics, selections, fold_receipts = [], [], []
    for product in (DAILY, HOURLY):
        targets, forecasts, thresholds = None, {}, {}
        for delay in (3, 6):
            print(f"Running {product}, {delay} h", flush=True)
            rows, forecasts[delay], thresholds[delay], candidates, receipts = replay(product, delay)
            if targets is None:
                targets = rows
            else:
                pd.testing.assert_frame_equal(targets, rows)
            selections.extend(candidates)
            fold_receipts.extend(receipts)
        metrics.extend(summarize(product, targets, forecasts, thresholds, BASELINES))
    result = pd.DataFrame(metrics)
    check_benchmarks(result, pd.DataFrame(fold_receipts))
    RESULTS.mkdir(exist_ok=True)
    for name, table in (("development_metrics.csv", result),
                        ("threshold_selection.csv", pd.DataFrame(selections))):
        table.to_csv(RESULTS / name, index=False, float_format="%.8f", lineterminator="\n")


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        main()
