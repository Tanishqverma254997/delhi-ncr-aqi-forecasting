"""Check the actual February receipts and date-boundary conventions offline."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest

ROOT = Path("data/experimental/weather_census_v1/historical-2021-02-26-2021-02-27")
IST = timezone(timedelta(hours=5,minutes=30))

class HistoricalWindows(unittest.TestCase):
    def test_cached_windows(self):
        for issue in ("2021-02-26","2021-02-27"):
            path = ROOT / (issue+"-windows.json")
            if not path.exists():
                self.skipTest("local historical acquisition cache required")
            report = json.loads(path.read_text())
            self.assertIsNone(report["receipt"])
            self.assertEqual(report["archive"],"L")
            self.assertEqual(len(report["hashes"]),4)
            evening = datetime.fromisoformat(issue).replace(hour=22,tzinfo=IST)
            for windows in report["points"].values():
                for name, start, count in (("bulletin_elapsed",evening-timedelta(hours=6),6),
                                           ("bulletin_future",evening,18),
                                           ("pm",evening+timedelta(hours=2),24)):
                    rows=windows[name]
                    self.assertEqual(len(rows),count)
                    for i,row in enumerate(rows):
                        self.assertEqual(datetime.fromisoformat(row["start_utc"].replace("Z","+00:00")),
                                         start+timedelta(hours=i))
                        self.assertGreaterEqual(row["precip_mm"],0)
                        self.assertIn("DPT_L1032",row)
                        self.assertIn("SPF_H_L1032",row)
