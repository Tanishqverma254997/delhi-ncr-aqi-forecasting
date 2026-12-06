"""Deterministic synthetic bundles for exercising the API and dashboard from a fresh clone."""

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from phase4.design import DAILY, HOURLY
from .artifacts import Bundle
from .contracts import DemoManifest, Feature

FIXTURE = Path(__file__).with_name("synthetic_fixture.json")


@dataclass(frozen=True)
class FixtureRegressor:
    """Apply a handwritten response curve to synthetic inputs. There is no fitted estimator."""

    intercept: float
    multiplier: float
    hourly_offsets: tuple[float, ...] = ()

    def predict(self, frame):
        pollution = frame.pm25_mean_24h.fillna(frame.pm25_at_cutoff).to_numpy(dtype=float)
        values = self.intercept + self.multiplier * pollution
        if self.hourly_offsets:
            values += np.asarray(self.hourly_offsets)[frame.lead_hours.to_numpy(dtype=int) - 2]
        return values


def synthetic_bundles():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    signal = ["pm25_at_cutoff", "pm25_mean_24h"]
    shared = [Feature(name=name, kind="number") for name in signal]
    bundles = {}
    for product in (DAILY, HOURLY):
        features = shared.copy()
        station_ids = []
        if product == HOURLY:
            features.extend([Feature(name="station_id", kind="text"), Feature(name="lead_hours", kind="integer")])
            station_ids = fixture["station_ids"]
        values = fixture["products"][product]
        manifest = DemoManifest(
            format_version=1, version=fixture["version"], product=product, feature_schema="synthetic-v1",
            features=features, signal_features=signal, station_delay_hours=3, station_ids=station_ids,
        )
        bundles[product] = Bundle(manifest, FixtureRegressor(
            values["intercept"], values["multiplier"], tuple(values.get("hourly_offsets", ())),
        ))
    return bundles
