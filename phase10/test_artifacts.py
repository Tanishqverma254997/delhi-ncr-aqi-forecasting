"""Synthetic fixtures exercise the full frozen schemas without reading archives."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from phase4.design import DAILY, HOURLY, TARGET
from phase9.config import load_frozen_models
from phase9.integrity import digest
from .artifacts import Predictor, load_release, write_json
from .train import publish


def fixtures():
    frames = {}
    rng = np.random.default_rng(42)
    for spec in load_frozen_models().values():
        if spec.slot != "point":
            continue
        frame = pd.DataFrame(rng.normal(size=(96, len(spec.features))), columns=spec.features)
        if spec.product == HOURLY:
            frame["station_id"] = ["site_301", "site_302"] * 48
            frame["lead_hours"] = list(range(2, 26)) * 4
        prefix = "bulletin_" if spec.product == DAILY else ""
        frame[prefix + "day_of_week"] = (np.arange(96) % 7).astype("uint8")
        frame[prefix + "season"] = ["summer", "winter"] * 48
        frame.loc[::3, "pm25_at_cutoff"] = np.nan
        frame[TARGET[spec.product]] = np.arange(96) * 5.
        frames[spec.product] = frame
    return frames


class Artifacts(unittest.TestCase):
    def test_all_eight_roundtrips(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "synthetic-test-all"
            frames = fixtures()
            sha = publish(dest, synthetic_frames=frames)
            manifest, models = load_release(dest, sha, synthetic_test=True)
            self.assertEqual(len(models), 8)
            for predictor in models.values():
                batch = frames[predictor.spec.product][list(predictor.spec.features)]
                self.assertEqual(predictor.predict(batch).shape, (96,))
                with self.assertRaises(ValueError):
                    predictor.predict(batch.iloc[:, ::-1])
            with self.assertRaises(ValueError):
                load_release(dest, sha)
            with self.assertRaisesRegex(ValueError, "Checksum"):
                load_release(dest, "0"*64, synthetic_test=True)
            with self.assertRaises(FileExistsError):
                publish(dest, synthetic_frames=frames)
            receipt = dest / "manifest.json"
            for obj, field, changed in [(manifest["runtime"], "python", "0.0"),
                                        (manifest["models"]["daily_warning_6h"], "threshold", 399)]:
                before = obj[field]
                obj[field] = changed
                write_json(receipt, manifest)
                with self.assertRaisesRegex(ValueError, "Incompatible"):
                    load_release(dest, digest(receipt), synthetic_test=True)
                obj[field] = before
            write_json(receipt, manifest)
            (dest / "daily_point_3h.ubj").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                load_release(dest, sha, synthetic_test=True)

    def test_failure_keeps_destination_absent(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "synthetic-test-bad"
            with patch("phase10.train.save_model", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    publish(dest, synthetic_frames=fixtures())
            self.assertFalse(dest.exists())
            with self.assertRaisesRegex(ValueError, "Synthetic"):
                publish(Path(tmp) / "real", synthetic_frames=fixtures())

    def test_incompatible_metadata_even_with_new_checksums(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "synthetic-test-incompatible"
            publish(dest, synthetic_frames=fixtures())
            receipt = dest / "manifest.json"
            original = receipt.read_bytes()
            for case, error in [("missing", "inventory"), ("version", "version"),
                                ("levels", "category mapping"), ("dtype", "category mapping"),
                                ("scale", "Ridge state")]:
                with self.subTest(case=case):
                    manifest = json.loads(original)
                    entry = manifest["models"]["daily_point_3h"]
                    if case == "missing":
                        del manifest["models"]["hourly_warning_6h"]
                    elif case == "version":
                        del manifest["version"]
                    elif case == "levels":
                        entry["categories"]["bulletin_season"][0] = "unexpected"
                    elif case == "dtype":
                        entry["category_dtypes"]["bulletin_day_of_week"] = "int64"
                    else:
                        path = dest / "daily_warning_3h.json"
                        state = json.loads(path.read_bytes())
                        state["scale"][0] = 0
                        write_json(path, state)
                        manifest["models"]["daily_warning_3h"]["sha256"] = digest(path)
                    write_json(receipt, manifest)
                    with self.assertRaisesRegex(ValueError, error):
                        load_release(dest, digest(receipt), synthetic_test=True)

    def test_roundtrip_rejects_one_changed_prediction_outside_old_sample(self):
        frames = fixtures()
        frames[DAILY] = pd.concat([frames[DAILY]] * 4, ignore_index=True)
        predict = Predictor.predict

        def changed(predictor, frame):
            result = predict(predictor, frame)
            if predictor.spec.model_key == "daily_point":
                result[frame.index == 2] += 1
            return result

        with TemporaryDirectory() as tmp, patch.object(Predictor, "predict", changed):
            dest = Path(tmp) / "synthetic-test-drift"
            with self.assertRaises(AssertionError):
                publish(dest, synthetic_frames=frames)
            self.assertFalse(dest.exists())

    def test_missing_provenance(self):
        with TemporaryDirectory() as tmp, patch("phase10.train.preflight", side_effect=FileNotFoundError):
            dest = Path(tmp) / "v1"
            with self.assertRaises(FileNotFoundError):
                publish(dest)
            self.assertFalse(dest.exists())
