"""Synthetic coverage, forecast clock, physics and scoring regression checks."""

from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa

from phase3a.sources import HOUR
from phase4.design import DAILY, HOURLY
from .build import reconciliation
from .evaluate import RESULTS, summarize, variants
from .features import columns, integrate, partition, values

ISSUE = pd.Timestamp("2024-02-28 16:30", tz="UTC")


def trajectory():
    blocks = []
    for name, offset, count, site in (("bulletin_elapsed", -6, 6, "Delhi_reference"),
                                      ("bulletin_future", 0, 18, "Delhi_reference"),
                                      ("pm", 2, 24, "site_test")):
        blocks.append(pd.DataFrame(dict(
            window=name, point=site, start_utc=pd.date_range(ISSUE + offset * HOUR, periods=count, freq="h"),
            TMP_L103_2=283.15 + np.arange(count), R_H_L103_2=67., U_GRD_L103_10=-3.,
            V_GRD_L103_10=4., HPBL_L1=200., PRES_L1=100000., HGT_L100_925=700.,
            HGT_L100_850=1500., TMP_L100_925=290., TMP_L100_850=294., precip_mm=0.5,
        )))
    return pd.concat(blocks, ignore_index=True)


class WeatherTests(TestCase):
    def test_aligned_forecasts_preserve_units_rain_and_direction(self):
        daily, pm = partition(trajectory().sample(frac=1, random_state=3), ISSUE, {"site_test"})
        self.assertEqual((daily["wx_elapsed_rain_mm"], daily["wx_future_rain_mm"]), (3., 9.))
        self.assertAlmostEqual(daily["wx_future_temperature_c"], 18.5)
        self.assertEqual(set(pm.wx_ventilation_m2s), {1000.})
        self.assertEqual(set(pm.wx_gradient_k_km), {5.})
        self.assertEqual(set(pm.wx_u10_ms), {-3.})
        self.assertEqual(set(pm.wx_rh_pct), {67.})
        self.assertEqual(pm.interval_start_ist.min().isoformat(), "2024-02-29T00:00:00+05:30")
        self.assertEqual(pm.interval_start_ist.max().hour, 23)

    def test_terrain_geometry_and_unphysical_depth(self):
        raw = trajectory().iloc[:3].copy()
        raw.loc[0, "PRES_L1"] = 90000
        raw.loc[1, "HGT_L100_925"] = 1500
        raw.loc[2, "HPBL_L1"] = -1
        calculated = values(raw)
        self.assertTrue(calculated.gradient_k_km.iloc[:2].isna().all())
        self.assertTrue(np.isnan(calculated.ventilation_m2s.iloc[2]))
        self.assertEqual(calculated.gradient_k_km.iloc[2], 5.)
        raw.loc[0, "precip_mm"] = -1
        with self.assertRaisesRegex(ValueError, "rainfall"):
            values(raw)

    def test_wrong_issue_and_shifted_or_duplicate_intervals_fail(self):
        with self.assertRaisesRegex(ValueError, "issuance"):
            partition(trajectory(), ISSUE + HOUR, {"site_test"})
        for index in (0, 6, 24):
            raw = trajectory()
            raw.loc[index, "start_utc"] += HOUR
            with self.subTest(index=index), self.assertRaises(ValueError):
                partition(raw, ISSUE, {"site_test"})

    def test_missing_coordinates_keep_row_and_label_without_substitution(self):
        _, wx = partition(trajectory(), ISSUE, {"site_test"})
        first = wx.iloc[[0]][["issue_time_utc", "station_id", "interval_start_ist"]]
        frame = pd.concat([first, first.assign(station_id="unknown")], ignore_index=True)
        frame = frame.assign(latitude=[28., np.nan], longitude=[77., np.nan], target_pm25=[5., 6.])
        joined = integrate(frame, wx, HOURLY)
        self.assertEqual(joined.weather_point_missing.tolist(), [False, True])
        self.assertTrue(joined.loc[1, columns(HOURLY)].isna().all())
        self.assertEqual(joined.target_pm25.tolist(), [5., 6.])
        with self.assertRaisesRegex(ValueError, "membership"):
            integrate(frame, wx.iloc[1:], HOURLY)

    def test_reconciliation_checks_status_values_and_development_read(self):
        dates = ["2023-01-01", "2024-01-01"]
        coverage = dict(national_overlap=1, targets={d: dict(national_verified=i == 0) for i, d in enumerate(dates)})
        daily = pd.DataFrame(dict(bulletin_date_ist=dates, target_national_aqi=[50, 60]))
        labels = pa.table(dict(date_ist=dates, national_aqi=[50, 60],
                               verification_status=["national_verified", "national_verified_visual"]))
        manifest = dict(source_sha256={"data/experimental/bulletin_aqi_v1/delhi_daily.parquet": "sha"})
        with (patch("phase3b.build.release", return_value=(None, manifest)),
              patch("phase3b.build.checked"), patch("phase3b.build.pq.read_table", return_value=labels) as read):
            self.assertEqual(reconciliation(daily, coverage)["visual_dates"], dates[1:])
            self.assertEqual(read.call_args.kwargs["filters"],
                             [("date_ist", ">=", "2023-01-01"), ("date_ist", "<", "2025-01-01")])
            daily.loc[1, "target_national_aqi"] = 61
            with self.assertRaises(AssertionError):
                reconciliation(daily, coverage)

    def test_ablation_removes_derived_wind_and_preserves_base(self):
        variants_by_name = {key: fields for key, fields, _ in variants(DAILY, ["aqi_lag_2d"])}
        for key in ("without_wind", "without_mixing"):
            self.assertFalse(any("ventilation" in col for col in variants_by_name[key]))
        for fields in variants_by_name.values():
            self.assertIn("aqi_lag_2d", fields)
            self.assertNotIn("issue_time_utc", fields)

    def test_matched_scores_include_unlabeled_rows_only_in_coverage(self):
        issues = pd.date_range(ISSUE, periods=4, freq="D")
        rows = pd.DataFrame(dict(issue=issues, start=issues - 6 * HOUR, actual=[450, 400, 420, np.nan],
                                 station="Delhi", season="winter"))
        preds = pd.DataFrame({("baseline", "ridge"): [410, 420, 350, 300], ("weather", "ridge"): [450]*4})
        scores = summarize(DAILY, rows, preds)
        row = scores.iloc[0]
        self.assertEqual((row.tp, row.fp, row.fn, row.scored, row.predicted), (1, 1, 1, 3, 4))
        self.assertEqual((row.recall, row.precision, row.f1, row.label_coverage), (.5, .5, .5, .75))
        preds.iloc[3, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "prediction"):
            summarize(DAILY, rows, preds)

    def test_published_daily_baselines_reproduce_previous_matched_scores(self):
        from phase5b.evaluate import RESULTS as old_results

        previous = pd.read_csv(old_results / "development_metrics.csv")
        previous = previous.loc[previous["product"].eq(DAILY) & previous.delay_hours.eq(3)
                                & previous.quarter.eq("all")].set_index("model")
        current = pd.read_csv(RESULTS / "development_metrics.csv")
        baseline = current.loc[current["product"].eq(DAILY) & current.features.eq("baseline")
                               & current.breakdown.eq("overall")].set_index("model")
        for new, old in (("ridge", "ridge_constrained"), ("xgboost", "xgboost_raw"),
                         ("weighted_xgboost", "xgboost_weighted")):
            np.testing.assert_allclose(baseline.loc[new, "mae"], previous.loc[old, "overall_mae"], atol=1e-6)
            for metric in ("scored", "tp", "fp", "fn", "tn"):
                self.assertEqual(baseline.loc[new, metric], previous.loc[old, metric])

    def test_published_scoring_populations_match_across_models_and_seasons(self):
        scores = pd.read_csv(RESULTS / "development_metrics.csv")
        self.assertEqual(len(scores), 2 * 10 * 9)
        self.assertFalse(scores.duplicated(["product", "model", "features", "breakdown", "group"]).any())
        for _, group in scores.groupby(["product", "breakdown", "group"]):
            for field in ("scheduled", "scored", "predicted"):
                self.assertEqual(group[field].nunique(), 1)
        counts = ["scored", "scheduled", "predicted", "tp", "fp", "fn", "tn"]
        for _, group in scores.groupby(["product", "model", "features"]):
            overall = group.loc[group.breakdown.eq("overall"), counts].iloc[0]
            for kind in ("quarter", "season"):
                pd.testing.assert_series_equal(group.loc[group.breakdown.eq(kind), counts].sum(),
                                               overall, check_names=False)
            self.assertEqual(overall.scored, overall[["tp", "fp", "fn", "tn"]].sum())
            self.assertEqual(overall.scheduled, overall.predicted)
