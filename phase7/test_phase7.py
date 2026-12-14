"""Automated regression tests for Phase 7 optimization, safeguards, and warning evaluation."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import optuna
import pandas as pd

from phase3a.sources import HOUR, ZONE
from phase3b.features import columns
from phase4.design import DAILY, END, HOURLY, RELEASES, START, TARGET
from phase5.models import encode_categories

from .config import (
    MAX_TRIALS_PER_PRODUCT,
    PHASE3B_REFERENCE_PARAMS,
    config_digest,
    study_config_payload,
    study_db_path,
    study_name_for,
)
from .data import (
    build_context, feature_columns_for, integrate_delay_weather, load_development_weather_frame,
    verify_matched_population,
)
from .evaluate import (
    EvaluationResult,
    evaluate_retention_gate,
    evaluate_ridge_candidate,
    evaluate_shortlist,
    evaluate_xgb_candidate,
    summarize_predictions,
    verify_against_published_phase3b,
    verify_objective_parity,
)
from .optimize import optimize_product
from .study import open_storage, study_lock
from .warnings import _rank_key, _warning_selection


def _synthetic_daily_weather_frame():
    dates = pd.date_range("2023-01-01", "2024-12-31", tz=ZONE)
    n = len(dates)
    idx = np.arange(n, dtype=float)
    frame = pd.DataFrame(
        {
            "issue_time_utc": (dates - 2 * HOUR).tz_convert("UTC"),
            "window_start_ist": dates - 8 * HOUR,
            "window_end_ist": dates + 16 * HOUR,
            "bulletin_day_of_week": dates.dayofweek,
            "bulletin_season": np.where(dates.month.isin([12, 1, 2]), "winter", "other"),
            "aqi_lag_2d": 120.0 + (idx % 120),
            "pm25_at_cutoff": 60.0 + (idx % 80),
            "pm25_mean_24h": 55.0 + (idx % 70),
        }
    )
    for col in columns(DAILY):
        frame[col] = 10.0 + (idx % 15)
    # Create severe peaks (>400) in 2023 and 2024 Q1/Q4 so both training and validation have episodes.
    target = 150.0 + (idx % 180)
    target[dates.month.isin([1, 11, 12]) & ((dates.day % 11) == 0)] = 430.0
    frame[TARGET[DAILY]] = target
    frame["weather_point_missing"] = False
    base = [
        "bulletin_day_of_week",
        "bulletin_season",
        "aqi_lag_2d",
        "pm25_at_cutoff",
        "pm25_mean_24h",
    ]
    return frame, base


def _synthetic_hourly_weather_frame():
    # Minimal 2-station synthetic 2023-2024 grid covering 2 days per quarter + boundary days.
    dates = pd.date_range("2023-01-01", "2024-12-31", tz=ZONE)
    # Keep all 2023-2024 dates for 1 station? Using 20 days per quarter keeps folds fast (<0.5s).
    # Note: folds() requires at least 1 issue in each 2024 quarter and prior 2023 issues.
    rows = []
    for day in dates:
        for sid, lat, lon in (("site_a", 28.6, 77.2), ("site_b", 28.7, 77.3)):
            for hour in (0, 12):
                start = day + hour * HOUR
                rows.append((day - 2 * HOUR, sid, start, start + HOUR, hour + 2, lat, lon))
    frame = pd.DataFrame(
        rows,
        columns=[
            "issue_time_utc",
            "station_id",
            "interval_start_ist",
            "interval_end_ist",
            "lead_hours",
            "latitude",
            "longitude",
        ],
    )
    frame["issue_time_utc"] = frame["issue_time_utc"].dt.tz_convert("UTC")
    n = len(frame)
    idx = np.arange(n, dtype=float)
    frame["day_of_week"] = frame.interval_start_ist.dt.dayofweek
    frame["season"] = np.where(frame.interval_start_ist.dt.month.isin([12, 1, 2]), "winter", "other")
    frame["pm25_at_cutoff"] = 40.0 + (idx % 90)
    for col in columns(HOURLY):
        frame[col] = 5.0 + (idx % 12)
    target = 80.0 + (idx % 140)
    target[(frame.interval_start_ist.dt.month.isin([1, 11])) & ((idx % 17) == 0)] = 290.0
    frame[TARGET[HOURLY]] = target
    frame["weather_point_missing"] = False
    base = ["station_id", "day_of_week", "season", "lead_hours", "latitude", "longitude", "pm25_at_cutoff"]
    return frame, base


class SafeguardAndDataTests(unittest.TestCase):
    def test_holdout_2025_rejected_before_model_or_optuna_execution(self):
        holdout = pd.Timestamp("2025-01-01", tz=ZONE)
        for product in (DAILY, HOURLY):
            with self.subTest(product=product):
                start = holdout - 8 * HOUR if product == DAILY else holdout
                end = holdout + 16 * HOUR if product == DAILY else start + HOUR
                frame = pd.DataFrame(
                    {
                        "issue_time_utc": [(holdout - 2 * HOUR).tz_convert("UTC")],
                        START[product]: [start],
                        END[product]: [end],
                        TARGET[product]: [300.0],
                    }
                )
                with (
                    patch("phase7.data.load_development_weather_frame", return_value=(frame, ["pm25_at_cutoff"], {})),
                    patch("phase7.evaluate.XGBRegressor") as xgb_cls,
                    TemporaryDirectory() as tmp,
                ):
                    with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
                        optimize_product(
                            product,
                            max_trials=1,
                            studies_dir=Path(tmp) / "studies",
                            results_dir=Path(tmp) / "results",
                        )
                    xgb_cls.assert_not_called()

    def test_feature_removal_variants_and_forbidden_columns(self):
        base = ["pm25_at_cutoff", "bulletin_season"]
        daily_no_wind = feature_columns_for(DAILY, "without_wind", base)
        self.assertIn("pm25_at_cutoff", daily_no_wind)
        self.assertTrue(any("temperature" in c for c in daily_no_wind))
        for banned in ("u10_ms", "v10_ms", "speed10_ms", "ventilation_m2s"):
            self.assertFalse(any(banned in c for c in daily_no_wind))

        hourly_no_mix = feature_columns_for(HOURLY, "without_mixing", ["station_id", "pm25_at_cutoff"])
        for banned in ("pbl_m", "gradient_k_km", "ventilation_m2s"):
            self.assertFalse(any(banned in c for c in hourly_no_mix))

        with self.assertRaisesRegex(ValueError, "Forbidden"):
            feature_columns_for(DAILY, "weather", ["pm25_at_cutoff", TARGET[DAILY]])

    def test_delay6_weather_join_validates_one_to_one_and_coordinate_missingness(self):
        frame, _ = _synthetic_hourly_weather_frame()
        wx = frame.copy()
        base_only = frame.drop(columns=[*columns(HOURLY), "weather_point_missing"]).copy()
        joined = integrate_delay_weather(base_only, wx, HOURLY)
        self.assertEqual(len(joined), len(frame))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            integrate_delay_weather(base_only, wx.iloc[1:], HOURLY)
        bad_wx = wx.copy()
        bad_wx.loc[0, "weather_point_missing"] = True
        with self.assertRaisesRegex(ValueError, "coordinate coverage"):
            integrate_delay_weather(base_only, bad_wx, HOURLY)
        bad_wx = wx.copy()
        bad_wx.loc[0, TARGET[HOURLY]] += 1
        with self.assertRaisesRegex(ValueError, "Observation delays differ"):
            integrate_delay_weather(base_only, bad_wx, HOURLY)

    def test_matched_population_requires_identical_keys_and_outcomes(self):
        frame, base = _synthetic_daily_weather_frame()
        rows = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False).rows
        verify_matched_population(rows, rows.iloc[::-1], DAILY)
        shifted = rows.copy()
        shifted.loc[shifted.index[0], "actual"] += 1
        with self.assertRaisesRegex(ValueError, "different scoring populations"):
            verify_matched_population(rows, shifted, DAILY)
        frame.loc[frame.index[0], TARGET[DAILY]] = np.inf
        with self.assertRaisesRegex(ValueError, "labels must be finite"):
            build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)

    def test_prepared_fold_categories_match_direct_encoding_and_block_future_leakage(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {"test": "abc"}, verify_published_folds=False)
        selected = feature_columns_for(DAILY, "without_wind", base)
        for fold in ctx.folds:
            direct_tr, direct_va = encode_categories(
                frame[selected].iloc[fold.train_idx], frame[selected].iloc[fold.valid_idx]
            )
            pd.testing.assert_frame_equal(fold.x_train[selected], direct_tr)
            pd.testing.assert_frame_equal(fold.x_valid[selected], direct_va)

        # Perturbing 2024 labels and later-quarter predictors must leave Q1 predictions unchanged.
        res1 = evaluate_xgb_candidate(
            ctx,
            "weather",
            {**PHASE3B_REFERENCE_PARAMS[DAILY], "n_estimators": 20},
            candidate_id="orig",
            include_seasons=False,
            include_pr_auc=False,
        )
        perturbed = frame.copy()
        is_2024 = perturbed["window_end_ist"].dt.year.eq(2024)
        later = is_2024 & perturbed["window_end_ist"].dt.quarter.gt(1)
        perturbed.loc[is_2024, TARGET[DAILY]] = 499.0
        perturbed.loc[later, "pm25_at_cutoff"] = 9999.0
        perturbed.loc[later, "bulletin_season"] = "unseen_season"
        ctx2 = build_context(perturbed, DAILY, 3, base, {"test": "abc"}, verify_published_folds=False)
        res2 = evaluate_xgb_candidate(
            ctx2,
            "weather",
            {**PHASE3B_REFERENCE_PARAMS[DAILY], "n_estimators": 20},
            candidate_id="pert",
            include_seasons=False,
            include_pr_auc=False,
        )
        q1_count = int((ctx.dates.quarter == 1).sum())
        np.testing.assert_allclose(res1.predictions[:q1_count], res2.predictions[:q1_count])


class OptunaStudyAndResumeTests(unittest.TestCase):
    def test_trial_budget_cap_and_resume_with_sqlite_persistence(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {"release": "sha1"}, verify_published_folds=False)

        with TemporaryDirectory() as tmp:
            studies_dir = Path(tmp) / "studies"
            results_dir = Path(tmp) / "results"

            with self.assertRaisesRegex(ValueError, "between 1 and 12"):
                optimize_product(
                    DAILY,
                    max_trials=MAX_TRIALS_PER_PRODUCT + 1,
                    studies_dir=studies_dir,
                    results_dir=results_dir,
                    context=ctx,
                )

            # Run 1 trial, resume to 3, resume to 5, verify exact counts and artifacts.
            s1 = optimize_product(DAILY, max_trials=1, studies_dir=studies_dir, results_dir=results_dir, context=ctx)
            self.assertEqual(s1["total_trials"], 1)
            s2 = optimize_product(DAILY, max_trials=3, studies_dir=studies_dir, results_dir=results_dir, context=ctx)
            self.assertEqual(s2["total_trials"], 3)
            self.assertEqual(s2["completed_trials"], 3)

            # Resuming at same cap runs zero additional trials.
            s3 = optimize_product(DAILY, max_trials=3, studies_dir=studies_dir, results_dir=results_dir, context=ctx)
            self.assertEqual(s3["total_trials"], 3)

            trials_df = pd.read_csv(results_dir / f"{DAILY}_trials.csv")
            folds_df = pd.read_csv(results_dir / f"{DAILY}_fold_metrics.csv")
            failures_df = pd.read_csv(results_dir / f"{DAILY}_failures.csv")
            config_json = json.loads((results_dir / f"{DAILY}_study_config.json").read_text(encoding="utf-8"))

            self.assertEqual(len(trials_df), 3)
            self.assertEqual(trials_df["is_reference"].tolist(), [True, True, False])
            self.assertEqual(trials_df["feature_set"].tolist()[:2], ["weather", "without_wind"])
            self.assertEqual(len(folds_df), 3 * 4)
            self.assertEqual(len(failures_df), 0)
            self.assertEqual(config_json["status"]["best_trial_number"], s2["best_trial_number"])

            # Verify evaluate_shortlist works directly on this persistent checkpoint for synthetic delays.
            with patch("phase7.evaluate.prepare_context", return_value=ctx):
                decisions = evaluate_shortlist(
                    (DAILY,),
                    studies_dir=studies_dir,
                    results_dir=results_dir,
                    delays=(3,),
                    verify_published_benchmarks=False,
                )
            self.assertIn(DAILY, decisions)
            self.assertEqual(decisions[DAILY]["decision"], "preliminary")
            self.assertFalse(decisions[DAILY]["final_selection_authorized"])
            self.assertIn("objective_parity", decisions[DAILY])

    def test_delay6_loader_joins_verified_weather_and_records_digests(self):
        from phase3b.build import WEATHER_SHA
        frame, base = _synthetic_daily_weather_frame()
        wx_cols = list(columns(DAILY))
        base_only = frame.drop(columns=[*wx_cols, "weather_point_missing"]).copy()
        manifest_3b = {
            "weather_manifest_sha256": WEATHER_SHA,
            "delay_hours": 3,
            "phase3a_manifest_sha256": RELEASES[3][1],
            "files": {"daily_aqi.parquet": "p3b_file_sha"},
            "products": {
                DAILY: {
                    "base_features": base,
                    "weather_features": wx_cols,
                }
            },
        }
        entry_6h = {"feature_columns": base, "sha256": "p3a_6h_sha"}
        with (
            patch("phase7.data.read_json", return_value=manifest_3b),
            patch("phase7.data.checked"),
            patch("phase7.data.development_data", return_value=(base_only, entry_6h)),
            patch("phase7.data.read_development_table", return_value=frame),
        ):
            loaded, loaded_base, digests = load_development_weather_frame(DAILY, 6)
        self.assertEqual(loaded_base, base)
        self.assertEqual(len(loaded), len(frame))
        self.assertEqual(digests["phase3a_daily_aqi_parquet_sha256"], "p3a_6h_sha")
        self.assertEqual(digests["phase3b_daily_aqi_parquet_sha256"], "p3b_file_sha")

    def test_benchmark_verifier_catches_mismatch_and_skips_tuned_candidates(self):
        fake = EvaluationResult(
            candidate_id="fixed_weather_ridge",
            model_family="ridge",
            feature_set="weather",
            delay_hours=3,
            predictions=np.array([1.0]),
            overall={"product": DAILY, "mae": 99.0, "recall": 0.1, "fp": 0},
            summary_rows=[],
            fold_rows=[],
            runtime_seconds=0.1,
        )
        with self.assertRaises(AssertionError):
            verify_against_published_phase3b([fake])

        tuned = EvaluationResult(
            candidate_id="optuna_best_trial_2",
            model_family="xgboost",
            feature_set="without_wind",
            delay_hours=3,
            predictions=np.array([1.0]),
            overall={"product": DAILY, "mae": 24.5, "recall": 0.4, "fp": 0},
            summary_rows=[],
            fold_rows=[],
            runtime_seconds=0.1,
        )
        verify_against_published_phase3b([tuned])

    def test_incompatible_checkpoint_config_fails_closed(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx1 = build_context(frame, DAILY, 3, base, {"release": "sha_v1"}, verify_published_folds=False)
        ctx2 = build_context(frame, DAILY, 3, base, {"release": "sha_v2"}, verify_published_folds=False)

        with TemporaryDirectory() as tmp:
            studies_dir = Path(tmp) / "studies"
            results_dir = Path(tmp) / "results"
            optimize_product(DAILY, max_trials=1, studies_dir=studies_dir, results_dir=results_dir, context=ctx1)

            with self.assertRaisesRegex(ValueError, "Incompatible study configuration"):
                optimize_product(DAILY, max_trials=2, studies_dir=studies_dir, results_dir=results_dir, context=ctx2)
            with self.assertRaisesRegex(ValueError, "Incompatible study configuration"):
                optimize_product(
                    DAILY, max_trials=2, seed=99, studies_dir=studies_dir, results_dir=results_dir, context=ctx1
                )
            with open_storage(study_db_path(DAILY, studies_dir)) as storage:
                study = optuna.load_study(study_name=study_name_for(DAILY), storage=storage)
                stored = json.loads(study.user_attrs["phase7_config_json"])
                stored["validation_year"] = 2023
                study.set_user_attr("phase7_config_json", json.dumps(stored))
            with patch("phase7.evaluate.prepare_context", return_value=ctx1):
                with self.assertRaisesRegex(ValueError, "validation_year"):
                    evaluate_shortlist((DAILY,), studies_dir=studies_dir, results_dir=results_dir, delays=(3,))

    def test_process_lock_blocks_optimizer_and_evaluator(self):
        with TemporaryDirectory() as tmp:
            studies_dir = Path(tmp) / "studies"
            with study_lock(study_db_path(DAILY, studies_dir)):
                script = """
