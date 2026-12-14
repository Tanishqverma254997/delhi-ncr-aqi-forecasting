from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from phase6a.contracts import schedule_for
from .operations import HOUR, normalize, run_issue, timestamp


class Operations(unittest.TestCase):
    def setUp(self):
        self.day = date(2024, 3, 1)
        schedule = schedule_for("hourly_pm25", self.day)
        self.issue = schedule.issue
        self.db = Path(self.enterContext(TemporaryDirectory())) / "issues.db"
        self.record = dict(station="site_301", valid=(self.issue - 3 * HOUR).isoformat(),
                           received=self.issue.isoformat(), values={"pm25": 60})
        self.weather = [dict(station="site_301", valid=start.isoformat(), received=self.issue.isoformat(),
                             init=self.issue.replace(hour=6, minute=0).isoformat(), values={"wind": 2})
                        for start in schedule.starts]
        self.poll = Mock(return_value=[self.record, self.record])
        self.wx = Mock(return_value=self.weather)

    def execute(self, forecast=None):
        return run_issue(self.db, self.day, 3, ["site_301"], self.poll, self.wx, forecast=forecast)

    def test_cutoffs_duplicates_and_quality(self):
        for change in (dict(received=(self.issue + HOUR).isoformat()), dict(values={"pm25": -1}),
                       dict(values={"pm25": float("nan")}), dict(values={"pm25": 61}),
                       dict(valid=(self.issue - HOUR).isoformat()), dict(station="missing")):
            with self.assertRaises(ValueError):
                normalize([self.record, self.record | change], "pollution", self.issue, 3, ["site_301"])
        with self.assertRaises(ValueError):
            timestamp("2024-04-01T01:00:00")

    def test_missing_weather_and_late_init(self):
        self.wx.return_value = self.weather[:-1]
        with self.assertRaisesRegex(ValueError, "coverage"):
            self.execute()
        self.wx.return_value = [self.weather[0] | dict(init=self.issue.isoformat())]
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.execute()

    @patch("phase10.operations.time.sleep")
    def test_retry_and_resume(self, sleep):
        self.poll.side_effect = [TimeoutError(), [self.record]]
        with self.assertRaises(RuntimeError):
            self.execute(Mock(side_effect=RuntimeError))
        result = self.execute(lambda data: {"test_rows": len(data["pollution"])})
        self.assertEqual(result["result"]["test_rows"], 1)
        self.assertEqual(self.execute(), result)
        sleep.assert_called_once_with(1)
        self.assertEqual(self.poll.call_count, 2)
        self.wx.assert_called_once_with(self.issue, timeout=15)

    def test_concurrent_checkpoint(self):
        callback = Mock(return_value={"test": True})
        with ThreadPoolExecutor(2) as pool:
            first, second = list(pool.map(self.execute, [callback, callback]))
        self.assertEqual(first, second)
        callback.assert_called_once()
        self.poll.assert_called_once()
