"""Exercise the frozen evaluator without opening historical holdout labels."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from phase3a.sources import HOUR, checked, read_json
from phase2.common import digest
from phase3b.features import columns
from phase4.design import DAILY, END, HOURLY, TARGET
from phase7.test_phase7 import _synthetic_daily_weather_frame, _synthetic_hourly_weather_frame
from . import evaluate as ev


class FreezeTests(unittest.TestCase):
    def test_guard_before_io(self):
        with patch.object(ev, "read_json") as read, patch.object(ev, "release") as release:
            for permission in (False, None, 1, "true"):
                with self.assertRaises(PermissionError):
                    ev.run(permission)
                with self.assertRaises(PermissionError):
                    ev.holdout_table(DAILY, 3, None, {}, permission)
            read.assert_not_called()
            release.assert_not_called()

    def test_group_availability_includes_equality(self):
        frame, _ = _synthetic_hourly_weather_frame()
        frame = frame.iloc[:8].copy()
        first_end = frame.groupby("issue_time_utc")[END[HOURLY]].max().min()
        boundary = first_end + 3 * HOUR
        trained = ev.training_rows(frame, HOURLY, 3, boundary)
        self.assertTrue(trained.issue_time_utc.eq(frame.issue_time_utc.min()).all())
        self.assertEqual(len(trained), 4)
        with self.assertRaisesRegex(ValueError, "training labels"):
            ev.training_rows(frame, HOURLY, 6, boundary)

    def test_daily_reporting_delay(self):
        frame, _ = _synthetic_daily_weather_frame()
        train = ev.training_rows(frame, DAILY, 6)
        self.assertTrue((train[END[DAILY]] + 24 * HOUR <= ev.BOUNDARY).all())
        self.assertTrue((train[END[DAILY]] <= ev.BOUNDARY - 6 * HOUR).all())

    def test_authorized_reader_on_synthetic_calendar_only(self):
        issue = pd.date_range(ev.BOUNDARY - 24 * HOUR, periods=367, freq="D").tz_convert("UTC")
        local = issue.tz_convert(ev.ZONE)
        frame = pd.DataFrame({"issue_time_utc": issue, ev.START[DAILY]: local - 6 * HOUR,
                              END[DAILY]: local + 18 * HOUR, TARGET[DAILY]: 10.0,
                              "obs_latest_eligible_end_utc": issue - 3 * HOUR,
                              "pm25_latest_assumed_available_at_utc": issue})
        weather = pd.DataFrame({"issue_time_utc": issue, **{c: 1.0 for c in columns(DAILY)}})
        metadata = {"products": {DAILY: {"coverage_by_target_year": {"2025": {"rows": 365, "targets": 365}}}}}
        with TemporaryDirectory() as tmp, patch.object(ev, "release", return_value=(Path(tmp), metadata)):
            path = Path(tmp) / f"{DAILY}.parquet"
            frame.to_parquet(path, index=False)
            key = f"phase3a_{DAILY}_parquet_sha256"
            rows = ev.holdout_table(DAILY, 3, weather, {key: digest(path)}, True)
            self.assertEqual(len(rows), 365)
            frame.loc[1, "pm25_latest_assumed_available_at_utc"] += HOUR
            frame.to_parquet(path, index=False)
            with self.assertRaisesRegex(ValueError, "unavailable at issue"):
                ev.holdout_table(DAILY, 3, weather, {key: digest(path)}, True)

    def test_frozen_fits_and_scoring_on_synthetic_inputs(self):
        checked(ev.MANIFEST, (ev.HERE / "freeze.sha256").read_text().strip())
        frozen = read_json(ev.MANIFEST)
        for product, builder in ((DAILY, _synthetic_daily_weather_frame), (HOURLY, _synthetic_hourly_weather_frame)):
            frame, _ = builder()
            config = frozen["products"][product]
            for model in config["models"].values():
                for col in model["features"]:
                    if col not in frame:
                        frame[col] = 1.
            train, test = frame.iloc[:64], frame.iloc[64:80].copy()
            test.loc[test.index[0], TARGET[product]] = np.nan
            test[TARGET[product]] = test[TARGET[product]].astype(float)
            values = {name: ev.predict(spec, train, test.drop(columns=TARGET[product]), product, config["threshold"])
                      for name, spec in config["models"].items()}
            rows = ev.score(test, values, product, config["threshold"])
            for row in rows:
                if row["breakdown"] == "overall":
                    self.assertEqual((row["scheduled"], row["labeled"], row["missing_labels"]), (16, 15, 1))
                    self.assertEqual(sum(row[k] for k in ("tp","fp","fn","tn")), 15)

    def test_physical_threshold_and_episode_onset(self):
        frame, _ = _synthetic_daily_weather_frame()
        frame = frame.iloc[:4].copy()
        frame[TARGET[DAILY]] = [410, 420, np.nan, 400]
        overall = ev.score(frame, {"warning": [400, 401, 500, 400]}, DAILY, 400)[0]
        self.assertEqual((overall["tp"], overall["fp"], overall["episodes_detected"]), (1, 0, 1))
        self.assertEqual(overall["onset_recall"], 0.0)


if __name__ == "__main__":
    unittest.main()
