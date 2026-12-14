"""Smoke-test the synthetic stack or a locally mounted Phase 10A release."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DAY = "2024-10-15"
PRODUCTS = (
    ("daily-aqi", {}, [18]),
    ("hourly-pm25", {"station_id": "site_301"}, list(range(2, 26))),
)


def request(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=10) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def expect_json(base, path, status, body=None):
    actual, payload = request(base, path, body)
    if actual != status:
        raise RuntimeError(f"{path} returned HTTP {actual}, expected {status}: {payload[:500]!r}")
    return json.loads(payload)


def check_replay(api, delay):
    pin = Path(__file__).resolve().parents[1] / "phase10/releases/phase10a-v1.sha256"
    ready = expect_json(api, "/health/ready", 200)
    assert ready["profile"] == "final" and not ready["live_available"]
    assert all(ready["historical_replay"].values())
    release = expect_json(api, "/models/provenance", 200)
    assert release["sha256"] == pin.read_text().strip() and len(release["manifest"]["models"]) == 8
    # 1 January 2025, Anand Vihar. Check both regressors separately at each delay.
    expected = {
        3: [(328.887512, 306.029581, 0), (205.856079, 245.302994, 4)],
        6: [(325.486328, 299.356453, 0), (205.018463, 228.150452, 2)],
    }
    for (route, extra, leads), (point, score, flags) in zip(PRODUCTS, expected[delay], strict=True):
        path = f"/forecasts/{route}"
        body = {"target_date": "2025-01-01", "mode": "historical_replay", **extra}
        result = expect_json(api, path, 200, body)
        assert result["input_source"] == "frozen_weather_archive" and result["assumed_station_delay_hours"] == delay
        rows = result["forecasts"]
        assert [row["lead_hours"] for row in rows] == leads
        assert abs(rows[0]["value"] - point) < 1e-5
        assert abs(rows[0]["warning"]["score"] - score) < 1e-5
        assert sum(row["warning"]["severe"] for row in rows) == flags
        assert all(row["warning"]["policy"] == "dedicated_regression" for row in rows)
        for change in ({"mode": "live"}, {"mode": "demonstration", "features": {}}):
            assert "forecasts" not in expect_json(api, path, 503, body | change)
        print(f"{route} verified at {delay} h, {len(rows)} predictions, {flags} warnings")


def check_http(api, dashboard, delay=None):
    assert expect_json(api, "/health", 200)["status"] == "ok"
    if delay:
        check_replay(api, delay)
    else:
        check_synthetic(api)
    status, health = request(dashboard, "/_stcore/health")
    assert status == 200 and health.strip() == b"ok"
    status, root = request(dashboard, "/")
    assert status == 200 and b"<html" in root.lower()
    print("Dashboard HTTP readiness and landing page passed")


def check_synthetic(api):
    ready = expect_json(api, "/health/ready", 200)
    assert ready["profile"] == "synthetic" and all(ready["artifacts_loaded"].values())
    assert not any(ready["historical_replay"].values()) and not ready["live_available"]
    metadata = expect_json(api, "/models", 200)
    assert metadata["profile"] == "synthetic"
    assert all(model["artifact"]["source"] == "handwritten_synthetic_fixture"
               for model in metadata["models"].values())
    for route, extra, leads in PRODUCTS:
        path = f"/forecasts/{route}"
        base = {"target_date": DAY, **extra}
        result = expect_json(
            api, path, 200, base | {"mode": "demonstration", "features": {"pm25_mean_24h": 180}},
        )
        assert result["mode"] == "demonstration" and result["model_family"] == "synthetic_fixture"
        assert result["input_source"] == "caller_supplied_synthetic"
        assert [row["lead_hours"] for row in result["forecasts"]] == leads
        if route == "hourly-pm25":
            assert any(row["warning"]["severe"] for row in result["forecasts"])
        for mode, day, status, code in (
            ("live", DAY, 503, "live_unavailable"),
            ("historical_replay", DAY, 503, "replay_unavailable"),
            ("historical_replay", "2025-01-01", 422, "outside_replay_period"),
        ):
            response = expect_json(api, path, status, base | {"mode": mode, "target_date": day})
            assert response["error"]["code"] == code and "forecasts" not in response
        print(f"{route}: synthetic forecast and all availability guards passed")


def check_ui(app_path, delay=None):
    # This optional check runs inside the dashboard image and uses its actual API URL.
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(app_path.resolve()), default_timeout=20).run()
    assert not app.exception, app.exception
    assert len(app.get("plotly_chart")) == 2
    if delay:
        assert app.radio(key="forecast-mode").value == "historical_replay"
        assert any(f"Assumed station delay {delay} h" in item.value for item in app.caption)
        assert any("41.67%" in item.value for item in app.warning)
        app.radio(key="forecast-mode").set_value("demonstration").run()
        assert any("synthetic profile" in item.value for item in app.info)
    else:
        assert app.radio(key="forecast-mode").value == "demonstration" and not app.warning
        assert any("Handwritten fixture outputs" in item.proto.body for item in app.get("html"))
        app.radio(key="forecast-mode").set_value("historical_replay").run()
        assert any("Historical replay requires" in item.value for item in app.info)
    assert not app.exception and not app.get("plotly_chart")
    app.radio(key="forecast-mode").set_value("live").run()
    assert not app.exception and not app.get("plotly_chart")
    assert any("no verified live feature feed" in item.value for item in app.warning)
    app.get("button_group")[0].set_value("Model comparison").run()
    assert not app.exception and len(app.get("plotly_chart")) == 1
    assert any("366 paired validation targets" in item.value for item in app.caption)
    if delay:
        import os
        if os.environ.get("AQI_EXPLANATIONS"):
            assert len(app.get("image")) == 1
    print("Streamlit rendered forecasts from FastAPI, guarded forecast modes and published metrics")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--dashboard", default="http://127.0.0.1:8501")
    parser.add_argument("--final-delay", type=int, choices=(3, 6), help="Verify real replay instead of demo")
    parser.add_argument("--dashboard-app", type=Path, help="Run the UI check only, using PHASE6B_API_URL.")
    args = parser.parse_args()
    if args.dashboard_app:
        check_ui(args.dashboard_app, args.final_delay)
    else:
        check_http(args.api, args.dashboard, args.final_delay)


if __name__ == "__main__":
    main()
