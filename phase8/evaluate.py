"""One authorized, fixed-origin 2025 replay of the Phase 8A configuration."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits
from xgboost import XGBRegressor

from phase3a.access import require_development_targets, require_full_release_access
from phase3a.sources import EXPERIMENTAL, HOUR, ZONE, checked, read_json
from phase3b.features import integrate, partition
from phase4.baselines import ridge_pipeline
from phase4.design import DAILY, HOURLY, START, END, TARGET, release
from phase4.evaluate import metrics, severe_episodes
from phase5.models import constrain, encode_categories
from phase5b.scoring import alert_scores, episode_scores
from phase7.data import load_development_weather_frame, target_date_key, _verify_weather_alignment

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "frozen_models.json"
BOUNDARY = pd.Timestamp("2024-12-31 22:00", tz=ZONE)
PACKAGES = ("numpy", "pandas", "pyarrow", "scikit-learn", "scipy", "xgboost", "optuna", "threadpoolctl")


def versions():
    return {"python": platform.python_version(), **{p: version(p) for p in PACKAGES}}


def text_digest(path):
    """Hash UTF-8 text with checkout line endings normalized to LF."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def training_rows(frame, product, delay, issue=BOUNDARY):
    require_development_targets(frame[target_date_key(product)])
    last_end = frame[END[product]].groupby(frame.issue_time_utc).transform("max")
    first_start = issue + (-6 if product == DAILY else 2) * HOUR
    available = last_end + (24 if product == DAILY else delay) * HOUR
    eligible = frame.issue_time_utc.lt(issue) & last_end.le(first_start) & available.le(issue)
    rows = frame.loc[eligible & frame[TARGET[product]].notna()]
    if rows.empty or not np.isfinite(rows[TARGET[product]].to_numpy(dtype=float)).all():
        raise ValueError("Invalid training labels")
    return rows


def predict(spec, train, test, product, threshold):
    features = spec["features"]
    x, other = train[features], test[features]
    y = train[TARGET[product]].to_numpy(dtype=float)
    if spec["family"] == "ridge":
        estimator = ridge_pipeline(features)
        estimator[-1].set_params(**spec["params"])
        estimator.fit(x, y)
    else:
        x, other = encode_categories(x, other)
        estimator = XGBRegressor(**spec["params"])
        weight = spec["severe_weight"]
        estimator.fit(x, y, sample_weight=np.where(y > threshold, weight, 1.) if weight != 1 else None)
    pred = estimator.predict(other).astype(float)
    if not np.isfinite(pred).all():
        raise ValueError("Non-finite scheduled prediction")
    return constrain(product, pred)


def weather_tables(manifest):
    folder = EXPERIMENTAL / manifest["holdout_weather"]["release"]
    checked(folder / "manifest.json", manifest["holdout_weather"]["sha256"])
    metadata = read_json(folder / "manifest.json")
    directory = HERE.parent / "reports/meteorology/STATION_GRID_POINTS.json"
    checked(directory, metadata["validation_inputs"][directory.name])
    sites = {s["id"] for s in read_json(directory)["stations"]}
    daily, hourly = [], []
    for day in pd.date_range("2024-12-31", periods=365, tz="UTC"):
        date = day.date().isoformat()
        for name in ("receipt.json", "hourly.parquet"):
            checked(folder / date / name, metadata["files"][f"{date}/{name}"])
        receipt = read_json(folder / date / "receipt.json")
        if receipt["issue_date"] != date or pd.Timestamp(receipt["init_utc"]) != day + 6 * HOUR:
            raise ValueError("Wrong GFS cycle")
        aq, pm = partition(pd.read_parquet(folder / date / "hourly.parquet"), day + 16.5 * HOUR, sites)
        daily.append(aq)
        hourly.append(pm)
    return {DAILY: pd.DataFrame(daily), HOURLY: pd.concat(hourly, ignore_index=True)}


def holdout_table(product, delay, weather, hashes, authorized=False):
    require_full_release_access(authorized)
    folder, metadata = release(delay)
    path = folder / f"{product}.parquet"
    checked(path, hashes[f"phase3a_{product}_parquet_sha256"])
    clock = target_date_key(product)
    frame = pq.read_table(path, filters=[
        (clock, ">=", pd.Timestamp("2025", tz=ZONE)), (clock, "<", pd.Timestamp("2026", tz=ZONE))
    ]).to_pandas()
    dates = frame[clock].dt.tz_convert(ZONE).dt.normalize()
    coverage = metadata["products"][product]["coverage_by_target_year"]["2025"]
    if (not dates.dt.year.eq(2025).all() or dates.nunique() != 365
            or not frame.issue_time_utc.eq(dates - 2 * HOUR).all()
            or len(frame) != coverage["rows"] or frame[TARGET[product]].count() != coverage["targets"]):
        raise ValueError("Incomplete or misaligned holdout schedule")
    if (not frame.obs_latest_eligible_end_utc.eq(frame.issue_time_utc - delay * HOUR).all()
            or frame.pm25_latest_assumed_available_at_utc.gt(frame.issue_time_utc).any()):
        raise ValueError("Pollution input unavailable at issue")
    result = integrate(frame, weather, product)
    _verify_weather_alignment(result, product)
    return result


