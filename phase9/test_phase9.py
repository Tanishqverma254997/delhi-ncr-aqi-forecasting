"""Focused regression tests for Phase 9 explainability, alignment, additivity, and freeze integrity."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import shap

from phase3a.sources import HOUR, ZONE
from phase4.design import DAILY, END, HOURLY, START, TARGET
from phase7.data import build_context
from phase7.test_phase7 import _synthetic_daily_weather_frame, _synthetic_hourly_weather_frame

from .config import (
    GROUP_ORDER,
    FrozenModelSpec,
    classify_feature,
    feature_group_map,
    load_frozen_models,
    verify_phase8_freeze,
)
from .explainers import (
    compute_additivity_and_clipping_audit,
    compute_global_importance,
    compute_group_importance,
    explain_model_development_folds,
    explain_ridge_rows,
    explain_selected_cases,
    explain_xgboost_rows,
    fit_frozen_estimator,
    select_quarter_sample_positions,
    select_representative_cases,
)
from .plots import (
    plot_beeswarm,
    plot_daily_ridge_vs_xgb_tail,
    plot_dependence_grid,
    plot_feature_importance_bar,
    plot_group_comparison,
    plot_ridge_coefficients,
    plot_waterfall,
)


def _align_spec_to_synthetic(spec: FrozenModelSpec, frame: pd.DataFrame) -> FrozenModelSpec:
    """Adapt frozen spec feature allowlist to synthetic frames while keeping all model settings identical."""
    cols = tuple(c for c in spec.features if c in frame.columns)
    return FrozenModelSpec(
        model_key=spec.model_key,
        product=spec.product,
        slot=spec.slot,
        display_name=spec.display_name,
        short_name=spec.short_name,
        family=spec.family,
        feature_set=spec.feature_set,
        features=cols,
        params=dict(spec.params),
        severe_weight=spec.severe_weight,
        threshold=spec.threshold,
        prediction_bounds=spec.prediction_bounds,
    )


class FreezeAndFeatureAlignmentTests(unittest.TestCase):
    def test_phase8_freeze_preservation_passes_and_detects_tampering(self):
        frozen = verify_phase8_freeze()
        self.assertIn("products", frozen)
        with patch("phase9.config.text_digest_lf", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "Frozen Phase 8 source changed"):
                verify_phase8_freeze()

    def test_frozen_specs_and_feature_group_partition(self):
        specs = load_frozen_models(verify_freeze=True)
        self.assertEqual(set(specs), {"daily_point", "daily_warning", "hourly_point", "hourly_warning"})
        self.assertEqual(specs["daily_point"].family, "xgboost")
        self.assertEqual(specs["daily_warning"].family, "ridge")
        self.assertEqual(specs["hourly_point"].family, "xgboost")
        self.assertEqual(specs["hourly_warning"].family, "xgboost")
        self.assertEqual(specs["hourly_warning"].feature_set, "without_mixing")
        self.assertEqual(specs["hourly_warning"].severe_weight, 2.0)

        for banned in ("wx_pbl_m", "wx_gradient_k_km", "wx_ventilation_m2s"):
            self.assertIn(banned, specs["hourly_point"].features)
            self.assertNotIn(banned, specs["hourly_warning"].features)

        for model_key, spec in specs.items():
            with self.subTest(model_key=model_key):
                gmap = feature_group_map(spec.features)
                self.assertEqual(len(gmap), len(spec.features))
                self.assertTrue(set(gmap.values()).issubset(GROUP_ORDER))
                self.assertEqual(classify_feature(spec.features[0]), gmap[spec.features[0]])

    def test_missing_feature_raises_key_error(self):
        specs = load_frozen_models(verify_freeze=True)
        frame, base = _synthetic_daily_weather_frame()
        spec = _align_spec_to_synthetic(specs["daily_point"], frame)
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        fold = ctx.folds[0]
        est = fit_frozen_estimator(spec, fold.x_train[list(spec.features)], fold.y_train)
        broken = fold.x_valid[list(spec.features[:-1])]
        with self.assertRaises(KeyError):
            explain_xgboost_rows(est, broken, spec)


class AttributionCorrectnessTests(unittest.TestCase):
    def test_xgboost_treeshap_additivity_parity_and_clipping_delta(self):
        specs = load_frozen_models(verify_freeze=True)
        frame, base = _synthetic_hourly_weather_frame()
        # Inject realistic missing values and extreme targets so clipping (<0) and missing paths are exercised.
        frame.loc[frame.index[::7], "pm25_at_cutoff"] = np.nan
        frame.loc[frame.index[:20], TARGET[HOURLY]] = -50.0
        ctx = build_context(frame, HOURLY, 3, base, {}, verify_published_folds=False)

        for key in ("hourly_point", "hourly_warning"):
            spec = _align_spec_to_synthetic(specs[key], frame)
            fold = ctx.folds[0]
            x_tr = fold.x_train[list(spec.features)]
            x_va = fold.x_valid[list(spec.features)].iloc[:120]
            est = fit_frozen_estimator(spec, x_tr, fold.y_train)
            bundle = explain_xgboost_rows(est, x_va, spec, actual=ctx.actual[fold.valid_idx[:120]])

            raw = est.predict(x_va).astype(float)
            reconstructed = bundle.base_values + bundle.shap_values.sum(axis=1)
            np.testing.assert_allclose(reconstructed, raw, atol=1e-3, rtol=0)
            self.assertLess(bundle.max_additivity_error, 1e-3)

            # Verify parity against shap.TreeExplainer default tree_path_dependent values.
            tree_exp = shap.TreeExplainer(est)
            sv = tree_exp.shap_values(x_va)
            np.testing.assert_allclose(bundle.shap_values, sv, atol=1e-4, rtol=0)

            # Verify clipping bounds and explicit delta tracking.
            self.assertTrue((bundle.clipped_predictions >= 0.0).all())
            np.testing.assert_allclose(
                bundle.clipped_predictions - bundle.raw_predictions,
                bundle.clipping_deltas,
                atol=1e-12,
            )

    def test_ridge_linear_explanation_accounts_for_imputation_scaling_ohe_and_clipping(self):
        specs = load_frozen_models(verify_freeze=True)
        frame, base = _synthetic_daily_weather_frame()
        # Ensure training has NaNs (to exercise training-median imputation) and high extremes (>500 raw Ridge).
        frame.loc[frame.index[:5], "pm25_at_cutoff"] = np.nan
        frame.loc[frame.index[10], "pm25_mean_24h"] = np.nan
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)

        spec = _align_spec_to_synthetic(specs["daily_warning"], frame)
        fold = ctx.folds[3]
        features = list(spec.features)
        x_tr = ctx.raw_inputs[features].iloc[fold.train_idx].copy()
        x_va = ctx.raw_inputs[features].iloc[fold.valid_idx].copy()
        # Inject missing value, unseen category, and extreme value into evaluation rows.
        x_va.iloc[0, x_va.columns.get_loc("pm25_at_cutoff")] = np.nan
        x_va.iloc[1, x_va.columns.get_loc("bulletin_season")] = "unseen_season"
        x_va.iloc[2, x_va.columns.get_loc("pm25_at_cutoff")] = 5000.0
        x_va.iloc[3, x_va.columns.get_loc("pm25_at_cutoff")] = -5000.0

        est = fit_frozen_estimator(spec, x_tr, fold.y_train)
        bundle = explain_ridge_rows(est, x_tr, x_va, spec, actual=ctx.actual[fold.valid_idx])

        raw = est.predict(x_va).astype(float)
        reconstructed = bundle.base_values + bundle.shap_values.sum(axis=1)
        np.testing.assert_allclose(reconstructed, raw, atol=1e-9, rtol=0)
        np.testing.assert_allclose(bundle.base_values, float(np.mean(est.predict(x_tr))), atol=1e-9)

        # Verify clipped bounds [0, 500] and nonzero clipping delta on extreme raw predictions.
        self.assertTrue((bundle.clipped_predictions >= 0.0).all() and (bundle.clipped_predictions <= 500.0).all())
        self.assertGreater(abs(bundle.clipping_deltas[2]), 1.0)
        self.assertGreater(abs(bundle.clipping_deltas[3]), 1.0)

        # Verify training median imputation attribution math for row 0.
        enc_df = bundle.ridge_encoded
        pm_row = enc_df.loc[enc_df["encoded_feature"].eq("pm25_at_cutoff")].iloc[0]
        expected_imputed_z = (pm_row["train_median"] - pm_row["train_mean_after_impute"]) / pm_row["train_std_after_impute"]
        expected_phi = pm_row["coef_transformed"] * expected_imputed_z
        pm_idx = bundle.feature_names.index("pm25_at_cutoff")
        self.assertAlmostEqual(bundle.shap_values[0, pm_idx], expected_phi, places=8)
        self.assertEqual(int(pm_row["eval_missing_count"]), 1)

        # Verify unseen category in row 1 yields zero minus sum(coef * train_freq) for bulletin_season.
        season_rows = enc_df.loc[enc_df["original_feature"].eq("bulletin_season")]
        expected_unseen_phi = float(-(season_rows["coef_transformed"] * season_rows["train_category_freq"]).sum())
        season_idx = bundle.feature_names.index("bulletin_season")
        self.assertAlmostEqual(bundle.shap_values[1, season_idx], expected_unseen_phi, places=8)

    def test_group_importance_sums_to_100_percent(self):
        specs = load_frozen_models(verify_freeze=True)
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        spec = _align_spec_to_synthetic(specs["daily_point"], frame)
        bundle, _, full_df = explain_model_development_folds(spec, ctx, sample_limit=64, seed=42)
        imp = compute_global_importance(bundle)
        grp = compute_group_importance(bundle)
        self.assertAlmostEqual(float(imp["pct_total_importance"].sum()), 100.0, places=6)
        self.assertAlmostEqual(float(grp["pct_total_importance"].sum()), 100.0, places=6)
        self.assertAlmostEqual(float(grp["sum_mean_abs_shap"].sum()), float(imp["mean_abs_shap"].sum()), places=8)
        audit = compute_additivity_and_clipping_audit(bundle, full_df, spec)
        self.assertLess(audit["max_abs_additivity_error"], 1e-3)


class SamplingAndHoldoutSafeguardTests(unittest.TestCase):
    def test_deterministic_bounded_sampling_covers_all_quarters_and_excludes_unlabeled(self):
        frame, base = _synthetic_hourly_weather_frame()
        frame.loc[frame.index[::5], TARGET[HOURLY]] = np.nan
        ctx = build_context(frame, HOURLY, 3, base, {}, verify_published_folds=False)

        s1 = select_quarter_sample_positions(ctx, sample_limit=100, seed=42)
        s2 = select_quarter_sample_positions(ctx, sample_limit=100, seed=42)
        for q in (1, 2, 3, 4):
            np.testing.assert_array_equal(s1[q], s2[q])
            self.assertTrue(np.isfinite(ctx.actual[s1[q]]).all())
        self.assertEqual(sum(len(v) for v in s1.values()), 100)

    def test_2025_holdout_rejected_before_explainer_fit(self):
        holdout = pd.Timestamp("2025-01-01", tz=ZONE)
        frame = pd.DataFrame({
            "issue_time_utc": [(holdout - 2 * HOUR).tz_convert("UTC")],
            START[DAILY]: [holdout - 8 * HOUR],
            END[DAILY]: [holdout + 16 * HOUR],
            TARGET[DAILY]: [350.0],
        })
        with self.assertRaisesRegex(ValueError, "only 2023 and 2024"):
            build_context(frame, DAILY, 3, ["issue_time_utc"], {}, verify_published_folds=False)

    def test_end_to_end_synthetic_smoke_workflow_and_plots(self):
        specs = load_frozen_models(verify_freeze=True)
        frame, base = _synthetic_daily_weather_frame()
        ctx = build_context(frame, DAILY, 3, base, {}, verify_published_folds=False)
        pt_spec = _align_spec_to_synthetic(specs["daily_point"], frame)
        wn_spec = _align_spec_to_synthetic(specs["daily_warning"], frame)

        pt_bundle, pt_fit, pt_full = explain_model_development_folds(pt_spec, ctx, sample_limit=40, seed=42)
        wn_bundle, wn_fit, wn_full = explain_model_development_folds(wn_spec, ctx, sample_limit=40, seed=42)

        pt_imp = compute_global_importance(pt_bundle)
        wn_imp = compute_global_importance(wn_bundle)
        self.assertAlmostEqual(wn_imp["pct_total_importance"].sum(), 100.0)
        grp_pt = compute_group_importance(pt_bundle)
        grp_pt["short_name"] = pt_spec.short_name
        grp_wn = compute_group_importance(wn_bundle)
        grp_wn["short_name"] = wn_spec.short_name
        grp_all = pd.concat([grp_pt, grp_wn], ignore_index=True)

        cases = select_representative_cases(DAILY, pt_full, wn_full, pt_spec.threshold)
        self.assertTrue(len(cases) >= 2)
        case_bundle, case_summary = explain_selected_cases(wn_spec, ctx, wn_fit, cases)
        self.assertEqual(len(case_summary), len(cases))

        with TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            plot_feature_importance_bar(pt_imp, pt_spec, tmp_dir / "imp.png")
            plot_beeswarm(pt_bundle, pt_spec, tmp_dir / "bee.png")
            plot_beeswarm(pt_bundle, pt_spec, tmp_dir / "repeat.png")
            self.assertEqual((tmp_dir / "bee.png").read_bytes(), (tmp_dir / "repeat.png").read_bytes())
            plot_dependence_grid(pt_bundle, pt_imp, pt_spec, tmp_dir / "dep.png")
            plot_group_comparison(grp_all, tmp_dir / "grp.png")
            plot_ridge_coefficients(wn_bundle.ridge_encoded, wn_spec, tmp_dir / "coef.png")
            plot_daily_ridge_vs_xgb_tail(pt_full, wn_full, tmp_dir / "tail.png")
            plot_waterfall(case_bundle, 0, wn_spec, tmp_dir / "wf.png")
            for name in ("imp.png", "bee.png", "dep.png", "grp.png", "coef.png", "tail.png", "wf.png"):
                self.assertTrue((tmp_dir / name).stat().st_size > 1000, f"Empty plot {name}")


if __name__ == "__main__":
    unittest.main()
