"""Issue-time reference forecasts and a fixed, fold-fitted ridge baseline."""

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from phase2.common import ROOT
from phase3a.access import require_development_targets
from phase3a.sources import DAY, HOUR, checked
from .design import DAILY, END, START, TARGET, development_data, folds, model_inputs, release


def ridge_pipeline(features):
    categorical = [c for c in features if c in {
        "station_id", "season", "bulletin_season", "lead_hours", "day_of_week", "bulletin_day_of_week"
    }]
    numeric = [c for c in features if c not in categorical]
    numeric_steps = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                  StandardScaler())
    encoding = ColumnTransformer([
        ("numeric", numeric_steps, numeric),
        ("categories", OneHotEncoder(handle_unknown="ignore"), categorical),
    ], sparse_threshold=1.0)
    return make_pipeline(encoding, Ridge(alpha=10, solver="lsqr", tol=1e-6))


def hourly_references(history, issue, target_start, delay):
    """Use interval starts as source keys. The caller supplies one accepted station run."""
    valid = history.dropna().sort_index()
    latest_start = issue - (delay + 1) * HOUR
    # If yesterday's same clock hour was late, the preceding day's slot is eligible.
    seasonal_start = target_start - DAY
    seasonal_start = seasonal_start.where(seasonal_start <= latest_start, seasonal_start - DAY)
    latest = np.full(len(issue), np.nan)
    if len(valid):
        pos = valid.index.get_indexer(latest_start, method="pad")
        found = pos >= 0
        latest[found] = valid.to_numpy()[pos[found]]
        actual_start = valid.index.take(pos[found])
        if (actual_start + (delay + 1) * HOUR > issue[found]).any():
            raise ValueError("Late observation in persistence")
    if (seasonal_start + (delay + 1) * HOUR > issue).any():
        raise ValueError("Late seasonal reference")
    return latest, history.reindex(seasonal_start).to_numpy()


def reference_forecasts(clocks, inputs, name, delay):
    if name == DAILY:
        if not clocks.issue_time_utc.diff().dropna().eq(DAY).all():
            raise ValueError("Daily history requires one ordered row per day")
        recent = inputs.aqi_lag_2d.astype(float)
        return pd.DataFrame(dict(latest=recent.ffill(), seasonal=inputs.aqi_lag_7d.astype(float),
                                 rolling=recent.rolling(7, min_periods=5).mean()))

    require_development_targets(clocks.interval_start_ist)
    out = pd.DataFrame(dict(latest=np.nan, seasonal=np.nan, rolling=inputs.pm25_mean_24h),
                       index=inputs.index)
    _, manifest = release(delay)
    # Exact intraday reference values are absent from the frozen issue snapshot.
    # Read only accepted observation partitions named by that snapshot's provenance.
    for station, indices in inputs.groupby("station_id", sort=False).groups.items():
        rows = clocks.loc[indices]
        parts = []
        for year in sorted(rows.interval_start_ist.dt.year.unique()):
            key = f"data/experimental/observations_v2/hourly/{station}_{year}.parquet"
            path = ROOT / key
            checked(path, manifest["source_sha256"][key])
            raw = pq.read_table(path, columns=["station_id", "start_utc", "pm25"]).to_pandas()
            if not raw.station_id.eq(station).all():
                raise ValueError("Reference station mismatch")
            parts.append(raw.set_index("start_utc").pm25)
        # Development years are exactly 2023 and 2024, hence no intervening year.
        history = pd.concat(parts)
        latest, seasonal = hourly_references(history, pd.DatetimeIndex(rows.issue_time_utc),
                                             pd.DatetimeIndex(rows.interval_start_ist), delay)
        out.loc[rows.index, "latest"] = latest
        out.loc[rows.index, "seasonal"] = seasonal
    return out


def scoring_rows(frame, inputs, name):
    date_key = END[name] if name == DAILY else START[name]
    dev = frame[date_key].dt.year.eq(2024)
    return pd.DataFrame(dict(
        issue=frame.issue_time_utc, start=frame[START[name]], actual=frame[TARGET[name]].astype(float),
        station="Delhi" if name == DAILY else inputs.station_id,
        horizon=18 if name == DAILY else inputs.lead_hours,
        season=inputs.bulletin_season if name == DAILY else inputs.season,
    )).loc[dev]


def replay(name, delay):
    frame, entry = development_data(name, delay)
    splits = list(folds(frame, name, delay))
    inputs = model_inputs(frame, entry)
    predictions = reference_forecasts(frame[["issue_time_utc", START[name]]], inputs, name, delay)
    predictions["ridge"] = np.nan
    receipts = []
    for train, valid, receipt in splits:
        estimator = ridge_pipeline(entry["feature_columns"])
        estimator.fit(inputs.iloc[train], frame[TARGET[name]].iloc[train].astype(float))
        predictions.loc[valid, "ridge"] = estimator.predict(inputs.iloc[valid])
        receipts.append(dict(product=name, delay_hours=delay, **receipt))
    rows = scoring_rows(frame, inputs, name)
    return rows.reset_index(drop=True), predictions.loc[rows.index].reset_index(drop=True), receipts
