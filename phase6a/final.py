"""Phase 10 serving adapter. Read only projected forecast inputs for a single issue."""
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from phase2.common import ROOT
from phase3a.sources import EXPERIMENTAL, HOUR, checked, read_json
from phase3b.features import integrate, partition
from phase4.design import DAILY, HOURLY, START, END, release
from phase7.data import FORBIDDEN_PREDICTORS, _verify_weather_alignment
from phase9.integrity import verify
from phase10.artifacts import load_release
from .contracts import ForecastError, ForecastResponse, ForecastValue, WarningResult, UNITS, schedule_for

LIMITATIONS = {
    DAILY: "Experimental. Daily warning precision was 41.67% at 3h and 27.27% at 6h in 2025, "
           "below the 50% requirement. Unsuitable for public-health guidance.",
    HOURLY: "Experimental hourly PM2.5 concentration flag. Official AQI categories use different windows.",
}


class FinalReplay:
    def __init__(self, product, delay):
        frozen = verify()
        folder, meta = release(delay)
        self.product = product
        self.delay = delay
        self.path = folder / f"{product}.parquet"
        spec = frozen["products"][product]
        checked(self.path, spec["sources"][str(delay)][f"phase3a_{product}_parquet_sha256"])
        self.features = meta["products"][product]["feature_columns"]
        self.station_ids = []
        if product == HOURLY:
            coverage = meta["products"][product]["coverage_by_station_year"]
            self.station_ids = sorted(key.split("/")[0] for key in coverage if key.endswith("/2025"))
            if not self.station_ids:
                raise ValueError("Missing replay station inventory")
        weather = frozen["holdout_weather"]
        if FORBIDDEN_PREDICTORS.intersection(self.features) or len(set(self.features)) != len(self.features):
            raise ValueError("Invalid archive feature projection")
        self.weather = EXPERIMENTAL / weather["release"]
        checked(self.weather / "manifest.json", weather["sha256"])
        self.weather_meta = read_json(self.weather / "manifest.json")
        grid = ROOT / "reports/meteorology/STATION_GRID_POINTS.json"
        checked(grid, self.weather_meta["validation_inputs"][grid.name])
        self.sites = {s["id"] for s in read_json(grid)["stations"]}

    def read(self, schedule, station):
        product = self.product
        issue = pd.Timestamp(schedule.issue)
        filters = [("issue_time_utc", "=", issue)]
        if product == HOURLY:
            filters.append(("station_id", "=", station))
        columns = ["issue_time_utc", START[product], END[product], "obs_latest_eligible_end_utc",
                   "pm25_latest_end_utc", "pm25_latest_assumed_available_at_utc", *self.features]
        frame = pq.read_table(self.path, filters=filters, columns=columns).to_pandas()
        frame = frame.sort_values(START[product], ignore_index=True)
        if frame.empty:
            raise ForecastError(404, "replay_not_found", "No rows for this issue and station")
        # Parquet may store issue and availability clocks at different resolutions.
        expected = frame.pm25_latest_end_utc + self.delay * HOUR
        reported = frame.pm25_latest_assumed_available_at_utc
        same_time = expected.eq(reported) | (expected.isna() & reported.isna())
        if (list(frame[START[product]]) != list(schedule.starts)
                or list(frame[END[product]]) != list(schedule.ends)
                or not frame.issue_time_utc.eq(issue).all()
                or not frame.obs_latest_eligible_end_utc.eq(issue - self.delay * HOUR).all()
                or reported.gt(issue).any() or not same_time.all()):
            raise ValueError("Invalid issue-time observation snapshot")
        if product == HOURLY and (not frame.station_id.eq(station).all()
                                  or list(frame.lead_hours) != list(range(2, 26))):
            raise ValueError("Wrong station or lead")
        day = issue.date().isoformat()
        folder = self.weather / day
        for name in ("receipt.json", "hourly.parquet"):
            checked(folder / name, self.weather_meta["files"][f"{day}/{name}"])
        receipt = read_json(folder / "receipt.json")
        if receipt["issue_date"] != day or pd.Timestamp(receipt["init_utc"]) != issue.normalize() + 6 * HOUR:
            raise ValueError("Incorrect weather cycle")
        daily, hourly = partition(pd.read_parquet(folder / "hourly.parquet"), issue, self.sites)
        joined = integrate(frame, pd.DataFrame([daily]) if product == DAILY else hourly, product)
        _verify_weather_alignment(joined, product)
        return joined


