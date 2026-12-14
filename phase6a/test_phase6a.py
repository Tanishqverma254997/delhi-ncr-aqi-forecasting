"""Serving tests use synthetic data and temporary artifacts."""

from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.dummy import DummyClassifier, DummyRegressor

from phase2.common import digest
from phase4.design import DAILY, HOURLY, RELEASES
from .api import create_app
from .artifacts import ESTIMATORS, Bundle, load_bundle, publish_bundle, runtime_versions
from .contracts import ForecastError, ForecastRequest, HOUR, HourlyRequest, Manifest, schedule_for
from .inference import forecast
from .inputs import Phase3Replay
from .train import build

TARGET_DATE = "2024-10-15"
STATION = "site_301"
SIGNAL = "pm25_mean_24h"


def fixture_metadata(product, classifier=False):
    first = schedule_for(product, date(2024, 10, 1))
    last_end = first.starts[0] - 24 * HOUR
    delay = 24 if product == DAILY else 3
    features = [{"name": SIGNAL, "kind": "number"}, {"name": "latitude", "kind": "number"}]
    if product == HOURLY:
        features += [{"name": "station_id", "kind": "text", "categories": [STATION]},
                     {"name": "lead_hours", "kind": "integer"}]
    return dict(
        format_version=1, version="test-v1", product=product, family="ridge",
        feature_schema="phase3a-v1", features=features, signal_features=[SIGNAL],
        station_delay_hours=3, release_manifest_sha256=RELEASES[3][1], release_product_sha256="b" * 64,
        training=dict(
            quarter=4, first_validation_issue_utc=first.issue, first_validation_start=first.starts[0],
            last_train_end=last_end, last_train_available=last_end + delay * HOUR,
            training_issues=2, purged_issues=1, training_labels=2, validation_issues=1, validation_rows=1,
        ),
        created_at_utc=first.issue, versions=runtime_versions(), regression_config={"test": True},
        classifier_config={"test": True} if classifier else None, station_ids=[STATION] if product == HOURLY else [],
    )


def constant_model(value):
    return DummyRegressor(strategy="constant", constant=value).fit([[0], [1]], [0, 1])


def demo_body(**fields):
    return {"mode": "demonstration", "target_date": TARGET_DATE, "features": {SIGNAL: 100}, **fields}


