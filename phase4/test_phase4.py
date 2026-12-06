import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from phase3a.sources import DAY, HOUR, ZONE
from .baselines import hourly_references, reference_forecasts, replay
from .design import DAILY, HOURLY, TARGET, folds, model_inputs
from .evaluate import metrics, score, severe_episodes


def daily_frame():
    dates = pd.date_range("2023-01-01", "2024-12-31", tz=ZONE)
    return pd.DataFrame(dict(issue_time_utc=(dates-2*HOUR).tz_convert("UTC"),
                             window_start_ist=dates-8*HOUR, window_end_ist=dates+16*HOUR,
                             target_national_aqi=np.arange(len(dates)) % 400))


def synthetic_daily_replay_data():
    frame = daily_frame()
    frame["aqi_lag_2d"] = frame[TARGET[DAILY]].shift(2)
    frame["aqi_lag_7d"] = frame[TARGET[DAILY]].shift(7)
    frame["pm25_at_cutoff"] = 30.0 + np.arange(len(frame)) % 100
    frame["pm25_mean_24h"] = frame.pm25_at_cutoff.rolling(2, min_periods=1).mean()
    frame.loc[frame.index[::5], "pm25_mean_24h"] = np.nan
    winter = frame.window_end_ist.dt.month.isin([12, 1, 2])
    frame["bulletin_season"] = np.where(winter, "winter", "other")
    entry = {
        "feature_columns": ["aqi_lag_2d", "aqi_lag_7d", "pm25_at_cutoff", "pm25_mean_24h", "bulletin_season"],
        "metadata_columns": ["issue_time_utc", "window_start_ist", "window_end_ist"],
        "target_column": TARGET[DAILY],
    }
    return frame, entry


class SplitTests(unittest.TestCase):
    def test_available_labels_and_boundary_purge(self):
        frame = daily_frame()
        used = []
        for train, valid, receipt in folds(frame, DAILY, 3):
            used.extend(valid)
            cut = frame.issue_time_utc.iloc[valid].min()
            ends = frame.window_end_ist.iloc[train]
            self.assertLessEqual((ends+DAY).max(), cut)
            self.assertLessEqual(ends.max(), frame.window_start_ist.iloc[valid].min())
            self.assertEqual(receipt["purged_issues"], 1)
            self.assertLess(frame.issue_time_utc.iloc[train].max(), cut)
        self.assertEqual(used, frame.index[frame.window_end_ist.dt.year.eq(2024)].tolist())

    def test_station_and_lead_groups_survive_shuffle(self):
        dates = pd.DatetimeIndex(["2023-12-29", "2023-12-30", "2023-12-31",
                                  "2024-01-01", "2024-04-01", "2024-07-01", "2024-10-01"], tz=ZONE)
        rows = [(day-2*HOUR, sid, day+i*HOUR, day+(i+1)*HOUR, i)
                for day in dates for sid in ("A", "B") for i in range(24)]
        frame = pd.DataFrame(rows, columns=["issue_time_utc", "station_id", "interval_start_ist",
                                            "interval_end_ist", "target_pm25"]).sample(frac=1, random_state=1)
        for delay in (3, 6):
            for train, valid, receipt in folds(frame, HOURLY, delay):
                self.assertTrue(frame.iloc[train].groupby("issue_time_utc").size().eq(48).all())
                self.assertTrue(frame.iloc[valid].groupby("issue_time_utc").size().eq(48).all())
                self.assertTrue(set(train).isdisjoint(valid))
                self.assertLessEqual(frame.iloc[train].interval_end_ist.max()+delay*HOUR,
                                     frame.iloc[valid].issue_time_utc.min())
                self.assertEqual(receipt["validation_rows"], 48)

    def test_overlap_and_delayed_labels_are_independent_gates(self):
        frame = daily_frame()
        jan = frame.window_end_ist.dt.strftime("%Y-%m-%d").eq("2024-01-01")
        # Artificial longer validation window overlaps an already available training label.
        frame.loc[jan, "window_start_ist"] -= 4*DAY
        train, valid, _ = next(folds(frame, DAILY, 3))
        self.assertEqual(frame.window_end_ist.iloc[train].max(), frame.window_start_ist.iloc[valid].min())

    def test_holdout_rejected_even_if_issue_is_in_december(self):
        frame = daily_frame().tail(1).copy()
        for col in ["issue_time_utc", "window_start_ist", "window_end_ist"]:
            frame[col] += DAY
        self.assertEqual(frame.issue_time_utc.iloc[0].year, 2024)
        with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
            list(folds(frame, DAILY, 3))


