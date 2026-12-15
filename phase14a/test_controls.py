"""No Azure account, key, external requests, or historical labels required."""

import json
import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from phase13a import trial
from phase13a.collect import export_window
from phase13a.test_trial import GRID, ISSUE, KEY, TARGET, fixture

from . import audit, check, evaluate, job, snapshot


def example():
    key = {**KEY, "delay": 3, "verified_utc": (ISSUE - timedelta(minutes=15)).isoformat()}
    with patch.object(trial, "now", return_value=ISSUE):
        raw = snapshot.encode(trial.compact(fixture(), key))
    return raw, key


class Controls(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(snapshot, "schemas", return_value=({}, "test")))
        self.raw, self.key = example()
        self.doc = snapshot.project(self.raw, self.key, TARGET)

    def test_freshness_and_projection(self):
        valid = snapshot.displayable
        self.assertFalse(valid(self.doc, ISSUE - timedelta(seconds=1)))
        for when in (ISSUE, GRID.starts[0], GRID.starts[-1]):
            self.assertTrue(valid(self.doc, when))
        self.assertFalse(valid(self.doc, GRID.ends[-1]))
        self.assertEqual(json.loads(self.raw)["expires"], GRID.starts[0].isoformat())
        self.assertEqual(self.doc["pm25"]["stations"]["site_301"], list(range(24)))
        self.assertNotIn("warning", snapshot.encode(self.doc).decode())

    def test_invalid_input_rejected(self):
        for field in ({"target": "2026-12-17"}, {"delay_hours": 6}, {"model_sha256": "bad"}):
            with self.assertRaises(ValueError):
                snapshot.project(snapshot.encode(json.loads(self.raw) | field), self.key, TARGET)
        with self.assertRaises(ValueError):
            snapshot.project(self.raw, self.key | {"stations": []}, TARGET)
        with patch.object(audit, "SOURCE", self.root):
            (self.root / "forecast.v1.json").write_bytes(self.raw)
            (self.root / "verified.json").write_bytes(snapshot.encode(self.key))
            with self.assertRaisesRegex(ValueError, "forecast.v1"):
                audit.original()

    def test_missing_job_changed_or_expired_snapshot(self):
        path = self.root / "inputs"
        path.mkdir()
        status = lambda t: check.status(TARGET, self.root, t)
        self.assertEqual(status(ISSUE - timedelta(hours=1)), "pending")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            status(ISSUE)
        (path / "verified.json").write_bytes(snapshot.encode(self.key))
        self.assertEqual(status(ISSUE), "verified")
        with self.assertRaisesRegex(ValueError, "Missing private"):
            status(ISSUE + timedelta(minutes=5))
        (path / "forecast.v1.json").write_bytes(self.raw)
        out = self.root / "forecast.v2.json"
        out.write_bytes(snapshot.encode(self.doc))
        self.assertEqual(status(GRID.starts[0]), "ready 1 stations")
        with self.assertRaises(ValueError):
            status(GRID.ends[-1])
        out.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            status(GRID.starts[1])

    def test_scoring_measured_pairs_only(self):
        start = GRID.starts[0]
        self.assertEqual(evaluate.score(self.doc, None, {})["pm25"], {"n": 0})
        result = evaluate.score(self.doc, 120, {"site_301": {start: 1, GRID.starts[2]: 0}})
        self.assertAlmostEqual(result["aqi"]["error"], 3.46)
        self.assertEqual(result["pm25"]["n"], 2)
        self.assertEqual(result["pm25"]["mae"], 1.5)
        self.assertEqual(result["pm25"]["bias"], 0.5)
        self.assertEqual(result["expected"], 24)
        self.assertEqual(result["pm25"]["rmse"], 2.5**0.5)
        with self.assertRaises(ValueError):
            evaluate.score(self.doc, None, {"site_103": {start: 1}})

    @patch.object(evaluate, "fetch", side_effect=AssertionError("network"))
    def test_observation_cutoffs(self, fetch):
        body = export_window("site_301", GRID.starts[0], GRID.ends[-1])
        self.assertEqual(body["fromDate"], "2026-12-16 00:00:00")
        self.assertEqual(body["toDate"], "2026-12-17 00:00:00")
        future = datetime.now(UTC) + timedelta(days=1)
        self.assertIsNone(evaluate.evidence(self.root, "a", "u", None, future, bytes, True))
        self.assertIsNone(
            evaluate.evidence(self.root, "a", "u", None, future - timedelta(days=2), bytes, False)
        )
        fetch.assert_not_called()

    def test_outcome_receipts_are_separate_and_tamper_evident(self):
        end = datetime.now(UTC) - timedelta(hours=2)
        with patch.object(evaluate, "fetch", return_value=(b"unit", datetime.now(UTC))) as fetch:
            for _ in range(2):
                self.assertEqual(evaluate.evidence(self.root, "a", "u", None, end, bytes, True), b"unit")
            self.assertEqual(fetch.call_count, 1)
            (self.root / "a").write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                evaluate.evidence(self.root, "a", "u", None, end, bytes, True)

    @patch.dict(os.environ, {"ENABLE_COLLECTION": "disabled"})
    @patch("sys.argv", ["job"])
    def test_default_off(self):
        with self.assertRaisesRegex(SystemExit, "disabled"):
            job.main()

    def test_checkpoint_roundtrip_and_path_traversal(self):
        store = Mock()
        memory = {}

        def upload(name, payload, *, overwrite):
            self.assertFalse(overwrite)
            self.assertNotIn(name, memory)
            memory[name] = payload

        store.upload_blob.side_effect = upload
        data = {"directory.pdf": b"file", "directory.pdf.json": b"receipt", "verified.json": b"marker"}
        for name, content in data.items():
            (self.root / name).write_bytes(content)
        (self.root / ".env").write_bytes(b"exclude")
        cloud = job.Checkpoints(store, TARGET)
        cloud.sync(self.root)
        cloud.sync(self.root)
        self.assertEqual(len(memory), 2)
        self.assertTrue(list(memory)[-1].endswith("verified.json"))
        store.list_blobs.return_value = [SimpleNamespace(name=k) for k in memory]
        store.download_blob.side_effect = lambda k: Mock(readall=lambda: memory[k])
        dest = self.root / "new"
        restored = job.Checkpoints(store, TARGET)
        restored.restore(dest)
        self.assertEqual({p.name: p.read_bytes() for p in dest.iterdir()}, data)
        restored.sync(dest)
        store.list_blobs.return_value = [SimpleNamespace(name=cloud.prefix + "../bad")]
        with self.assertRaises(ValueError):
            restored.restore(dest)
        with self.assertRaises(ValueError):
            snapshot.once(dest / "directory.pdf", b"different")
