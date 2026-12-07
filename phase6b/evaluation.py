"""Read the published 2024 aggregate comparisons without loading datasets."""

import csv
from pathlib import Path

from .client import DAILY

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "latest": "Latest persistence", "seasonal": "Seasonal persistence", "rolling": "Rolling mean",
    "ridge": "Ridge", "ridge_constrained": "Bounded ridge", "xgboost_constrained": "XGBoost",
    "xgboost_raw": "XGBoost", "xgboost_weighted": "Weighted XGBoost",
    "classifier_default": "Classifier · fixed", "classifier_earlier_f1": "Classifier · earlier F1",
}


def metric_rows(phase, product, delay, **group):
    path = ROOT / phase / "results" / "development_metrics.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        return {
            row["model"]: row
            for row in csv.DictReader(stream)
            if row["product"] == product and row["delay_hours"] == str(delay)
            and all(row[key] == value for key, value in group.items())
        }


def comparison(product, delay):
    baselines = metric_rows("phase4", product, delay, breakdown="overall", group="all")
    regressors = metric_rows("phase5", product, delay, breakdown="overall", group="all")
    severe = metric_rows("phase5b", product, delay, quarter="all")
    common = int(baselines["ridge"]["common_scored"])
    selected = [
        ("Phase 4", model, baselines[model]) for model in ["latest", "seasonal", "rolling", "ridge"]
    ] + [
        ("Phase 5", model, regressors[model]) for model in ["ridge_constrained", "xgboost_constrained"]
    ]
    weighted = severe["xgboost_weighted"]
    if (any(int(row["common_scored"]) != common for _, _, row in selected)
            or any(int(row["scored"]) != common for row in severe.values())):
        raise ValueError("Published rows use different evaluation populations")
    point_rows = [
        {"Candidate": MODELS[model], "Phase": phase, "MAE": float(row["mae"]),
         "RMSE": float(row["rmse"]), "R²": float(row["r2"])}
        for phase, model, row in selected
    ]
    point_rows.append({
        "Candidate": MODELS["xgboost_weighted"], "Phase": "Phase 5B", "MAE": float(weighted["overall_mae"]),
        "RMSE": None, "R²": None,
    })
    warning_rows = []
    for model, row in severe.items():
        is_classifier = model.startswith("classifier")
        cutoff = float(row["threshold"])
        if product == DAILY and model == "classifier_earlier_f1" and cutoff == float(
                severe["classifier_default"]["threshold"]):
            continue
        label = f"{MODELS[model]} ({cutoff:.2f})" if is_classifier else MODELS[model]
        warning_rows.append({
            "Candidate": label, "Recall": float(row["recall"]), "Precision": float(row["precision"]),
            "F1": float(row["f1"]), "False alarm rate": float(row["false_positive_rate"]),
        })
    return point_rows, warning_rows, common, int(weighted["severe"])
