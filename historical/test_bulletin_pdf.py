"""Exercise the same PDF library entry point used for the historical extraction."""

import unittest
from pathlib import Path
from bulletins import inspect, D, P


class DocumentTests(unittest.TestCase):
    def test_control_printed_date_and_city(self):
        f = P / "2016-03-02.pdf"
        if not f.exists():
            self.skipTest("requires the archived CPCB control")
        r = inspect(f, "2016-03-02", 334)
        self.assertEqual(r["status"], "national_verified")
        self.assertEqual(r["rows"][0][:3], (1, "Very Poor", 334))

    def test_misdated_download_rejected_even_if_number_matches(self):
        f = D / "pdf/2016-04-01.pdf"
        if not f.exists():
            self.skipTest("requires the archived CPCB document")
        r = inspect(f, "2016-04-01", 269)
        self.assertEqual(r["status"], "review_date")
        self.assertEqual(r["extracted_dates"], ["2016-03-31"])

    def test_incomplete_text_layer_left_for_visual_review(self):
        f = D / "pdf/2023-11-15.pdf"
        if not f.exists():
            self.skipTest("requires the archived CPCB document")
        self.assertEqual(inspect(f, "2023-11-15", 398)["status"], "review_city_row")


if __name__ == "__main__":
    unittest.main()
