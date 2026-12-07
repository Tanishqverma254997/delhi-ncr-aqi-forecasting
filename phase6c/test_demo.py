"""Verify the fresh-clone serving profile with no archived data or fitted artifacts."""

import unittest
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from phase6a.api import create_app


class SyntheticProfileTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.loader = self.enterContext(patch("phase6a.api.load_bundle"))
        self.replay = self.enterContext(patch("phase6a.api.Phase3Replay"))
        app = create_app(profile="synthetic")
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app), base_url="http://test"))

    def tearDown(self):
        self.loader.assert_not_called()
        self.replay.assert_not_called()

    async def test_metadata_marks_unfitted_fixture_and_no_archive(self):
        ready = (await self.client.get("/health/ready")).json()
        self.assertEqual(ready["profile"], "synthetic")
        self.assertFalse(any(ready["historical_replay"].values()))
        models = (await self.client.get("/models")).json()["models"]
        for model in models.values():
            self.assertEqual(model["artifact"]["family"], "synthetic_fixture")
            self.assertNotIn("training", model["artifact"])

    async def test_deterministic_forecast_and_guard_for_both_products(self):
        for name, extra, count in (("daily-aqi", {}, 1), ("hourly-pm25", {"station_id": "site_301"}, 24)):
            path = f"/forecasts/{name}"
            body = {"target_date": "2024-10-15", **extra}
            demo = body | {"mode": "demonstration", "features": {"pm25_at_cutoff": 180}}
            response = await self.client.post(path, json=demo)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["input_source"], "caller_supplied_synthetic")
            self.assertEqual(len(response.json()["forecasts"]), count)
            self.assertEqual(response.json(), (await self.client.post(path, json=demo)).json())
            for mode, target, status in (
                ("historical_replay", "2024-10-15", 503), ("live", "2024-10-15", 503),
                ("historical_replay", "2025-01-01", 422), ("demonstration", "2025-01-01", 422),
            ):
                request_body = (demo if mode == "demonstration" else body) | {"mode": mode, "target_date": target}
                result = await self.client.post(path, json=request_body)
                self.assertEqual(result.status_code, status)
                self.assertNotIn("forecasts", result.json())


if __name__ == "__main__":
    unittest.main()
