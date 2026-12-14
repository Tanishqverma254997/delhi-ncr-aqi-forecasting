import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from phase3a.sources import HOUR, ZONE
from phase4.design import DAILY, END, HOURLY, START, TARGET, folds
from phase5.evaluate import BASELINES
from .evaluate import earlier_split, earlier_threshold, replay
from .models import point_forecasts
from .scoring import POINT_MODELS, PROBABILITY, select_threshold, summarize


def synthetic_history(product):
    days = pd.date_range("2023-01-01", "2024-12-31", tz=ZONE)
    if product == DAILY:
        start, end = days - 8 * HOUR, days + 16 * HOUR
    else:
        days = days.repeat(24)
        start = days + np.tile(np.arange(24), len(days) // 24) * HOUR
        end = start + HOUR
    return pd.DataFrame({
        "issue_time_utc": (days - 2 * HOUR).tz_convert("UTC"),
        START[product]: start, END[product]: end, TARGET[product]: 100.,
    })


class ThresholdTests(unittest.TestCase):
    def test_f1_grid_ties_prefer_higher_threshold(self):
        severe = np.array([True, True, False, False])
        winner, trials = select_threshold(severe, np.array([.43, .31, .15, .09]))
        self.assertEqual(winner, .30)
        self.assertEqual([row["threshold"] for row in trials if row["selected"]], [.30])
        self.assertEqual(next(row["f1"] for row in trials if row["selected"]), 1)
        with self.assertRaisesRegex(ValueError, "both classes"):
            select_threshold(np.zeros(4, dtype=bool), np.ones(4))

    def test_selection_labels_are_available_before_outer_issue(self):
        for product in (DAILY, HOURLY):
            frame = synthetic_history(product)
            for delay in (3, 6):
                with self.subTest(product=product, delay=delay):
                    train, valid, _ = next(folds(frame, product, delay))
                    fit, selection, _ = earlier_split(frame, product, delay, train)
                    last_label_delay = (24 if product == DAILY else delay) * HOUR
                    self.assertLessEqual(frame.iloc[fit][END[product]].max() + last_label_delay,
                                         frame.iloc[selection].issue_time_utc.min())
                    self.assertLessEqual(frame.iloc[selection][END[product]].max() + last_label_delay,
                                         frame.iloc[valid].issue_time_utc.min())
                    key = END[product] if product == DAILY else START[product]
                    self.assertEqual(frame.iloc[selection][key].dt.date.max().isoformat(), "2023-12-30")
                    self.assertFalse(np.intersect1d(fit, selection).size)
                    self.assertFalse(np.intersect1d(valid, selection).size)

    def test_perturbing_2024_inputs_and_labels_cannot_change_threshold(self):
        frame = synthetic_history(DAILY)
        inputs = pd.DataFrame({"feature": np.arange(len(frame)) % 10}, index=frame.index)
        severe = inputs.feature.to_numpy() > 5
        outer = next(folds(frame, DAILY, 3))
        future = frame.window_end_ist.dt.year.eq(2024).to_numpy()
        with patch("phase5b.evaluate.severe_probabilities", side_effect=lambda _, x, y, v:
                   (v.feature.to_numpy() / 10)) as estimator:
            first = earlier_threshold(frame, inputs, severe, DAILY, 3, outer)
            inputs.loc[future, "feature"] = 999
            severe[future] = ~severe[future]
            second = earlier_threshold(frame, inputs, severe, DAILY, 3, outer)
        self.assertEqual(first, second)
        for call in estimator.call_args_list:
            _, train, _, selected = call.args
            self.assertTrue(frame.loc[train.index, "window_end_ist"].dt.year.eq(2023).all())
            self.assertTrue(frame.loc[selected.index, "window_end_ist"].dt.year.eq(2023).all())


class ReplayTests(unittest.TestCase):
    def test_weights_apply_to_severe_training_targets_only(self):
        baseline = Mock()
        weighted = Mock()
        for model in (baseline, weighted):
            model.fit.return_value = model
            model.predict.return_value = np.array([-5., 650.])
        inputs = pd.DataFrame({"aqi_lag_2d": [100, 200]})
        with patch("phase5b.models.regression_estimator", side_effect=[baseline, weighted]):
            raw, bounded = point_forecasts(DAILY, inputs, np.array([400., 401.]), inputs,
                                            np.array([False, True]))
        self.assertEqual(baseline.fit.call_args.kwargs, {})
        np.testing.assert_array_equal(weighted.fit.call_args.kwargs["sample_weight"], [1., 2.])
        np.testing.assert_array_equal(raw, [-5., 650.])
        np.testing.assert_array_equal(bounded, [0., 500.])

    def test_holdout_cannot_reach_model_or_threshold_code(self):
        holdout = pd.Timestamp("2025-01-01", tz=ZONE)
        frame = pd.DataFrame({"window_end_ist": [holdout + 16 * HOUR]})
        with (patch("phase5b.evaluate.development_data", return_value=(frame, {})),
              patch("phase5b.evaluate.model_inputs") as inputs,
              patch("phase5b.evaluate.earlier_threshold") as selection):
            with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
                replay(DAILY, 3)
        inputs.assert_not_called()
        selection.assert_not_called()


class ScoringTests(unittest.TestCase):
    def test_paired_population_and_episode_detection(self):
        dates = pd.date_range("2024-01-01", periods=8, tz=ZONE)
        actual = [390, 420, 430, np.nan, 450, 400, 470, 389]
        rows = pd.DataFrame(dict(issue=dates - 2 * HOUR, start=dates - 8 * HOUR,
                                 actual=actual, station="Delhi"))
        points = [395, 410, 400, 390, 450, 400, 480, 380]
        predictions = pd.DataFrame({k: points for k in (*BASELINES, *POINT_MODELS)})
        predictions.loc[1, "seasonal"] = np.nan
        predictions[PROBABILITY] = [.1, .9, .3, .8, .4, .8, .1, .05]
        forecasts = {3: predictions, 6: predictions.copy()}
        scores = pd.DataFrame(summarize(DAILY, rows, forecasts, {3: .3, 6: .3}, BASELINES))
        overall = scores[scores.quarter.eq("all") & scores.delay_hours.eq(3)].set_index("model")
        tuned = overall.loc["classifier_earlier_f1"]
        self.assertEqual(tuned.scored, 6)
        self.assertEqual(tuned.tp, 2)
        self.assertEqual(tuned.fp, 1)
        self.assertAlmostEqual(tuned.recall, 2 / 3)
        self.assertAlmostEqual(tuned.f1, 2 / 3)
        self.assertEqual(tuned.episodes_detected, 2)
        self.assertEqual(tuned.onsets_scored, 2)
        self.assertEqual(tuned.onset_recall, .5)
        self.assertEqual(tuned.recall_leave_one_episode_out_min, .5)
        self.assertEqual(tuned.recall_leave_one_episode_out_max, 1)
        self.assertTrue(np.isnan(tuned.overall_mae))
        self.assertTrue(np.isnan(tuned.severe_bias))
        self.assertEqual(tuned.pr_auc, overall.loc["classifier_default", "pr_auc"])
        self.assertEqual(overall.loc["xgboost_raw", "tp"], 2)
        self.assertEqual(overall.loc["xgboost_raw", "fp"], 0)
        forecasts[6].loc[4, PROBABILITY] = np.nan
        with self.assertRaisesRegex(ValueError, "cannot change the Phase 4 scoring population"):
            summarize(DAILY, rows, forecasts, {3: .3, 6: .3}, BASELINES)


if __name__ == "__main__":
    unittest.main()
