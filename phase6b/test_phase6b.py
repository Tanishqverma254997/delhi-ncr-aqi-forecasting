"""Dashboard contracts, published-metric selection and Streamlit interaction tests."""

from datetime import date, datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from .charts import aqi_category, hourly_chart
from .client import (
    DAILY, HOURLY, IST, ApiClient, ApiError, Forecast, ForecastRow, replay_window, synthetic_features,
)
from .evaluation import comparison

HERE = Path(__file__).resolve().parent
DAY = date(2024, 10, 15)
MODELS = {
    product: {
        "status": "loaded", "historical_replay_available": True,
        "target_start_inclusive": "2024-10-01", "target_end_exclusive": "2025-01-01",
        "artifact": {
            "version": f"{product}-test", "feature_schema": "phase3a-v1", "station_delay_hours": 3,
            "features": [{"name": "pm25_mean_24h"}], "station_ids": ["site_301", "site_1420"],
        },
        "warning_policies": {"point_threshold": {}, "classifier_threshold": {}},
    }
    for product in (DAILY, HOURLY)
}


def fixture_forecast(product, mode, day, policy, _station, _features):
    midnight = datetime.combine(day, datetime.min.time(), IST)
    daily = product == DAILY
    rows = tuple(
        ForecastRow(
            midnight + timedelta(hours=hour), midnight + timedelta(hours=hour + 1),
            18 if daily else hour + 2, 420.0 if daily else 230.0 + hour * 2,
            daily or hour > 10, 400.0 if daily else 250.0, 0.56, ("pm25_lag_168h",),
        )
        for hour in range(1 if daily else 24)
    )
    source = "phase3a_archive" if mode == "historical_replay" else "caller_supplied_synthetic"
    return Forecast(rows, midnight - timedelta(hours=2), f"{product}-test", "ridge", "phase3a-v1",
                    policy, 3, "AQI points" if daily else "µg/m³", source)


class DashboardLogicTests(unittest.TestCase):
    def test_aqi_category_boundaries(self):
        for value, label in [
            (0, "Good"), (50, "Good"), (50.1, "Satisfactory"), (100, "Satisfactory"),
            (101, "Moderate"), (201, "Poor"), (301, "Very poor"), (400, "Very poor"),
            (400.01, "Severe"), (500, "Severe"),
        ]:
            with self.subTest(value=value):
                self.assertEqual(aqi_category(value)[1], label)

    def test_date_window_and_client_block_2025(self):
        self.assertEqual(replay_window(MODELS[DAILY]), (date(2024, 10, 1), date(2024, 12, 31)))
        claimed = MODELS[DAILY] | {"target_end_exclusive": "2026-01-01"}
        self.assertEqual(replay_window(claimed)[1], date(2024, 12, 31))
        with patch.object(ApiClient, "fetch") as request:
            for mode in ("historical_replay", "demonstration"):
                with self.assertRaises(ApiError):
                    ApiClient("http://localhost").forecast(DAILY, mode, date(2025, 1, 1), "point_threshold")
            request.assert_not_called()

    def test_error_explains_missing_replay_and_preserves_request_id(self):
        body = {"error": {"code": "replay_not_found"}, "request_id": "req-example"}
        error = HTTPError("http://localhost", 404, "Not Found", {}, BytesIO(json.dumps(body).encode()))
        with patch("phase6b.client.urlopen", side_effect=error):
            with self.assertRaisesRegex(ApiError, "Choose another station or date") as captured:
                ApiClient("http://localhost").fetch("/forecasts/daily-aqi")
        self.assertEqual(captured.exception.request_id, "req-example")

    def test_synthetic_payload_respects_new_artifact_schema(self):
        artifact = {"features": [{"name": "pm25_at_cutoff"}, {"name": "wind_speed"}]}
        self.assertEqual(synthetic_features(artifact, 160), {"pm25_at_cutoff": 160})
        with patch.object(ApiClient, "fetch", return_value={
            "mode": "live", "target_date": DAY.isoformat(), "product": DAILY, "station_id": None,
            "input_source": "caller_supplied_synthetic",
        }):
            with self.assertRaisesRegex(ApiError, "mismatched forecast"):
                ApiClient("http://localhost").forecast(DAILY, "live", DAY, "point_threshold")

    def test_chart_marks_backend_warnings_and_preserves_lead_order(self):
        result = fixture_forecast(HOURLY, "historical_replay", DAY, "point_threshold", "site_301", None)
        figure = hourly_chart(result)
        self.assertEqual(len(figure.data[0].x), 24)
        self.assertEqual(figure.data[0].x[-1], "23:00")
        self.assertEqual(figure.data[1].x[0], "11:00")
        self.assertEqual(figure.layout.shapes[0].y0, 250)

    def test_comparison_uses_published_paired_populations(self):
        point, warning, common, severe = comparison(DAILY, 3)
        self.assertEqual((common, severe), (366, 17))
        self.assertEqual({row["Phase"] for row in point}, {"Phase 4", "Phase 5", "Phase 5B"})
        xgboost = next(row for row in point if row["Candidate"] == "XGBoost")
        self.assertAlmostEqual(xgboost["MAE"], 29.13526673)
        self.assertEqual(sum(row["Candidate"].startswith("Classifier") for row in warning), 1)
        _, warning, common, severe = comparison(HOURLY, 6)
        self.assertEqual((common, severe), (265994, 23628))
        earlier = next(row for row in warning if row["Candidate"] == "Classifier · earlier F1 (0.05)")
        self.assertGreater(earlier["False alarm rate"], 0.20)


class StreamlitTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"PHASE6B_API_URL": f"http://localhost/{self._testMethodName}"}))
        self.inventory = self.enterContext(patch.object(ApiClient, "models", return_value={
            "live_available": False, "models": MODELS,
        }))
        self.predictions = self.enterContext(patch.object(ApiClient, "forecast", side_effect=fixture_forecast))

    def app(self):
        return AppTest.from_file(str(HERE / "app.py"), default_timeout=10).run()

    def test_historical_replay_and_station_change(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual(app.date_input[0].value, DAY)
        self.assertEqual(app.selectbox(key="monitoring-station").value, "site_301")
        self.assertEqual(len(app.get("plotly_chart")), 2)
        app.selectbox(key="monitoring-station").set_value("site_1420").run()
        self.assertFalse(app.exception)
        self.assertEqual(self.predictions.call_args.args[4], "site_1420")

    def test_synthetic_then_live_clears_all_forecasts(self):
        app = self.app()
        app.radio(key="forecast-mode").set_value("demonstration").run()
        self.assertFalse(app.exception)
        self.assertEqual(self.predictions.call_args.args[1], "demonstration")
        self.assertEqual(self.predictions.call_args.args[5], {"pm25_mean_24h": 140.8})
        count = self.predictions.call_count
        app.radio(key="forecast-mode").set_value("live").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("plotly_chart"))
        self.assertIn("no verified live feature feed", app.warning[0].value)
        self.assertEqual(self.predictions.call_count, count)

    def test_backend_unavailable_keeps_comparison_accessible(self):
        self.inventory.side_effect = ApiError("The forecast API could not be reached.")
        app = self.app()
        self.assertFalse(app.exception)
        self.assertIn("could not be reached", app.error[0].value)
        app.get("button_group")[0].set_value("Model comparison").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("plotly_chart")), 1)
        self.predictions.assert_not_called()



class FrozenEvidenceTests(unittest.TestCase):
    def test_verified_figure_selection_and_corruption(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from phase9.integrity import FREEZE
        from .evidence import importance_png

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "figures").mkdir()
            files = {}
            names = {"importance_bar": "importance_bar_daily_point", "beeswarm": "beeswarm_daily_point",
                     "waterfall": "waterfall_daily_point_severe"}
            for name in names.values():
                path = f"figures/{name}.png"
                data = b"\x89PNG\r\n\x1a\n" + name.encode()
                (root / path).write_bytes(data)
                files[path] = hashlib.sha256(data).hexdigest()
            manifest = dict(kind="full", complete=True, freeze=FREEZE, models=["daily_point"],
                            delay_sensitivity=True, boundary_check=True, files=files)
            payload = json.dumps(manifest).encode()
            (root / "manifest.json").write_bytes(payload)
            pin = hashlib.sha256(payload).hexdigest()
            for kind, name in names.items():
                self.assertTrue(importance_png(tmp, pin, "daily_point", kind).endswith(name.encode()))
            (root / "figures/beeswarm_daily_point.png").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "graphic"):
                importance_png(tmp, pin, "daily_point", "beeswarm")
            with self.assertRaisesRegex(ValueError, "Untrusted"):
                importance_png(tmp, "0"*64, "daily_point")

    def test_real_aggregates(self):
        from .evidence import historical
        point, warning = historical(DAILY, 3)
        self.assertEqual(int(point["labeled"]), 364)
        self.assertLess(float(warning["precision"]), 0.5)
        self.assertEqual(int(historical(HOURLY, 6)[0]["labeled"]), 302864)

    def test_separate_replay_clock(self):
        model = dict(status="loaded", artifact={"feature_schema": "frozen-weather-v1"},
                     target_start_inclusive="2025-01-01", target_end_exclusive="2026-01-01")
        self.assertEqual(replay_window(model), (date(2025, 1, 1), date(2025, 12, 31)))
        with self.assertRaises(ApiError):
            ApiClient("http://localhost").forecast(DAILY, "historical_replay", DAY, "dedicated_regression")

    def test_smoke_explanation_hidden(self):
        import hashlib
        from tempfile import TemporaryDirectory
        from .evidence import importance_png
        with TemporaryDirectory() as tmp:
            payload = b'{"kind":"smoke"}'
            (Path(tmp) / "manifest.json").write_bytes(payload)
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                importance_png(tmp, hashlib.sha256(payload).hexdigest(), "daily_point")

    def test_final_response_checks_issue_cutoff_window_and_policy(self):
        client = ApiClient("http://localhost")
        policy = "dedicated_regression"
        day = date(2025, 1, 1)
        row = dict(start_ist="2024-12-31T16:00:00+05:30", end_ist="2025-01-01T16:00:00+05:30",
                   lead_hours=18, value=380, missing_features=[],
                   warning=dict(policy=policy, severe=False, score=400, comparison=">", threshold=400))
        data = dict(mode="historical_replay", input_source="frozen_weather_archive", product=DAILY,
                    target_date=day.isoformat(), station_id=None, issue_time_utc="2024-12-31T16:30:00Z",
                    assumed_station_delay_hours=3, observation_cutoff_utc="2024-12-31T13:30:00Z",
                    feature_schema="frozen-weather-v1", model_version="test", model_family="xgboost",
                    unit="AQI points", forecasts=[row])
        with patch.object(client, "fetch", return_value=data) as fetch:
            self.assertEqual(client.forecast(DAILY, "historical_replay", day, policy).issue.hour, 22)
            for change in [dict(assumed_station_delay_hours=6), dict(latest_observation_utc="2024-12-31T13:31:00Z"),
                           dict(forecasts=[row | {"start_ist": row["end_ist"]}]),
                           dict(forecasts=[row | {"warning": row["warning"] | {"severe": True}}])]:
                fetch.return_value = data | change
                with self.assertRaises(ApiError):
                    client.forecast(DAILY, "historical_replay", day, policy)


if __name__ == "__main__":
    unittest.main()
