import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from phase3a.sources import HOUR, ZONE
from phase4.design import DAILY, HOURLY, TARGET
from phase4.test_phase4 import synthetic_daily_replay_data
from .evaluate import BASELINES, alert_metrics, compare, replay
from .models import constrain, encode_categories, xgboost_predictions


class ModelTests(unittest.TestCase):
    def test_unseen_categories_and_numeric_nulls_remain_missing(self):
        training = pd.DataFrame({
            "station_id": pd.Categorical(["A", "B"] * 12, categories=["A", "B", "C"]),
            "lead_hours": [2, 3, 4] * 8, "pm25_at_cutoff": [110., np.nan, 130.] * 8,
        })
        validation = pd.DataFrame({"station_id": ["C", "B", None], "lead_hours": [4, 2, 3],
                                   "pm25_at_cutoff": [120., np.nan, np.nan]})
        train, valid = encode_categories(training, validation)
        self.assertEqual(list(train.station_id.cat.categories), ["A", "B"])
        self.assertEqual(valid.station_id.dtype, train.station_id.dtype)
        self.assertEqual(valid.station_id.isna().tolist(), [True, False, True])
        self.assertTrue(valid.pm25_at_cutoff.isna().iloc[1])
        self.assertEqual(valid.lead_hours.dtype, validation.lead_hours.dtype)
        self.assertEqual(validation.station_id.tolist(), ["C", "B", None])
        self.assertIn("C", training.station_id.cat.categories)
        fitted, predicted = xgboost_predictions(HOURLY, training, np.arange(24), validation)
        for values, count in ((fitted, 24), (predicted, 3)):
            self.assertEqual(len(values), count)
            self.assertTrue(np.isfinite(values).all())

    def test_physical_bounds_keep_nulls_and_hourly_upper_tail(self):
        raw = np.array([-2., 0., 399., 500., 900., np.nan])
        np.testing.assert_array_equal(constrain(DAILY, raw), [0., 0., 399., 500., 500., np.nan])
        np.testing.assert_array_equal(constrain(HOURLY, raw), [0., 0., 399., 500., 900., np.nan])
        self.assertEqual(raw[0], -2)


class ComparisonTests(unittest.TestCase):
    def test_alert_denominators_and_strict_threshold(self):
        actual = np.array([251., 270., 250., 200., 199.])
        predicted = np.array([252., 250., 300., 250., 170.])
        result = alert_metrics(actual, predicted, 250)
        for field, expected in (
            ("true_positives", 1), ("false_negatives", 1), ("false_positives", 1),
            ("true_negatives", 2), ("recall", 0.5), ("precision", 0.5),
            ("false_positive_rate", 1 / 3), ("severe_underpredictions", 1),
        ):
            self.assertEqual(result[field], expected)
        no_severe = alert_metrics(np.array([250.]), np.array([250.]), 250)
        self.assertTrue(np.isnan(no_severe["recall"]))
        self.assertTrue(np.isnan(no_severe["precision"]))
        self.assertEqual(no_severe["false_positive_rate"], 0)

    def test_candidates_cannot_change_the_cross_delay_population(self):
        dates = pd.date_range("2024-01-01", periods=4, tz=ZONE)
        rows = pd.DataFrame(dict(issue=dates - 2 * HOUR, start=dates - 8 * HOUR,
                                 actual=[450., 300., 420., np.nan], station="Delhi",
                                 horizon=18, season="winter"))
        three = pd.DataFrame({name: [430., 420., 425., np.nan] for name in BASELINES})
        six = three.copy()
        six.loc[2, "seasonal"] = np.nan
        three["xgboost_raw"] = [445., 410., np.nan, 480.]
        six["xgboost_raw"] = [445., 410., 420., np.nan]
        metrics, alerts = compare(DAILY, rows, {3: three, 6: six})
        xgb = next(row for row in metrics if row["breakdown"] == "overall"
                   and row["model"] == "xgboost_raw" and row["delay_hours"] == 3)
        self.assertEqual(xgb["common_scored"], 2)
        self.assertEqual(xgb["missing_on_labeled"], 1)
        self.assertEqual(xgb["predictions"], 3)
        alert = next(row for row in alerts if row["model"] == "xgboost_raw")
        self.assertEqual(alert["scored_severe"], 1)
        self.assertEqual(alert["false_positives"], 1)
        three.loc[0, "xgboost_raw"] = np.nan
        with self.assertRaisesRegex(ValueError, "fixed Phase 4 scoring population"):
            compare(DAILY, rows, {3: three, 6: six})


class ReplayTests(unittest.TestCase):
    def test_holdout_rejected_before_building_reference_predictions(self):
        date = pd.Timestamp("2025-01-01", tz=ZONE)
        frame = pd.DataFrame(dict(issue_time_utc=[date - 2 * HOUR],
                                  window_start_ist=[date - 8 * HOUR],
                                  window_end_ist=[date + 16 * HOUR]))
        self.assertEqual(frame.issue_time_utc.iloc[0].year, 2024)
        with (patch("phase5.evaluate.development_data", return_value=(frame, {})),
              patch("phase5.evaluate.reference_forecasts") as references,
              patch("phase5.evaluate.model_inputs") as preprocessing,
              patch("phase5.evaluate.xgboost_predictions") as fit):
            with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
                replay(DAILY, 3)
            for step in (references, preprocessing, fit):
                step.assert_not_called()

    def test_future_features_and_validation_labels_cannot_change_quarter_one(self):
        frame, entry = synthetic_daily_replay_data()
        dates = frame.window_end_ist
        validation = dates.dt.year.eq(2024)
        first = (validation & dates.dt.quarter.eq(1)).sum()
        with patch("phase5.evaluate.development_data", return_value=(frame, entry)):
            _, original, _, fit_errors = replay(DAILY, 3)
            self.assertTrue(np.isfinite(original.iloc[:first]).all().all())
            self.assertEqual(fit_errors[0]["train_scored"], 364)
            frame.loc[validation, TARGET[DAILY]] = 499
            later = validation & dates.dt.quarter.gt(1)
            frame.loc[later, "pm25_at_cutoff"] = 1e6
            frame.loc[later, "bulletin_season"] = "unseen"
            _, changed, _, _ = replay(DAILY, 3)
        pd.testing.assert_frame_equal(original.iloc[:first], changed.iloc[:first])


if __name__ == "__main__":
    unittest.main()
