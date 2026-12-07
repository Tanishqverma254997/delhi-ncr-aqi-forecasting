"""Build demonstration rows or retrieve issue-time features for historical replay."""

from datetime import date

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from phase2d.calendar_features import SEASONS
from phase3a.access import require_development_targets
from phase3a.sources import checked
from phase4.design import DAILY, END, HOURLY, RELEASES, START, model_inputs, release
from .contracts import ForecastError, ForecastRequest, Manifest, ModelSchema, Schedule


class Phase3Replay:
    """Read only the allowlisted predictors and keys for one development issue."""

    def __init__(self, manifest: Manifest):
        self.product = manifest.product
        delay = manifest.station_delay_hours
        folder, release_manifest = release(delay)
        self.entry = release_manifest["products"][self.product]
        if (manifest.feature_schema != "phase3a-v1"
                or manifest.release_manifest_sha256 != RELEASES[delay][1]
                or manifest.release_product_sha256 != self.entry["sha256"]
                or [feature.name for feature in manifest.features] != self.entry["feature_columns"]):
            raise ValueError("Bundle and replay release describe different features")
        self.path = folder / f"{self.product}.parquet"
        checked(self.path, self.entry["sha256"])

    def read(self, schedule: Schedule, station: str | None) -> pd.DataFrame:
        start_key, end_key = START[self.product], END[self.product]
        target_key = end_key if self.product == DAILY else start_key
        targets = schedule.ends if self.product == DAILY else schedule.starts
        require_development_targets(targets)
        filters = [(target_key, "in", list(map(pd.Timestamp, targets))),
                   ("issue_time_utc", "=", pd.Timestamp(schedule.issue))]
        if self.product == HOURLY:
            filters.append(("station_id", "=", station))
        table = pq.read_table(
            self.path, filters=filters,
            columns=["issue_time_utc", start_key, end_key, *self.entry["feature_columns"]],
        )
        frame = table.to_pandas().sort_values(start_key, ignore_index=True)
        if frame.empty:
            raise ForecastError(404, "replay_not_found", "No archived features for this date and station")
        if (list(frame[start_key]) != list(schedule.starts)
                or list(frame[end_key]) != list(schedule.ends)
                or not frame.issue_time_utc.eq(schedule.issue).all()):
            raise ValueError("Archive rows disagree with the issue schedule")
        if self.product == HOURLY and list(frame.lead_hours) != list(range(2, 26)):
            raise ValueError("Archive leads disagree with the issue schedule")
        return model_inputs(frame, self.entry)


def demo_inputs(manifest: ModelSchema, request: ForecastRequest, station: str | None) -> pd.DataFrame:
    target: date = request.target_date
    season = SEASONS[target.month - 1]
    derived = ({"bulletin_day_of_week": target.weekday(), "bulletin_season": season}
               if manifest.product == DAILY else
               {"day_of_week": target.weekday(), "season": season,
                "station_id": station, "lead_hours": list(range(2, 26))})
    allowed = {feature.name for feature in manifest.features} - derived.keys()
    supplied = request.features or {}
    if supplied.keys() - allowed:
        raise ForecastError(422, "invalid_features", "Feature names must be in the schema and omit derived fields")
    values = {}
    for feature in manifest.features:
        name = feature.name
        value = supplied.get(name)
        if value is not None:
            if feature.kind == "text":
                valid = isinstance(value, str) and (feature.categories is None or value in feature.categories)
            elif feature.kind == "integer":
                valid = type(value) is int and -(2**53) < value < 2**53
            else:
                valid = type(value) in {int, float} and abs(value) <= float(np.finfo("float32").max)
            if not valid:
                raise ForecastError(422, "invalid_features", f"Invalid {feature.kind} feature: {name}")
        values[name] = derived.get(name, np.nan if value is None else value)
    rows = 1 if manifest.product == DAILY else 24
    return pd.DataFrame(values, index=range(rows))
