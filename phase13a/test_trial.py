"""Hermetic orchestration tests. All fixture rows and clocks stay in temporary storage."""

import json
import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from phase4.design import HOURLY
from phase6a.contracts import schedule_for

from . import trial

TARGET = date(2026, 12, 16)
GRID = schedule_for(HOURLY, TARGET)
ISSUE = GRID.issue
KEY = {"target": str(TARGET), "stations": ["site_301"], "release": "test", "issue": ISSUE.isoformat()}


def fixture():
    return {
        "status": "completed",
        "issue": KEY["issue"],
        "result": {
            "status": "private_experiment",
            "target": str(TARGET),
            "delay": 3,
            "manifest_sha256": "test",
            "issue": KEY["issue"],
            "latest_receipt": (ISSUE - timedelta(minutes=15)).isoformat(),
            "daily_aqi": 123.456,
            "warning": "excluded",
            "hourly_pm25_ug_m3": [
                {"station": "site_301", "start_ist": t.isoformat(), "value": i}
                for i, t in enumerate(GRID.starts)
            ],
        },
    }


class Trial(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.clock = self.enterContext(patch.object(trial, "now", return_value=ISSUE))
        self.folder = self.root / str(TARGET)
        self.folder.mkdir()

    def test_snapshot_shape_and_allowlist(self):
        doc = trial.compact(fixture(), KEY)
        self.assertEqual(doc["aqi"]["value"], 123.46)
        self.assertEqual(doc["pm25"]["stations"]["site_301"], list(range(24)))
        self.assertEqual(doc["schema"], "delhi-forecast/1")
        self.assertNotIn("warning", json.dumps(doc))
        self.assertEqual(doc["expires"], GRID.starts[0].isoformat())

    def test_reject_invalid_snapshot(self):
        for change in (
            {"daily_aqi": float("nan")},
            {"daily_aqi": 501},
            {"delay": 6},
            {"target": "2026-12-17"},
            {"latest_receipt": ISSUE.isoformat()},
            {"manifest_sha256": "unknown"},
            {"hourly_pm25_ug_m3": []},
        ):
            report = fixture()
            report["result"].update(change)
            with self.assertRaises(ValueError):
                trial.compact(report, KEY)
        for change in ({"value": -1}, {"value": float("inf")}, {"start_ist": GRID.starts[1].isoformat()}):
            report = fixture()
            report["result"]["hourly_pm25_ug_m3"][0].update(change)
            with self.assertRaises(ValueError):
                trial.compact(report, KEY)
        for wrong_time in (ISSUE - timedelta(seconds=1), GRID.starts[0]):
            self.clock.return_value = wrong_time
            with self.assertRaises(ValueError):
                trial.compact(fixture(), KEY)

    def test_lock_release_on_crash(self):
        with self.assertRaises(RuntimeError), trial.exclusive(self.folder):
            with self.assertRaises(sqlite3.OperationalError), trial.exclusive(self.folder):
                self.fail("Concurrent lock")
            raise RuntimeError("crash")
        with trial.exclusive(self.folder):
            self.assertFalse((self.folder / "forecast.v1.json").exists())

    @patch.object(trial, "Collector")
    def test_missed_deadline_never_fetches(self, collector):
        with self.assertRaisesRegex(ValueError, "pre-issue"):
            trial.prepare(self.folder, TARGET, {}, "test")
        collector.assert_not_called()
        path = self.folder / "forecast.v1.json"
        with self.assertRaises(ValueError):
            trial.atomic(path, {}, ISSUE)
        self.assertFalse(path.exists())

    @patch.object(trial, "Collector")
    @patch.object(trial, "verified")
    def test_restart_and_input_change(self, verified, collector):
        data = Mock(receipts={"weather": ISSUE - timedelta(minutes=15)})
        self.clock.return_value = ISSUE - timedelta(minutes=10)
        verified.return_value = data, KEY
        trial.prepare(self.folder, TARGET, {}, "test")
        self.clock.return_value = ISSUE
        self.assertEqual(trial.prepare(self.folder, TARGET, {}, "test"), (data, KEY))
        self.assertEqual(collector.call_count, 1)
        verified.return_value = data, KEY | {"release": "changed"}
        with self.assertRaisesRegex(ValueError, "Checkpoint"):
            trial.prepare(self.folder, TARGET, {}, "test")

    @patch.object(trial, "Collector")
    def test_http_throttle_stops_and_no_verification(self, collector):
        self.clock.return_value = ISSUE - timedelta(minutes=10)
        collector.return_value.collect.side_effect = ValueError("HTTP 429")
        with self.assertRaisesRegex(ValueError, "429"):
            trial.prepare(self.folder, TARGET, {}, "test")
        self.assertFalse((self.folder / "verified.json").exists())
        self.assertEqual(collector.return_value.collect.call_count, 1)

    @patch.object(trial, "schemas", return_value=({}, "test"))
    @patch.object(trial, "check")
    @patch.object(trial, "prepare")
    def test_private_write_recovery_and_duplicate(self, prepare, check, schemas):
        data = Mock()
        data.batch.side_effect = [RuntimeError("interrupted"), fixture(), fixture()]
        prepare.return_value = data, KEY
        with patch.object(trial, "BASE", self.root):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                trial.run(TARGET)
            self.assertFalse((self.folder / "forecast.v1.json").exists())
            dest = trial.run(TARGET)
            with patch.object(trial, "atomic") as write:
                self.assertEqual(trial.run(TARGET), dest)
                write.assert_not_called()
            self.assertEqual(json.loads(dest.read_bytes()), trial.compact(fixture(), KEY))
            self.clock.return_value = GRID.starts[0]
            with self.assertRaises(ValueError):
                trial.run(TARGET)