def score(frame, predictions, product, threshold):
    rows = pd.DataFrame(dict(start=frame[START[product]], actual=frame[TARGET[product]].astype(float),
                             station="Delhi" if product == DAILY else frame.station_id))
    if rows.duplicated(["station", "start"]).any() or np.isinf(rows.actual).any():
        raise ValueError("Invalid evaluation population")
    labels, ids = severe_episodes(rows, product)
    onset = rows.start.eq(rows.start.groupby(ids).transform("min"))
    groups = [("overall", "all", rows.index)]
    season = "bulletin_season" if product == DAILY else "season"
    for column in ([season] if product == DAILY else [season, "station_id"]):
        groups.extend((column, str(key), idx) for key, idx in frame.groupby(column, observed=True).groups.items())
    output = []
    for level, key, idx in groups:
        paired = idx[rows.actual.loc[idx].notna()]
        actual = rows.actual.loc[paired].to_numpy()
        severe = labels.loc[paired].to_numpy()
        for name, prediction in predictions.items():
            series = pd.Series(prediction, index=frame.index)
            if not np.isfinite(series.loc[idx]).all():
                raise ValueError("Missing scheduled prediction")
            values = series.loc[paired].to_numpy()
            alerts = values > threshold
            output.append(dict(model=name, breakdown=level, group=key, scheduled=len(idx), predicted=len(idx),
                               labeled=len(paired), missing_labels=len(idx)-len(paired),
                               missing_weather_points=int(frame.loc[idx, "weather_point_missing"].sum()),
                               **metrics(actual, values), **alert_scores(severe, alerts),
                               **episode_scores(severe, alerts, ids.loc[paired].to_numpy(),
                                                onset.loc[paired].to_numpy(), ids.loc[idx].nunique())))
    return output


def run(authorized=False):
    require_full_release_access(authorized)
    checked(MANIFEST, (HERE / "freeze.sha256").read_text().strip())
    frozen = read_json(MANIFEST)
    if versions() != frozen["software"]:
        raise ValueError("Environment differs from the freeze")
    for name, sha in frozen["text_sha256_lf"].items():
        if text_digest(HERE.parent / name) != sha:
            raise ValueError(f"Frozen evaluator or protocol changed: {name}")
    destination = HERE / "historical_results"
    if destination.exists():
        raise FileExistsError(destination)
    weather = weather_tables(frozen)
    output = []
    with threadpool_limits(limits=2):
        for product, config in frozen["products"].items():
            paired = None
            for delay in (3, 6):
                dev, _, hashes = load_development_weather_frame(product, delay)
                if hashes != config["sources"][str(delay)]:
                    raise ValueError("Training provenance differs from freeze")
                train = training_rows(dev, product, delay)
                if len(train) != config["training"][str(delay)]["rows"]:
                    raise ValueError("Training population changed")
                test = holdout_table(product, delay, weather[product], hashes, authorized)
                keys = ["issue_time_utc", START[product], END[product]]
                if product == HOURLY:
                    keys.append("station_id")
                population = test.set_index(keys, verify_integrity=True)[TARGET[product]].sort_index()
                if paired is not None:
                    pd.testing.assert_series_equal(paired, population)
                paired = population
                values = {name: predict(spec, train, test, product, config["threshold"])
                          for name, spec in config["models"].items()}
                values["training_median"] = np.full(len(test), train[TARGET[product]].median())
                output.extend(dict(product=product, delay_hours=delay, **row)
                              for row in score(test, values, product, config["threshold"]))
    with TemporaryDirectory(dir=HERE) as tmp:
        stage = Path(tmp) / "results"
        stage.mkdir()
        pd.DataFrame(output).to_csv(stage / "metrics.csv", index=False)
        (stage / "freeze.sha256").write_text(hashlib.sha256(MANIFEST.read_bytes()).hexdigest() + "\n")
        stage.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-holdout-labels", action="store_true")
    run(parser.parse_args().allow_holdout_labels)
