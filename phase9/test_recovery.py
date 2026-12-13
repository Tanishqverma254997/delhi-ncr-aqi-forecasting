import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from phase4.design import DAILY, HOURLY
from phase7.data import build_context
from phase7.test_phase7 import _synthetic_daily_weather_frame, _synthetic_hourly_weather_frame
from .test_phase9 import _align_spec_to_synthetic
from . import run
from .config import load_frozen_models
from .explainers import _build_meta_rows, _numeric_and_display_arrays, select_quarter_sample_positions
from .integrity import verify
from .validation import check_explained_predictions, require_aligned, check_parity, validated_training


class RecoveryTests(unittest.TestCase):
    def test_reserved_output(self):
        for options in (dict(smoke=True), dict(include_delay_sensitivity=False)):
            with self.assertRaisesRegex(ValueError, "canonical"):
                run.run_phase9(output_dir=run.RESULTS_DIR, **options)

    def test_interrupted_and_incomplete_runs(self):
        with TemporaryDirectory() as tmp, patch.object(run, "preflight", return_value=verify()):
            dest = Path(tmp) / "test"
            with patch.object(run, "_generate", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    run.run_phase9(output_dir=dest)
            with patch.object(run, "_generate", return_value={}):
                with self.assertRaisesRegex(ValueError, "Incomplete"):
                    run.run_phase9(output_dir=dest)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_categorical_display(self):
        x = pd.DataFrame({"season": ["winter", "summer"]})
        color, display = _numeric_and_display_arrays(x, ("season",))
        self.assertTrue(np.isnan(color).all())
        self.assertEqual(display[:, 0].tolist(), ["winter", "summer"])

    def test_paired_identity_and_bulletin(self):
        frame, base = _synthetic_daily_weather_frame()
        samples = []
        for d in (3, 6):
            ctx = build_context(frame, DAILY, d, base, {}, verify_published_folds=False)
            chosen = select_quarter_sample_positions(ctx, 32)
            samples.append(_build_meta_rows(ctx, chosen[1], 1))
        a, b = samples
        require_aligned(a, b)
        self.assertEqual(a.target_date_ist.iloc[0], str((pd.Timestamp(a.target_start_ist.iloc[0])
                                                        + pd.Timedelta(days=1)).date()))
        for bad in (b.iloc[::-1], b.iloc[:-1], b.assign(actual=0)):
            with self.assertRaises(ValueError):
                require_aligned(a, bad)

    def test_reject_wrong_reference_scores(self):
        spec = load_frozen_models()["hourly_point"]
        with self.assertRaisesRegex(ValueError, "parity"):
            check_parity(spec, 3, pd.DataFrame({"actual": [2], "clipped_prediction": [3]}))

    def test_explanation_matches_original_forecast_by_position(self):
        predictions = pd.DataFrame(dict(
            frame_pos=[17, 4], issue_utc=["a", "b"], station_id=["Delhi"] * 2,
            target_start_ist=["c", "d"], horizon=[18, 18], quarter=[1, 1], actual=[400, 480],
            raw_prediction=[390, 520], clipped_prediction=[390, 500],
        ))
        bundle = SimpleNamespace(meta=predictions.iloc[[1]], actual=np.array([480]),
                                 raw_predictions=np.array([520]), clipped_predictions=np.array([500]))
        check_explained_predictions(bundle, predictions)
        for column, changed in (("raw_prediction", 521), ("clipped_prediction", 499),
                                ("station_id", "other"), ("actual", 481), ("frame_pos", 5)):
            bad = predictions.copy()
            bad.loc[1, column] = changed
            with self.subTest(column=column), self.assertRaisesRegex(ValueError, "full-fold"):
                check_explained_predictions(bundle, bad)

    def test_source_and_population(self):
        frame, _ = _synthetic_daily_weather_frame()
        frozen = verify()
        for sources in ({}, frozen["products"][DAILY]["sources"]["3"]):
            with patch("phase9.validation.load_development_weather_frame", return_value=(frame.iloc[1:], [], sources)):
                with self.assertRaisesRegex(ValueError, "population|provenance"):
                    validated_training(DAILY, 3, frozen)

    def test_unsigned_weekday_labels(self):
        frame = pd.DataFrame({"day_of_week": np.array([0, 6], dtype="uint8")})
        color, labels = _numeric_and_display_arrays(frame, ("day_of_week",))
        self.assertTrue(np.isnan(color).all())
        self.assertEqual(labels.ravel().tolist(), ["Mon", "Sun"])

    def test_synthetic_four_model_smoke_is_ineligible_for_publication(self):
        frozen = verify()
        frames = {DAILY: _synthetic_daily_weather_frame(), HOURLY: _synthetic_hourly_weather_frame()}
        specs = {k: _align_spec_to_synthetic(v, frames[v.product][0])
                 for k, v in load_frozen_models().items()}

        def context(product, delay):
            frame, base = frames[product]
            return build_context(frame, product, delay, base, frozen["products"][product]["sources"][str(delay)],
                                 verify_published_folds=False)

        with (TemporaryDirectory() as tmp, patch.object(run, "preflight", return_value=frozen),
              patch.object(run, "validated_training"), patch.object(run, "load_frozen_models", return_value=specs),
              patch.object(run, "prepare_context", side_effect=context),
              patch.object(run, "check_parity", return_value={"delay_hours": 3}) as parity):
            dest = Path(tmp) / "synthetic-smoke"
            run.run_phase9(output_dir=dest, smoke=True)
            self.assertEqual(parity.call_count, 4)
            self.assertEqual(len(pd.read_csv(dest / "tables/prediction_parity.csv")), 4)
            receipt = json.loads((dest / "manifest.json").read_bytes())
            self.assertEqual(receipt["kind"], "smoke")
            self.assertFalse(receipt["complete"])
            for key in specs:
                self.assertIn(f"figures/beeswarm_{key}.png", receipt["files"])
            with self.assertRaises(FileExistsError):
                run.run_phase9(output_dir=dest)
