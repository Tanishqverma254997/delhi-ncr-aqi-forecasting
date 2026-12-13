"""Only mocked archives and a temporary synthetic test release."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import pandas as pd

from phase4.design import DAILY, HOURLY, START, END, TARGET
from phase3a.sources import HOUR
from .contracts import schedule_for
from .final import FinalReplay
from phase10.artifacts import load_release
from phase10.test_artifacts import fixtures
from phase10.train import publish
from .api import create_app


class FinalAPI(unittest.TestCase):
    def test_parity_requires_explicit_label_access(self):
        from phase10.verify_replay import run
        with patch("phase10.verify_replay.weather_tables") as weather:
            with self.assertRaises(PermissionError):
                run()
            weather.assert_not_called()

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
                self.station_ids = ["site_301", "site_6060"] if product == HOURLY else []

            def read(self, schedule, station):
                frame = frames[self.product].iloc[:len(schedule.starts)].copy()
                frame["pm25_latest_end_utc"] = pd.Timestamp(schedule.issue) - pd.Timedelta(hours=self.delay)
                if station == "site_6060":
                    frame["station_id"] = station
                    frame[["pm25_at_cutoff", "pm25_mean_24h", "pm25_mean_168h"]] = float("nan")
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
                    inventory = client.get("/models").json()["models"][HOURLY]["artifact"]["station_ids"]
                    self.assertEqual(inventory, ["site_301", "site_6060"])
                    sparse = dict(target_date="2025-01-01", mode="historical_replay", station_id="site_6060")
                    path = "/forecasts/hourly-pm25"
                    response = client.post(path, json=sparse)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertIn("pm25_mean_168h", response.json()["forecasts"][0]["missing_features"])
                    self.assertEqual(client.post(path, json=sparse | {"station_id": "site_302"}).status_code, 404)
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

    def test_parquet_projection_and_late_observation(self):
        # Exercise real UTC filters, IST interval joins and metadata checks on synthetic files.
        for product in (DAILY, HOURLY):
            schedule = schedule_for(product, date(2025, 1, 1))
            issue = pd.Timestamp(schedule.issue)
            frame = pd.DataFrame({START[product]: schedule.starts, END[product]: schedule.ends,
                                  "issue_time_utc": issue, "obs_latest_eligible_end_utc": issue - 3 * HOUR,
                                  "pm25_latest_end_utc": issue - 3 * HOUR,
                                  "pm25_latest_assumed_available_at_utc": issue, TARGET[product]: -999})
            features = []
            if product == HOURLY:
                frame = frame.assign(latitude=28.7, longitude=77.2, station_id="site_301", lead_hours=range(2, 26))
                features = ["latitude", "longitude", "station_id", "lead_hours"]
            weather = frame[["issue_time_utc", START[product]]].assign(station_id="site_301")
            from phase3b.features import columns
            for name in columns(HOURLY):
                weather[name] = 0.
            with (TemporaryDirectory() as tmp, patch("phase6a.final.checked"),
                  patch("phase6a.final.partition", return_value=({"issue_time_utc": issue}, weather))):
                archive = FinalReplay.__new__(FinalReplay)
                archive.path = Path(tmp) / "fixture.parquet"
                archive.product, archive.delay, archive.features = product, 3, features
                archive.weather, archive.sites = Path(tmp), {"site_301"}
                folder = Path(tmp) / "2024-12-31"
                folder.mkdir()
                (folder / "receipt.json").write_text(
                    '{"issue_date":"2024-12-31","init_utc":"2024-12-31T06:00:00Z"}')
                weather.to_parquet(folder / "hourly.parquet", index=False)
                archive.weather_meta = {"files": {"2024-12-31/receipt.json": "", "2024-12-31/hourly.parquet": ""}}
                frame.to_parquet(archive.path, index=False)
                result = archive.read(schedule, "site_301" if product == HOURLY else None)
                self.assertNotIn(TARGET[product], result)
                self.assertEqual(len(result), len(schedule.starts))
                frame["pm25_latest_assumed_available_at_utc"] = issue + HOUR
                frame.to_parquet(archive.path, index=False)
                with self.assertRaisesRegex(ValueError, "snapshot"):
                    archive.read(schedule, "site_301" if product == HOURLY else None)
