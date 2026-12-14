"""Release-specific regression tests; none use the production database or prospective data."""

import tempfile
import unittest
from pathlib import Path
import pandas as pd
from audit_cache import read_json
from labels import VISUAL, row, NATIONAL
from release import pm_mask, publish, checked, ZONE, SPECIES
from phase2.build import aggregate
from phase2.common import digest
from station_sources import days


class HistoricalTests(unittest.TestCase):
    def test_disputed_quarter_keeps_raw_and_other_species(self):
        times = pd.date_range("2018-01-15", periods=4, freq="15min", tz=ZONE)
        q = pd.DataFrame(
            {**{k: [5.0, 5.0, 5.0, 5000.0] for k in SPECIES}, "start_ist": times}
        )
        review = {"months": [{"conflicts": [{"start_ist": times[-1].isoformat()}]}]}
        clean = pm_mask(q, review)
        h, _ = aggregate(clean)
        self.assertEqual(q.pm25.iloc[-1], 5000.0)
        self.assertEqual(h.pm25_n.iloc[0], 3)
        self.assertEqual(h.pm25.iloc[0], 5.0)
        self.assertEqual(h.pm10.iloc[0], 1253.75)
        self.assertTrue(h.pm10_review.iloc[0])

    def test_missing_date_cannot_inherit_number(self):
        day = "2016-04-01"
        c = dict(
            date=day,
            candidate=269,
            url=NATIONAL + "20160401.pdf",
            sha256="x",
            revision_marker=False,
            status="review_date",
            extracted_dates=["2016-03-31"],
            past_24h=True,
            cutoff_16_ist=True,
        )
        self.assertIsNone(row(day, 269, c)["national_aqi"])
        c.update(status="national_verified", rows=[(1, "Poor", 269, "")])
        with self.assertRaises(ValueError):
            row(day, 269, c)

    def test_verified_row_needs_window_and_revision_review(self):
        day = "2020-01-01"
        c = dict(
            date=day,
            candidate=100,
            url=NATIONAL + "20200101.pdf",
            sha256="x",
            revision_marker=False,
            status="national_verified",
            extracted_dates=[day],
            past_24h=True,
            cutoff_16_ist=True,
            rows=[(1, "Satisfactory", 100, "")],
        )
        self.assertEqual(row(day, 100, c)["national_aqi"], 100)
        for change in (
            {"past_24h": False},
            {"revision_marker": True},
            {"rows": c["rows"] * 2},
        ):
            with self.assertRaises(ValueError):
                row(day, 100, {**c, **change})

    def test_visual_review_is_bound_to_document(self):
        day = "2023-11-15"
        sha, _, value, _, _, _ = VISUAL[day]
        c = dict(
            date=day,
            candidate=value,
            url=NATIONAL + "20231115.pdf",
            sha256=sha,
            revision_marker=False,
            status="review_city_row",
            extracted_dates=[day],
            past_24h=True,
            cutoff_16_ist=True,
        )
        self.assertEqual(row(day, value, c)["published_category"], "Very Poor")
        with self.assertRaises(ValueError):
            row(day, value, {**c, "sha256": "different"})

    def test_regional_only_never_becomes_national(self):
        r = row(
            "2025-01-01",
            None,
            gap={"regional_aqi": 328, "status": "regional only", "hash": "x"},
        )
        self.assertIsNone(r["national_aqi"])
        self.assertEqual(r["regional_aqi"], 328)
        self.assertIsNone(r["document_sha256"])

    def test_quartile_dates_keep_frozen_tie_break(self):
        idx = pd.date_range("2018-01-01", periods=96 * 5, freq="15min", tz="UTC")
        self.assertEqual(days(pd.Series(1.0, index=idx)), ["2018-01-02", "2018-01-04"])
        self.assertEqual(days(pd.Series(1.0, index=idx[:96])), [])

    def test_immutable_publish_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            stage.mkdir()
            f = stage / "output"
            f.write_text("first")
            m = {"files": {"output": digest(f)}}
            publish(stage, root / "v", m)
            publish(None, root / "v", m)
            with self.assertRaises(ValueError):
                publish(None, root / "v", {"files": {}})
            (root / "v/output").write_text("modified")
            with self.assertRaises(ValueError):
                publish(None, root / "v", m)


if __name__ == "__main__":
    unittest.main()
