"""Score frozen 2024 forecasts on one paired population per product."""

from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from phase3a.sources import DAY, HOUR, ZONE
from .baselines import replay
from .design import DAILY, HOURLY

RESULTS = Path(__file__).resolve().parent / "results"


def metrics(actual, predicted):
    if not len(actual):
        return dict(mae=np.nan, rmse=np.nan, bias=np.nan, r2=np.nan)
    error = predicted - actual
    mse = np.mean(error**2)
    variance = np.var(actual)
    return dict(mae=np.mean(abs(error)), rmse=np.sqrt(mse), bias=np.mean(error),
                r2=1 - mse / variance if variance > 0 else np.nan)


def severe_threshold(name):
    return 400 if name == DAILY else 250


def severe_episodes(rows, name):
    """A missing/non-severe target or a gap in the station clock breaks a run."""
    severe = rows.actual.gt(severe_threshold(name))
    ordered = rows[severe].sort_values(["station", "start"])
    interval = DAY if name == DAILY else HOUR
    new_run = ordered.station.ne(ordered.station.shift()) | ordered.start.diff().ne(interval)
    ids = new_run.cumsum().reindex(rows.index)
    return severe, ids


def common_population(rows, forecasts):
    common = rows.actual.notna()
    for predictions in forecasts.values():
        if not predictions.index.equals(rows.index) or np.isinf(predictions.to_numpy()).any():
            raise ValueError("Misaligned or infinite forecast")
        common &= predictions.notna().all(axis=1)
    return common


def validation_dates(name, rows):
    start = rows.start.dt.tz_convert(ZONE)
    dates = start + 8 * HOUR if name == DAILY else start.dt.normalize()
    issued_for = rows.issue.dt.tz_convert(ZONE) + 2 * HOUR
    if (not dates.dt.year.eq(2024).all() or not dates.eq(issued_for).all()
            or rows.duplicated(["station", "start"]).any()):
        raise ValueError("Expected unique 2024 development targets")
    return dates


def score(name, rows, forecasts):
    target_midnight = validation_dates(name, rows)
    known = rows.actual.notna()
    common = common_population(rows, forecasts)
    severe, episodes = severe_episodes(rows, name)
    groups = [("overall", "all", rows.index), ("severity", "severe", rows.index[severe]),
              ("severity", "below_threshold", rows.index[known & ~severe])]
    for column in ("horizon", "season", "station"):
        groups.extend((column, key, idx) for key, idx in rows.groupby(column).groups.items())
    groups.extend(("quarter", key, idx) for key, idx in rows.groupby(target_midnight.dt.quarter).groups.items())
    output = []
    for kind, key, idx in groups:
        paired = idx[common.loc[idx]]
        actual = rows.actual.loc[paired].to_numpy()
        labels = int(known.loc[idx].sum())
        for delay, predictions in forecasts.items():
            for model, predicted in predictions.items():
                available = predicted.loc[idx].notna()
                count = int((available & known.loc[idx]).sum())
                record = dict(product=name, delay_hours=delay, model=model, breakdown=kind,
                              group=key, scheduled=len(idx), labels=labels,
                              predictions=int(available.sum()), missing_on_labeled=labels-count,
                              coverage_on_labeled=count / labels if labels else np.nan,
                              common_scored=len(paired))
                estimate = predicted.loc[paired].to_numpy()
                record.update(metrics(actual, estimate))
                if kind == "severity" and key == "severe":
                    ep = episodes.loc[paired]
                    error = pd.Series(abs(actual - estimate), index=paired)
                    record.update(episodes_observed=episodes.nunique(), episodes_scored=ep.nunique(),
                                  episode_mean_mae=error.groupby(ep).mean().mean(),
                                  severe_recall=np.mean(estimate > severe_threshold(name))
                                  if len(estimate) else np.nan)
                output.append(record)
    return output


def main():
    metrics_rows, fold_rows = [], []
    for name in (DAILY, HOURLY):
        forecasts = {}
        keys = None
        for delay in (3, 6):
            print(f"Replaying {name}, {delay} h", flush=True)
            rows, predictions, receipts = replay(name, delay)
            if keys is None:
                keys = rows
            else:
                pd.testing.assert_frame_equal(keys, rows)
            forecasts[delay] = predictions
            fold_rows.extend(receipts)
        metrics_rows.extend(score(name, keys, forecasts))
    RESULTS.mkdir(exist_ok=True)
    pd.DataFrame(metrics_rows).to_csv(RESULTS / "development_metrics.csv", index=False,
                                     float_format="%.8f", lineterminator="\n")
    pd.DataFrame(fold_rows).to_csv(RESULTS / "folds.csv", index=False, lineterminator="\n")


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        main()