class InferenceTests(unittest.TestCase):
    def test_forecast_clocks(self):
        target = date.fromisoformat(TARGET_DATE)
        daily, hourly = schedule_for(DAILY, target), schedule_for(HOURLY, target)
        self.assertEqual(daily.issue, datetime(2024, 10, 14, 16, 30, tzinfo=timezone.utc))
        self.assertEqual(daily.issue, hourly.issue)
        self.assertEqual(daily.ends[0] - daily.starts[0], 24 * HOUR)
        self.assertEqual((daily.ends[0] - daily.issue) // HOUR, 18)
        self.assertEqual([(start - hourly.issue) // HOUR for start in hourly.starts], list(range(2, 26)))

    def test_bounds_and_strict_warning_thresholds(self):
        for product, request, raw, expected, severe in (
            (DAILY, ForecastRequest, 525, 500, True),
            (DAILY, ForecastRequest, 400, 400, False),
            (HOURLY, HourlyRequest, -20, 0, False),
            (HOURLY, HourlyRequest, 550, 550, True),
            (HOURLY, HourlyRequest, 250, 250, False),
        ):
            with self.subTest(product=product, raw=raw):
                manifest = Manifest(**fixture_metadata(product), estimator_sha256="a" * 64)
                inputs = demo_body(**({"station_id": STATION} if product == HOURLY else {}))
                result = forecast(Bundle(manifest, constant_model(raw)), request(**inputs))
                self.assertEqual(result.forecasts[0].value, expected)
                self.assertEqual(result.forecasts[0].warning.severe, severe)
                self.assertEqual(result.forecasts[0].missing_features, ["latitude"])

    def test_invalid_model_output_is_rejected(self):
        manifest = Manifest(**fixture_metadata(DAILY), estimator_sha256="a" * 64)
        regressor = constant_model(300)
        with patch.object(regressor, "predict", return_value=np.array([np.inf])):
            with self.assertRaisesRegex(ValueError, "invalid outputs"):
                forecast(Bundle(manifest, regressor), ForecastRequest(**demo_body()))

    def test_bundle_cutoff_validation_and_checksum_before_loading(self):
        with TemporaryDirectory() as folder:
            destination = Path(folder) / "test-v1"
            metadata = fixture_metadata(DAILY)
            publish_bundle(destination, metadata, constant_model(300))
            self.assertEqual(load_bundle(destination, DAILY).manifest.version, "test-v1")
            with self.assertRaises(FileExistsError):
                publish_bundle(destination, metadata, constant_model(200))
            with self.assertRaisesRegex(ValueError, "endpoint product"):
                load_bundle(destination, HOURLY)
            (destination / ESTIMATORS).write_bytes(b"changed")
            with patch("phase6a.artifacts.joblib.load") as deserialize:
                with self.assertRaisesRegex(ValueError, "checksum"):
                    load_bundle(destination, DAILY)
                deserialize.assert_not_called()
            bad = fixture_metadata(DAILY)
            bad["training"]["last_train_end"] += 48 * HOUR
            with self.assertRaisesRegex(ValueError, "training cutoff"):
                Manifest(**bad, estimator_sha256="a" * 64)

    def test_training_rejects_a_2025_target_before_estimator_setup(self):
        forbidden = schedule_for(DAILY, date(2025, 1, 1))
        frame = pd.DataFrame({"issue_time_utc": [forbidden.issue], "window_end_ist": [forbidden.ends[0]]})
        with (TemporaryDirectory() as folder,
              patch("phase6a.train.ARTIFACT_ROOT", Path(folder)),
              patch("phase6a.train.development_data", return_value=(frame, {})),
              patch("phase6a.train.regression_estimator") as estimator):
            with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
                build(DAILY, "xgboost", 3, 4, "test", False)
            estimator.assert_not_called()
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_replay_projects_only_keys_and_features_and_blocks_2025_before_io(self):
        schedule = schedule_for(DAILY, date.fromisoformat(TARGET_DATE))
        forbidden = schedule_for(DAILY, date(2025, 1, 1))
        with TemporaryDirectory() as folder:
            path = Path(folder) / f"{DAILY}.parquet"
            table = pa.table({
                "issue_time_utc": [forbidden.issue, schedule.issue],
                "window_start_ist": [forbidden.starts[0], schedule.starts[0]],
                "window_end_ist": [forbidden.ends[0], schedule.ends[0]],
                SIGNAL: [70.0, 120.0],
                "latitude": [None, None],
                "target_national_aqi": [999, 333],
            })
            pq.write_table(table, path)
            metadata = fixture_metadata(DAILY) | {"release_product_sha256": digest(path)}
            manifest = Manifest(**metadata, estimator_sha256="a" * 64)
            entry = {"feature_columns": [SIGNAL, "latitude"], "metadata_columns": ["issue_time_utc"],
                     "target_column": "target_national_aqi", "sha256": digest(path)}
            source = {"products": {DAILY: entry}}
            with patch("phase6a.inputs.release", return_value=(Path(folder), source)):
                provider = Phase3Replay(manifest)
            with patch("phase6a.inputs.pq.read_table", wraps=pq.read_table) as read:
                with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
                    provider.read(forbidden, None)
                read.assert_not_called()
                frame = provider.read(schedule, None)
                self.assertEqual(frame[SIGNAL].tolist(), [120.0])
                self.assertEqual(list(frame), [SIGNAL, "latitude"])
                self.assertNotIn(entry["target_column"], read.call_args.kwargs["columns"])
                self.assertEqual(read.call_args.kwargs["filters"][0][0], "window_end_ist")


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        paths = {DAILY: folder / DAILY, HOURLY: folder / HOURLY}
        classifier = DummyClassifier(strategy="prior").fit([[0], [1]], [0, 1])
        publish_bundle(paths[DAILY], fixture_metadata(DAILY, classifier=True), constant_model(300), classifier)
        publish_bundle(paths[HOURLY], fixture_metadata(HOURLY), constant_model(265))
        self.source = self.enterContext(patch("phase6a.api.Phase3Replay"))
        self.source.return_value.read.return_value = pd.DataFrame({SIGNAL: [120], "latitude": [np.nan]})
        app = create_app(paths)
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app), base_url="http://test"))

    async def test_health_and_model_metadata(self):
        self.assertEqual((await self.client.get("/health")).json(), {"status": "ok"})
        ready = await self.client.get("/health/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertFalse(ready.json()["live_available"])
        daily = (await self.client.get("/models")).json()["models"][DAILY]
        self.assertEqual(daily["artifact"]["version"], "test-v1")
        self.assertEqual(daily["target_start_inclusive"], "2024-10-01")
        self.assertEqual(daily["warning_policies"]["classifier_threshold"]["threshold"], 0.5)

    async def test_daily_replay_distinguishes_point_and_classifier(self):
        body = {"mode": "historical_replay", "target_date": TARGET_DATE}
        with self.assertLogs("phase6a", "INFO") as captured:
            point = await self.client.post("/forecasts/daily-aqi", json=body)
        self.assertEqual(point.status_code, 200)
        self.assertEqual(point.json()["input_source"], "phase3a_archive")
        row = point.json()["forecasts"][0]
        self.assertFalse(row["warning"]["severe"])
        self.assertEqual(row["lead_hours"], 18)
        record = json.loads(captured.records[0].getMessage())
        self.assertEqual(record["event"], "forecast_generated")
        self.assertEqual(record["request_id"], point.headers["X-Request-ID"])
        response = await self.client.post(
            "/forecasts/daily-aqi", json=body | {"warning_policy": "classifier_threshold"},
        )
        warning = response.json()["forecasts"][0]["warning"]
        self.assertEqual(warning["score"], 0.50)
        self.assertTrue(warning["severe"])
        self.assertEqual(response.json()["forecasts"][0]["value"], row["value"])

    async def test_hourly_demonstration_returns_all_leads(self):
        result = await self.client.post("/forecasts/hourly-pm25", json=demo_body(station_id=STATION))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["input_source"], "caller_supplied_synthetic")
        self.assertEqual(result.json()["mode"], "demonstration")
        self.assertEqual([row["lead_hours"] for row in result.json()["forecasts"]], list(range(2, 26)))
        self.source.return_value.read.assert_not_called()

    async def test_bad_inputs_do_not_generate_forecasts(self):
        cases = (
            (demo_body(features={SIGNAL: None}), "insufficient_features"),
            (demo_body(features={SIGNAL: "100"}), "invalid_features"),
            (demo_body(features={SIGNAL: True}), "invalid_request"),
            (demo_body(features={SIGNAL: 100, "target_national_aqi": 400}), "invalid_features"),
            (demo_body(target_date=1735669800), "invalid_request"),
            (demo_body(target_date="2024-02-30"), "invalid_request"),
            (demo_body(target_date="2026-12-07"), "outside_replay_period"),
            ({"mode": "historical_replay", "target_date": "2025-01-01"}, "outside_replay_period"),
            ({"mode": "historical_replay", "target_date": TARGET_DATE, "features": {}}, "invalid_request"),
        )
        for body, code in cases:
            with self.subTest(code=code, body=body), self.assertLogs("phase6a", "WARNING") as logs:
                response = await self.client.post("/forecasts/daily-aqi", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertNotIn("forecasts", response.json())
                self.assertEqual(json.loads(logs.records[0].getMessage())["request_id"],
                                 response.headers["X-Request-ID"])
        self.source.return_value.read.assert_not_called()

    async def test_unavailable_station_policy_and_live_mode(self):
        path = "/forecasts/hourly-pm25"
        for body, status, code in (
            (demo_body(station_id="site_999"), 404, "station_not_found"),
            (demo_body(station_id=STATION, warning_policy="classifier_threshold"), 422, "policy_unavailable"),
            ({"mode": "live", "target_date": "2026-12-07", "station_id": STATION}, 503, "live_unavailable"),
        ):
            with self.subTest(code=code):
                response = await self.client.post(path, json=body)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertNotIn("forecasts", response.json())
        self.source.return_value.read.assert_not_called()

    async def test_missing_model_and_missing_replay_are_separate_failures(self):
        app = create_app({})
        async with (app.router.lifespan_context(app),
                    AsyncClient(transport=ASGITransport(app), base_url="http://test") as client):
            self.assertEqual((await client.get("/health")).status_code, 200)
            self.assertEqual((await client.get("/health/ready")).status_code, 503)
            result = await client.post("/forecasts/daily-aqi", json=demo_body())
            self.assertEqual(result.json()["error"]["code"], "model_unavailable")
        self.source.return_value.read.side_effect = ForecastError(404, "replay_not_found", "No archived rows")
        result = await self.client.post(
            "/forecasts/daily-aqi", json={"mode": "historical_replay", "target_date": TARGET_DATE},
        )
        self.assertEqual(result.status_code, 404)
        self.assertEqual(result.json()["error"]["code"], "replay_not_found")


if __name__ == "__main__":
    unittest.main()
