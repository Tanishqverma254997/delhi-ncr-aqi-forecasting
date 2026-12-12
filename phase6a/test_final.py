"""Only mocked archives and a temporary synthetic test release."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import pandas as pd

from phase4.design import DAILY, HOURLY
from phase10.artifacts import load_release
from phase10.test_artifacts import fixtures
from phase10.train import publish
from .api import create_app


class FinalAPI(unittest.TestCase):
    def test_no_silent_fallback(self):
        with patch.dict("os.environ", {"AQI_RELEASE": "missing", "AQI_RELEASE_SHA256": "0"*64}):
            with TestClient(create_app(profile="final")) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                self.assertEqual(client.get("/health/ready").status_code, 503)
                for mode in ("live", "historical_replay"):
                    response = client.post("/forecasts/daily-aqi", json={"target_date": "2025-01-01", "mode": mode})
                    self.assertEqual(response.status_code, 503)
                    self.assertNotIn("forecasts", response.json())

    def test_final_contract_on_synthetic_fixtures(self):
        frames = fixtures()

        class FakeReplay:
            def __init__(self, product, delay):
                self.product = product
                self.delay = delay

            def read(self, schedule, station):
                frame = frames[self.product].iloc[:len(schedule.starts)].copy()
                frame["pm25_latest_end_utc"] = pd.Timestamp(schedule.issue) - pd.Timedelta(hours=self.delay)
                return frame

        with TemporaryDirectory() as temp:
            dest = Path(temp) / "synthetic-test-final"
            sha = publish(dest, synthetic_frames=frames)
            release = load_release(dest, sha, synthetic_test=True)
            for entry in release[0]["models"].values():
                entry["training"] = {"source": "synthetic fixture"}
            for delay in (3, 6):
                with (patch.dict("os.environ", {"AQI_RELEASE": str(dest), "AQI_RELEASE_SHA256": sha,
                                               "AQI_DELAY_HOURS": str(delay)}),
                      patch("phase6a.final.load_release", return_value=release),
                      patch("phase6a.final.FinalReplay", FakeReplay),
                      TestClient(create_app(profile="final")) as client):
                    self.assertEqual(client.get("/health/ready").status_code, 200)
                    self.assertEqual(client.get("/models/provenance").json()["sha256"], sha)
                    self.assertIn("41.67%", client.get("/models").json()["models"][DAILY]["limitation"])
                    for product in (DAILY, HOURLY):
                        path = "/forecasts/" + product.replace("_", "-")
                        body = {"mode": "historical_replay", "target_date": "2025-01-01"}
                        if product == HOURLY:
                            body["station_id"] = "site_301"
                        response = client.post(path, json=body)
                        self.assertEqual(response.status_code, 200, response.text)
                        data = response.json()
                        self.assertEqual(data["assumed_station_delay_hours"], delay)
                        self.assertEqual(data["observation_cutoff_utc"], data["latest_observation_utc"])
                        self.assertEqual(len(data["forecasts"]), 1 if product == DAILY else 24)
                        for row in data["forecasts"]:
                            warning = row["warning"]
                            self.assertEqual(warning["severe"], warning["score"] > (400 if product == DAILY else 250))
                        for extra in ({"target_date": "2024-01-01"}, {"mode": "live"}, {"features": {}},
                                      {"warning_policy": "classifier_threshold"}):
                            self.assertIn(client.post(path, json=body | extra).status_code, (422, 503))