from pathlib import Path
import sys
from phase7.config import DAILY
from phase7.evaluate import evaluate_shortlist
from phase7.optimize import optimize_product

directory = Path(sys.argv[1])
for operation, product in ((optimize_product, DAILY), (evaluate_shortlist, (DAILY,))):
    try:
        operation(product, studies_dir=directory)
    except RuntimeError as exc:
        assert 'study is already in use' in str(exc), exc
    else:
        raise AssertionError('Study operation bypassed the process lock')
"""
                subprocess.run([sys.executable, "-B", "-c", script, str(studies_dir)], check=True, timeout=30)
            with study_lock(study_db_path(DAILY, studies_dir)):
                self.assertFalse(study_db_path(DAILY, studies_dir).exists())

    def test_partial_initialization_and_waiting_reference_resume(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            db_path = study_db_path(DAILY, directory)
            with open_storage(db_path) as storage:
                study = optuna.create_study(study_name=study_name_for(DAILY), storage=storage)
                study.set_user_attr("phase7_config_sha256", config_digest(study_config_payload(DAILY)))
            with patch.object(optuna.Study, "optimize", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    optimize_product(DAILY, max_trials=1, studies_dir=directory, results_dir=directory, context=ctx)
            status = optimize_product(
                DAILY, max_trials=3, studies_dir=directory, results_dir=directory, context=ctx,
                objective_fn=lambda *_: 1.0,
            )
            self.assertEqual(status["completed_trials"], 3)
            trials = pd.read_csv(directory / f"{DAILY}_trials.csv")
            self.assertEqual(trials["reference_key"].dropna().tolist(), [
                "fixed_weather_phase3b", "fixed_without_wind_phase3b",
            ])

    def test_keyboard_interrupt_and_nonfinite_objective_are_recorded(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)

            def interrupt(*_):
                raise KeyboardInterrupt

            with self.assertRaises(KeyboardInterrupt):
                optimize_product(DAILY, max_trials=1, studies_dir=directory, results_dir=directory,
                                 context=ctx, objective_fn=interrupt)
            status = optimize_product(DAILY, max_trials=2, studies_dir=directory, results_dir=directory,
                                      context=ctx, objective_fn=lambda *_: np.inf)
            self.assertEqual(status["failed_trials"], 2)
            failures = pd.read_csv(directory / f"{DAILY}_failures.csv")
            self.assertEqual(failures["trial_number"].tolist(), [0, 1])
            self.assertIn("KeyboardInterrupt", failures.loc[0, "failure_reason"])
            self.assertIn("Non-finite validation MAE", failures.loc[1, "failure_reason"])

    def test_stale_running_trial_and_exceptions_logged_and_counted_in_cap(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {"release": "sha1"}, verify_published_folds=False)

        with TemporaryDirectory() as tmp:
            studies_dir = Path(tmp) / "studies"
            results_dir = Path(tmp) / "results"
            optimize_product(DAILY, max_trials=1, studies_dir=studies_dir, results_dir=results_dir, context=ctx)

            # Simulate a crashed process leaving Trial #1 in RUNNING state in SQLite.
            db_path = study_db_path(DAILY, studies_dir)
            with open_storage(db_path) as storage:
                study = optuna.load_study(study_name=study_name_for(DAILY), storage=storage)
                study.ask()

            def flaky_obj(trial, _ctx, _fs, _params):
                if trial.number == 2:
                    raise RuntimeError("Simulated trial error")
                return 25.0

            status = optimize_product(
                DAILY,
                max_trials=4,
                studies_dir=studies_dir,
                results_dir=results_dir,
                context=ctx,
                objective_fn=flaky_obj,
            )
            self.assertEqual(status["total_trials"], 4)
            self.assertEqual(status["failed_trials"], 2)
            failures_df = pd.read_csv(results_dir / f"{DAILY}_failures.csv")
            self.assertEqual(len(failures_df), 2)
            self.assertTrue(bool(failures_df.loc[0, "interrupted_recovery"]))
            self.assertIn("RuntimeError", failures_df.loc[1, "failure_reason"])

    def test_fixed_seed_reproducibility(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {"release": "sha1"}, verify_published_folds=False)
        runs = []
        for _ in range(2):
            with TemporaryDirectory() as tmp:
                studies_dir = Path(tmp) / "studies"
                results_dir = Path(tmp) / "results"
                optimize_product(DAILY, max_trials=4, studies_dir=studies_dir, results_dir=results_dir, context=ctx)
                runs.append(pd.read_csv(results_dir / f"{DAILY}_trials.csv"))
        pd.testing.assert_frame_equal(
            runs[0].drop(columns=["runtime_seconds"]),
            runs[1].drop(columns=["runtime_seconds"]),
        )


class RetentionAndWarningScoringTests(unittest.TestCase):
    def _dummy_result(self, candidate_id: str, overall_mae: float, overall_rmse: float, q_maes: list[float]) -> EvaluationResult:
        summary_rows = [
            {"breakdown": "overall", "group": "all", "mae": overall_mae, "rmse": overall_rmse},
            *[
                {"breakdown": "quarter", "group": str(i + 1), "mae": q_mae, "rmse": overall_rmse}
                for i, q_mae in enumerate(q_maes)
            ],
        ]
        return EvaluationResult(
            candidate_id=candidate_id,
            model_family="xgboost",
            feature_set="weather",
            delay_hours=3,
            predictions=np.array([100.0]),
            overall=summary_rows[0],
            summary_rows=summary_rows,
            fold_rows=[],
            runtime_seconds=0.1,
        )

    def test_retention_gate_rejects_negligible_or_unstable_improvements(self):
        fixed = self._dummy_result("fixed", 25.0, 33.0, [30.0, 27.0, 15.0, 28.0])
        # 0.4% improvement -> retain fixed
        negligible = self._dummy_result("negligible", 24.90, 32.8, [29.8, 26.9, 14.9, 27.9])
        self.assertTrue(evaluate_retention_gate(DAILY, fixed, negligible)["retained_fixed_model"])

        # 2.0% MAE improvement, but only 1 quarter improved -> retain fixed
        single_quarter = self._dummy_result("one_q", 24.50, 32.5, [28.0, 27.1, 15.1, 28.1])
        self.assertTrue(evaluate_retention_gate(DAILY, fixed, single_quarter)["retained_fixed_model"])

        # 2.0% MAE improvement, RMSE degrades > 2% -> retain fixed
        bad_rmse = self._dummy_result("bad_rmse", 24.50, 34.0, [29.0, 26.5, 14.5, 28.0])
        self.assertTrue(evaluate_retention_gate(DAILY, fixed, bad_rmse)["retained_fixed_model"])

        # Passes all 3 gates -> adopt tuned
        strong = self._dummy_result("strong", 24.50, 32.5, [29.0, 26.5, 14.5, 28.0])
        decision = evaluate_retention_gate(DAILY, fixed, strong)
        self.assertFalse(decision["retained_fixed_model"])
        self.assertEqual(decision["decision"], "adopt_tuned")

    def test_warning_metrics_episode_onset_and_ranking(self):
        frame, base = _synthetic_hourly_weather_frame()
        ctx = build_context(frame, HOURLY, 3, base, {"release": "sha1"}, verify_published_folds=False)
        ridge = evaluate_ridge_candidate(ctx, "weather", include_seasons=False)
        self.assertEqual(ridge.overall["scored"], ridge.overall["scheduled"])
        self.assertIn("onset_recall", ridge.overall)
        self.assertIn("episodes_detected", ridge.overall)

        # Reject missing or NaN predictions in summarize_predictions.
        bad = ridge.predictions.copy()
        bad[0] = np.nan
        with self.assertRaisesRegex(ValueError, "Missing, nonfinite"):
            summarize_predictions(ctx, bad, candidate_id="bad", model_family="ridge", feature_set="weather")

        # Ranking favors gate-compliant higher-F1 candidate over high-FPR candidate.
        compliant = {"passes_warning_gate": True, "f1": 0.55, "episode_recall": 0.50, "onset_recall": 0.40, "recall": 0.52}
        noisy = {"passes_warning_gate": False, "f1": 0.60, "episode_recall": 0.80, "onset_recall": 0.70, "recall": 0.90}
        self.assertGreater(_rank_key(compliant), _rank_key(noisy))

    def test_warning_selection_fails_closed_and_ranks_across_delays(self):
        def warning(name, f1, passes):
            return dict(candidate_id=name, f1=f1, passes_warning_gate=passes, precision=0.6,
                        recall=0.5, false_positive_rate=0.01, episode_recall=0.4,
                        onset_recall=np.nan, mae=30.0, tp=6, fp=4, fn=6, tn=396,
                        episodes_detected=2, episodes_scored=5, onsets_scored=5)

        failed = warning("noisy", 0.9, False)
        empty = _warning_selection({6: [failed], 3: [failed]})
        self.assertIsNone(empty["3h"]["selected_warning_model"])
        self.assertIsNone(empty["cross_delay"]["selected_warning_model"])
        self.assertIsNone(empty["3h"]["ranking"][0]["onset_recall"])
        json.dumps(empty, allow_nan=False)

        three = [warning("fast_only", 0.9, True), warning("z", 0.5, True), warning("a", 0.5, True)]
        six = [warning("fast_only", 0.8, False), warning("z", 0.6, True), warning("a", 0.6, True)]
        result = _warning_selection({3: three, 6: six})
        self.assertEqual(result, _warning_selection({6: six[::-1], 3: three[::-1]}))
        self.assertEqual(result["3h"]["selected_warning_model"], "fast_only")
        self.assertEqual(result["cross_delay"]["selected_warning_model"], "a")

    def test_weights_are_applied_to_severe_training_rows_only(self):
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        with patch("phase7.evaluate.XGBRegressor") as estimator:
            estimator.return_value.predict.side_effect = lambda inputs: np.full(len(inputs), 200.0)
            for weight in (1.0, 2.0):
                estimator.return_value.fit.reset_mock()
                evaluate_xgb_candidate(
                    ctx, "weather", {}, candidate_id="test", sample_weight_severe=weight,
                    include_seasons=False, include_pr_auc=False,
                )
                calls = estimator.return_value.fit.call_args_list
                self.assertEqual(len(calls), len(ctx.folds))
                for call, fold in zip(calls, ctx.folds, strict=True):
                    np.testing.assert_array_equal(call.args[1], fold.y_train)
                    actual_weights = call.kwargs["sample_weight"]
                    if weight == 1.0:
                        self.assertIsNone(actual_weights)
                    else:
                        np.testing.assert_array_equal(actual_weights, np.where(fold.y_train > 400, 2.0, 1.0))

    def test_objective_parity_rejects_mismatched_development_mae(self):
        trial = optuna.trial.create_trial(value=25.0)
        result = self._dummy_result("replayed", 25.01, 33.0, [30.0, 27.0, 15.0, 28.0])
        result.overall["product"] = DAILY
        with self.assertRaisesRegex(ValueError, "Objective mismatch"):
            verify_objective_parity(trial, result)


if __name__ == "__main__":
    unittest.main()