class FinalModels:
    def __init__(self, directory, checksum, delay):
        if delay not in (3, 6):
            raise ValueError("Select the 3h or 6h scenario")
        self.delay = delay
        self.checksum = checksum
        self.manifest, self.models = load_release(Path(directory), checksum)

    def pair(self, product):
        prefix = "daily" if product == DAILY else "hourly"
        return (self.models[prefix + "_point", self.delay], self.models[prefix + "_warning", self.delay])

    def describe(self, product, replay):
        point, warning = self.pair(product)
        return dict(status="loaded", target_start_inclusive="2025-01-01", target_end_exclusive="2026-01-01",
                    historical_replay_available=replay is not None, default_warning_policy="dedicated_regression",
                    warning_policies={"dedicated_regression": {"comparison": ">", "threshold": warning.spec.threshold}},
                    limitation=LIMITATIONS[product], artifact=dict(
                        version=self.manifest["version"], feature_schema="frozen-weather-v1",
                        family=point.spec.family, station_delay_hours=self.delay,
                        station_ids=replay.station_ids if replay else [], freeze=self.manifest["freeze"],
                        manifest_sha256=self.checksum, warning_family=warning.spec.family,
                        training=self.manifest["models"][f"{point.spec.model_key}_{self.delay}h"]["training"]))

    def forecast(self, product, body, replay):
        if body.mode != "historical_replay":
            raise ForecastError(503, "mode_unavailable", "The final profile requires verified replay inputs")
        if body.warning_policy not in (None, "dedicated_regression"):
            raise ForecastError(422, "policy_unavailable", "Use the dedicated warning regressor")
        if not date(2025, 1, 1) <= body.target_date < date(2026, 1, 1):
            raise ForecastError(422, "outside_replay_period", "Use a 2025 target date")
        if replay is None:
            raise ForecastError(503, "replay_unavailable", "Verified weather and observations are required")
        point, warning = self.pair(product)
        station = getattr(body, "station_id", None)
        if product == HOURLY and station not in replay.station_ids:
            raise ForecastError(404, "station_not_found", "Station outside the 2025 archive")
        schedule = schedule_for(product, body.target_date)
        try:
            frame = replay.read(schedule, station)
        except (OSError, ValueError, KeyError) as exc:
            raise ForecastError(503, "replay_unavailable", "Archive unavailable or failed verification") from exc
        x = frame[list(point.spec.features)]
        # Phase 8 predicted every verified archive row, including sparse station histories
        # and new station IDs. The fitted category mapping treats unseen IDs as missing.
        values = point.predict(x)
        scores = warning.predict(frame[list(warning.spec.features)])
        threshold = warning.spec.threshold
        rows = []
        for i, (start, end) in enumerate(zip(schedule.starts, schedule.ends, strict=True)):
            rows.append(ForecastValue(
                start_ist=start, end_ist=end, lead_hours=18 if product == DAILY else i + 2,
                value=values[i], missing_features=x.columns[x.iloc[i].isna()].tolist(),
                warning=WarningResult(policy="dedicated_regression", threshold=threshold,
                                      comparison=">", score=scores[i], severe=bool(scores[i] > threshold))))
        latest = frame.pm25_latest_end_utc.max()
        return ForecastResponse(product=product, mode=body.mode, input_source="frozen_weather_archive",
                                model_version=self.manifest["version"], model_family=point.spec.family,
                                feature_schema="frozen-weather-v1", target_date=body.target_date,
                                station_id=station, issue_time_utc=schedule.issue,
                                observation_cutoff_utc=schedule.issue - self.delay * HOUR,
                                latest_observation_utc=None if pd.isna(latest) else latest,
                                warning_limitation=LIMITATIONS[product], assumed_station_delay_hours=self.delay,
                                unit=UNITS[product], forecasts=rows)