class BaselineTests(unittest.TestCase):
    def test_hourly_cutoff_equality_late_evening_and_missing_slots(self):
        issue = pd.Timestamp("2024-06-02 22:00", tz=ZONE)
        times = pd.date_range(issue-60*HOUR, periods=100, freq="h")
        original = pd.Series(np.arange(len(times), dtype=float), index=times)
        starts = pd.date_range(issue+2*HOUR, periods=24, freq="h")
        for delay in (3, 6):
            last = issue-(delay+1)*HOUR
            issues = pd.DatetimeIndex([issue]*24)
            recent, seasonal = hourly_references(original, issues, starts, delay)
            self.assertTrue((recent == original[last]).all())
            for start, value in zip(starts, seasonal):
                candidate = start-DAY
                if candidate+HOUR+delay*HOUR > issue:
                    candidate -= DAY
                self.assertEqual(value, original[candidate])
            altered = original.copy()
            altered.loc[altered.index > last] = 999999
            for expected, actual in zip((recent, seasonal), hourly_references(altered, issues, starts, delay)):
                np.testing.assert_array_equal(expected, actual)
            altered[last] = np.nan
            recent, seasonal = hourly_references(altered, issues, starts, delay)
            self.assertTrue((recent == original[last-HOUR]).all())
            self.assertTrue(np.isnan(seasonal[starts.get_loc(last+DAY)]))
            self.assertTrue(np.isnan(hourly_references(original.iloc[:0], issues, starts, delay)).all())

    def test_only_manifest_inputs_can_enter_pipeline(self):
        entry = dict(feature_columns=["aqi_lag_2d"], target_column=TARGET[DAILY],
                     metadata_columns=["issue_time_utc"])
        f = pd.DataFrame({"aqi_lag_2d":[1], TARGET[DAILY]:[444], "future_weather":[99]})
        self.assertEqual(list(model_inputs(f, entry)), ["aqi_lag_2d"])
        for forbidden in (TARGET[DAILY], "issue_time_utc"):
            with self.assertRaisesRegex(ValueError, "allowlist"):
                model_inputs(f, dict(entry, feature_columns=[forbidden]))

    def test_validation_labels_and_future_preprocessing_cannot_change_first_forecast(self):
        frame, entry = synthetic_daily_replay_data()
        with patch("phase4.baselines.development_data", return_value=(frame, entry)):
            _, original, _ = replay(DAILY, 3)
        self.assertTrue(np.isfinite(original.iloc[0]).all())
        first_issue = frame.window_end_ist.dt.date.astype(str).eq("2024-01-01")
        subsequent = frame.issue_time_utc > frame.loc[first_issue, "issue_time_utc"].iloc[0]
        frame.loc[first_issue | subsequent, TARGET[DAILY]] = 499
        for col in ("pm25_mean_24h", "pm25_at_cutoff"):
            frame.loc[subsequent, col] = 1e6
        frame.loc[subsequent, "bulletin_season"] = "unseen"
        with patch("phase4.baselines.development_data", return_value=(frame, entry)):
            _, changed, _ = replay(DAILY, 3)
        pd.testing.assert_series_equal(original.iloc[0], changed.iloc[0])

    def test_daily_historical_mean_does_not_use_future_bulletins(self):
        f = daily_frame().head(8)
        features = pd.DataFrame(dict(aqi_lag_2d=[1, 2, 3, np.nan, 5, 6, 7, 1000], aqi_lag_7d=2))
        out = reference_forecasts(f[["issue_time_utc"]], features, DAILY, 3)
        self.assertEqual(out.latest.iloc[3], 3)
        self.assertTrue(np.isnan(out["rolling"].iloc[4]))
        self.assertEqual(out["rolling"].iloc[6], 4)


class ScoringTests(unittest.TestCase):
    def test_metrics_bias_and_undefined_r2(self):
        values = metrics(np.array([1, 3]), np.array([3, 3]))
        self.assertEqual(values["mae"], 1)
        self.assertAlmostEqual(values["rmse"], np.sqrt(2))
        self.assertEqual(values["r2"], -1)
        self.assertEqual(values["bias"], 1)
        self.assertTrue(np.isnan(metrics(np.array([1]), np.array([2]))["r2"]))

    def test_common_targets_and_independent_coverage(self):
        times = pd.date_range("2024-01-01", periods=5, tz=ZONE)
        rows = pd.DataFrame(dict(issue=times-2*HOUR, start=times-8*HOUR, station="Delhi",
                                 actual=[410, 420, np.nan, 450, 400], horizon=18, season="winter"))
        three = pd.DataFrame(dict(a=[410, 420, 400, 450, 400], b=[410, np.nan, 400, 450, 400]))
        six = three.assign(a=[420, 420, 400, np.nan, 400])
        result = pd.DataFrame(score(DAILY, rows, {3:three, 6:six}))
        overall = result[result.breakdown.eq("overall")]
        self.assertEqual(overall.common_scored.tolist(), [2]*4)
        self.assertEqual(overall.missing_on_labeled.tolist(), [0, 1, 1, 1])
        self.assertEqual(overall.mae.tolist(), [0, 0, 5, 0])
        severe, episodes = severe_episodes(rows, DAILY)
        self.assertEqual(episodes[severe].tolist(), [1, 1, 2])


if __name__ == "__main__":
    unittest.main()
