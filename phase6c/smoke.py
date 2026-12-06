"""Smoke-test the dataset-free stack. HTTP checks require only the standard library."""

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


def check_http(api, dashboard):
    assert expect_json(api, "/health", 200)["status"] == "ok"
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
    status, health = request(dashboard, "/_stcore/health")
    assert status == 200 and health.strip() == b"ok"
    status, root = request(dashboard, "/")
    assert status == 200 and b"<html" in root.lower()
    print("Dashboard HTTP readiness and landing page passed")


def check_ui(app_path):
    # This optional check runs inside the dashboard image and uses its actual API URL.
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(app_path.resolve()), default_timeout=20).run()
    assert not app.exception, app.exception
    assert app.radio(key="forecast-mode").value == "demonstration"
    assert len(app.get("plotly_chart")) == 2 and not app.warning
    assert any("Handwritten fixture outputs" in item.proto.body for item in app.get("html"))
    app.radio(key="forecast-mode").set_value("historical_replay").run()
    assert not app.exception and not app.get("plotly_chart")
    assert any("Historical replay requires" in item.value for item in app.info)
    app.radio(key="forecast-mode").set_value("live").run()
    assert not app.exception and not app.get("plotly_chart")
    assert any("no verified live feature feed" in item.value for item in app.warning)
    app.get("button_group")[0].set_value("Model comparison").run()
    assert not app.exception and len(app.get("plotly_chart")) == 1
    assert any("366 paired validation targets" in item.value for item in app.caption)
    print("Streamlit rendered forecasts from FastAPI, guarded forecast modes and published metrics")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--dashboard", default="http://127.0.0.1:8501")
    parser.add_argument("--dashboard-app", type=Path, help="Run the UI check only, using PHASE6B_API_URL.")
    args = parser.parse_args()
    if args.dashboard_app:
        check_ui(args.dashboard_app)
    else:
        check_http(args.api, args.dashboard)


if __name__ == "__main__":
    main()
