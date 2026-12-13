"""Read-only Phase 8 parity audit and real FastAPI checks for the Phase 10A release."""
import argparse
import os
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd

from phase3a.access import add_holdout_access_flag, require_full_release_access
from phase4.design import DAILY, HOURLY, START
from phase6a.api import create_app
from phase6a.contracts import ForecastResponse
from phase7.data import target_date_key
from phase8.evaluate import holdout_table, score, weather_tables
from phase9.integrity import ROOT, verify


def request(client, method, path, status=200, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code != status or not response.headers.get("X-Request-ID"):
        raise AssertionError((path, response.status_code, response.text[:300]))
    body = response.json()
    if status != 200 and ("forecasts" in body or body["request_id"] != response.headers["X-Request-ID"]):
        raise AssertionError("Unexpected error response")
    return body


def check_api(client, product, frame, predictions, delay, inventory):
    path = "/forecasts/" + product.replace("_", "-")
    dates = frame[target_date_key(product)].dt.strftime("%Y-%m-%d")
    body = dict(mode="historical_replay", target_date="2025-01-01")
    if product == HOURLY:
        body["station_id"] = "site_301"
        if sorted(frame.station_id.unique()) != inventory:
            raise AssertionError("Incorrect station inventory")
        request(client, "POST", path, 404, json=body | {"station_id": "site_999999"})
        request(client, "POST", path, 422, json=body | {"station_id": "bad"})
    for update, status in [({"mode": "live"}, 503), ({"mode": "demonstration", "features": {}}, 503),
                           ({"target_date": "2026-01-01"}, 422), ({"features": {}}, 422),
                           ({"target_date": "2025-02-29"}, 422), ({"unexpected": 1}, 422),
                           ({"warning_policy": "point_threshold"}, 422)]:
        request(client, "POST", path, status, json=body | update)
    cases = [body | {"target_date": day} for day in ("2025-01-01", "2025-07-01", "2025-12-31")]
    if product == HOURLY:
        cases.extend(body | {"station_id": site} for site in inventory if site != body["station_id"])
    else:
        severe = dates[predictions["warning"] > 400].iloc[0]
        cases.append(body | {"target_date": severe})
    for case in cases:
        result = ForecastResponse.model_validate(request(client, "POST", path, json=case))
        mask = dates.eq(case["target_date"])
        if product == HOURLY:
            mask &= frame.station_id.eq(case["station_id"])
        subset = frame.loc[mask].sort_values(START[product])
        if (result.assumed_station_delay_hours != delay or result.input_source != "frozen_weather_archive"
                or result.station_id != case.get("station_id") or not result.warning_limitation
                or [r.start_ist for r in result.forecasts] != list(subset[START[product]])):
            raise AssertionError("Replay response identity mismatch")
        idx = subset.index
        np.testing.assert_allclose([r.value for r in result.forecasts], predictions["point"][idx], rtol=0, atol=1e-8)
        warnings = [r.warning for r in result.forecasts]
        np.testing.assert_allclose([w.score for w in warnings], predictions["warning"][idx], rtol=0, atol=1e-8)
        np.testing.assert_array_equal([w.severe for w in warnings],
                                      predictions["warning"][idx] > (400 if product == DAILY else 250))
    print(product, delay, "verified API batches", len(cases), "scheduled rows", len(frame))


def run(authorized=False):
    require_full_release_access(authorized)
    frozen = verify()
    pin = (ROOT / "phase10/releases/phase10a-v1.sha256").read_text().strip()
    weather = weather_tables(frozen)
    records = []
    for delay in (3, 6):
        env = dict(AQI_RELEASE=str(ROOT / "data/serving/phase10/phase10a-v1"),
                   AQI_RELEASE_SHA256=pin, AQI_DELAY_HOURS=str(delay))
        app = create_app(profile="final")
        with patch.dict(os.environ, env), TestClient(app) as client:
            request(client, "GET", "/health")
            ready = request(client, "GET", "/health/ready")
            inventory = request(client, "GET", "/models")["models"]
            provenance = request(client, "GET", "/models/provenance")
            if (ready["live_available"] or ready["status"] != "ready" or provenance["sha256"] != pin
                    or len(provenance["manifest"]["models"]) != 8):
                raise AssertionError("Wrong release or readiness")
            for product in (DAILY, HOURLY):
                config = frozen["products"][product]
                frame = holdout_table(product, delay, weather[product], config["sources"][str(delay)], authorized)
                # Only the frozen feature lists reach inference. Outcomes are for score() alone.
                predictions = {model.spec.slot: model.predict(frame[list(model.spec.features)])
                               for model in app.state.final.pair(product)}
                check_api(client, product, frame, predictions, delay, inventory[product]["artifact"]["station_ids"])
                records.extend(dict(product=product, delay_hours=delay, **row)
                               for row in score(frame, predictions, product, config["threshold"]))
    verify()
    reference = pd.read_csv(ROOT / "phase8/historical_results/metrics.csv")
    keys = ["product", "delay_hours", "model", "breakdown", "group"]
    expected = reference[reference.model.isin(["point", "warning"])].set_index(keys).sort_index()
    observed = pd.DataFrame(records).set_index(keys).sort_index()
    pd.testing.assert_frame_equal(observed, expected, rtol=0, atol=1e-8)
    print("Matched", len(expected), "historical groups. Maximum absolute difference:",
          (observed - expected).abs().max().max())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_holdout_access_flag(parser)
    run(parser.parse_args().allow_holdout_labels)
