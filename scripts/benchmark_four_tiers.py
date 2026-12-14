"""Compare a direct four-tier classifier with the deployed alert policy on the same hours.

Run with python -m scripts.benchmark_four_tiers from the project root.
"""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from xgboost import XGBClassifier

from src.models.forecast import BUNDLE_PATH, TIER_LIMITS, TIER_NAMES, predict_batch
from src.models.train_model import TARGET_REG, load_features, split_data


def tier_labels(pm25):
    return np.digitize(pm25, list(TIER_LIMITS.values()), right=True)


def fit_classifier(data, features):
    y = tier_labels(data[TARGET_REG])
    if len(np.unique(y)) != len(TIER_NAMES):
        raise ValueError("The training period must include all four tiers.")
    model = XGBClassifier(n_estimators=220, max_depth=6, learning_rate=0.06,
                          subsample=0.85, colsample_bytree=0.85, min_child_weight=8,
                          reg_lambda=4, random_state=42, n_jobs=-1, eval_metric="mlogloss")
    return model.fit(data[features], y)


def metrics(y, decisions):
    cm = confusion_matrix(y, decisions, labels=range(4))
    tp = cm.diagonal()
    precision = tp / np.maximum(cm.sum(axis=0), 1)
    recall = tp / np.maximum(cm.sum(axis=1), 1)
    f1 = 2 * tp / np.maximum(cm.sum(axis=0) + cm.sum(axis=1), 1)
    return {"accuracy": float(tp.sum() / cm.sum()), "macro_f1": float(f1.mean()),
            "per_tier": {name: {"precision": float(precision[i]), "recall": float(recall[i]),
                                "f1": float(f1[i]), "support": int(cm[i].sum())}
                         for i, name in enumerate(TIER_NAMES)},
            "confusion_matrix": cm.tolist()}


def evaluation_inputs(data, features, fit):
    inputs = data[features].copy()
    # A station first seen after training has no learned station code.
    inputs.loc[~data.station.isin(fit.station.unique()), "station_encoded"] = np.nan
    return inputs


def main():
    bundle = joblib.load(BUNDLE_PATH)
    history = bundle["benchmark"]
    df, features = load_features()
    train, val, test = split_data(df, features, history["validation_start"], history["test_start"])
    del df
    if len(test) != history["test_rows"] or str(test.timestamp.max()) != history["test_end"]:
        raise ValueError("Rebuild the baseline bundle for this data snapshot before comparing.")
    print("Fitting the validation model ...", flush=True)
    model = fit_classifier(train, features)
    probabilities = model.predict_proba(evaluation_inputs(val, features, train))
    # Poor spans only 30 ug/m3. Tune decision weights on validation, prioritizing
    # macro F1 so this narrow class has the same influence as Normal or Severe.
    y_val = tier_labels(val[TARGET_REG])
    best = -1.0
    for poor in [1.0, 1.25, 1.5, 1.75, 2.0]:
        for severe in [1.0, 1.25, 1.5, 1.75, 2.0]:
            weights = np.array([1.0, poor, 1.0, severe])
            score = metrics(y_val, (probabilities * weights).argmax(axis=1))["macro_f1"]
            if score > best:
                best, selected = score, weights
    print(f"Validation macro F1 {best:.4f}, decision weights {selected.tolist()}", flush=True)
    fit = pd.concat([train, val], ignore_index=True)
    del train, val, model
    print("Refitting for holdout evaluation ...", flush=True)
    model = fit_classifier(fit, features)
    probs = model.predict_proba(evaluation_inputs(test, features, fit))
    y = tier_labels(test[TARGET_REG])
    current = predict_batch(bundle, test)["tier"]
    report = {"rows": len(test), "validation_macro_f1": best, "weights": selected.tolist(),
              "persistence": metrics(y, tier_labels(test.pm25)),
              "current_alert": metrics(y, pd.Categorical(current, categories=TIER_NAMES).codes),
              "four_tier": metrics(y, (probs * selected).argmax(axis=1))}
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
