import json
from pathlib import Path
import unittest
from unittest.mock import patch
from range_cycles import get_cycles

ROOT=Path("data/experimental/weather_census_v1/historical-2021-02-26-2021-02-27")

class RangeRecovery(unittest.TestCase):
    def test_reuses_cached_ranges_without_network(self):
        record=ROOT/"screen.json"
        if not record.exists():
            self.skipTest("local acquisition cache required")
        job=json.loads(record.read_text())
        rows=job["inventory"]
        self.assertEqual(len(rows),65)
        self.assertEqual(len(set(x["web_path"] for x in rows)),1)
        with patch("requests.Session.get",side_effect=AssertionError("unexpected download")):
            hashes=get_cycles(rows[0]["web_path"],rows,ROOT,"screen")
        self.assertEqual(hashes,job["downloads"])
