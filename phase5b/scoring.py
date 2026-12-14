"""Score binary alerts and point forecasts on fixed chronological targets."""

import numpy as np
import pandas as pd
from sklearn.metrics import auc, average_precision_score, precision_recall_curve

from phase4.evaluate import common_population, severe_episodes, severe_threshold, validation_dates

POINT_MODELS = ("latest", "seasonal", "rolling", "ridge_constrained", "xgboost_raw", "xgboost_weighted")
PROBABILITY = "classifier_probability"
CUTOFFS = (0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50)


def ratio(numerator, denominator):
    return numerator / denominator if denominator else np.nan


def alert_scores(severe, alerted):
    tp = int((severe & alerted).sum())
    fp = int((~severe & alerted).sum())
    fn = int(severe.sum()) - tp
    tn = len(severe) - tp - fp - fn
    return dict(
        tp=tp, fp=fp, fn=fn, tn=tn, precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn), false_positive_rate=ratio(fp, fp + tn),
    )


def select_threshold(severe, probabilities):
    if (not severe.any() or severe.all() or len(severe) != len(probabilities)
            or not (np.isfinite(probabilities) & (probabilities >= 0) & (probabilities <= 1)).all()):
        raise ValueError("Threshold selection requires both classes and complete probabilities")
    candidates = [dict(threshold=t, **alert_scores(severe, probabilities >= t)) for t in CUTOFFS]
    selected = max(candidates, key=lambda row: (row["f1"], row["threshold"]))["threshold"]
    return selected, [dict(**row, selected=row["threshold"] == selected) for row in candidates]


def episode_scores(severe, alerted, ids, onsets, observed):
    episodes = pd.Series(alerted[severe], index=ids[severe]).groupby(level=0).agg(["sum", "size"])
    detected = int(episodes["sum"].gt(0).sum())
    remainder = int(severe.sum()) - episodes["size"]
    leave_one_out = ((int((alerted & severe).sum()) - episodes["sum"])
                     / remainder.where(remainder.gt(0)))
    return dict(
        episodes_observed=observed, episodes_scored=len(episodes), episodes_detected=detected,
        episode_recall=ratio(detected, len(episodes)),
        episode_mean_recall=(episodes["sum"] / episodes["size"]).mean(),
        onsets_scored=int(onsets.sum()), onset_recall=ratio(int((onsets & alerted).sum()), int(onsets.sum())),
        recall_leave_one_episode_out_min=leave_one_out.min(),
        recall_leave_one_episode_out_max=leave_one_out.max(),
    )


def summarize(name, rows, forecasts, thresholds, baseline_models):
    dates = validation_dates(name, rows)
    baselines = {delay: predictions.loc[:, list(baseline_models)] for delay, predictions in forecasts.items()}
    paired = common_population(rows, baselines)
    if not common_population(rows, forecasts).equals(paired):
        raise ValueError("New forecasts cannot change the Phase 4 scoring population")
    severe, episode_ids = severe_episodes(rows, name)
    ordered_episodes = episode_ids.dropna().sort_index()
    # Phase 4 assigns IDs in station/start order. Find each original episode's first target.
    ordered_episodes = ordered_episodes.loc[rows.loc[ordered_episodes.index, "start"].sort_values().index]
    onsets = rows.index.isin(ordered_episodes.index[~ordered_episodes.duplicated()])
    physical_threshold = severe_threshold(name)
    output = []
    groups = [("all", pd.Series(True, index=rows.index))]
    groups.extend((str(quarter), dates.dt.quarter.eq(quarter)) for quarter in range(1, 5))
    for group, group_mask in groups:
        common = paired & group_mask
        actual = rows.actual.loc[common].to_numpy()
        labels = severe.loc[common].to_numpy()
        ids = episode_ids.loc[common].to_numpy()
        start = onsets[common.to_numpy()]
        observed = episode_ids.loc[group_mask].nunique()
        for delay, predictions in forecasts.items():
            for model, column, cutoff in (
                *((model, model, physical_threshold) for model in POINT_MODELS),
                ("classifier_default", PROBABILITY, 0.50),
                ("classifier_earlier_f1", PROBABILITY, thresholds[delay]),
            ):
                estimated = predictions.loc[common, column].to_numpy()
                probability = column == PROBABILITY
                alerted = estimated >= cutoff if probability else estimated > cutoff
                if labels.any() and not labels.all():
                    precision, recall, _ = precision_recall_curve(labels, estimated)
                    pr_auc = auc(recall, precision)
                    average_precision = average_precision_score(labels, estimated)
                else:
                    pr_auc = average_precision = np.nan
                error = estimated - actual if not probability else np.full(len(actual), np.nan)
                output.append(dict(
                    product=name, delay_hours=delay, quarter=group, model=model, threshold=cutoff,
                    scored=len(actual), severe=int(labels.sum()), pr_auc=pr_auc,
                    average_precision=average_precision,
                    overall_mae=np.mean(abs(error)) if len(error) else np.nan,
                    severe_bias=np.mean(error[labels]) if labels.any() else np.nan,
                    **alert_scores(labels, alerted),
                    **episode_scores(labels, alerted, ids, start, observed),
                ))
    return output
