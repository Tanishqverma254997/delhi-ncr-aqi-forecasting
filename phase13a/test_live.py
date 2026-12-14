"""Offline checks. Set PHASE13A_SNAPSHOT for tests of a real local collection."""

import json
import os
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from phase4.design import DAILY, HOURLY
from phase6a.contracts import schedule_for
from phase10.operations import normalize

from .batch import Inputs
from .collect import (
    BASE,
    COORDS,
    DIRECTORY,
    HOUR,
    NAMES,
    OGD,
    Collector,
    export,
    gfs_url,
    read,
)
from .cpcb import station_matches, workbook
from .features import calendar, schemas
from .weather import decode, increments

TARGET = date(2026, 12, 15)
ISSUE = schedule_for(DAILY, TARGET).issue


class Controls(unittest.TestCase):
    def test_union_of_full_lag_grids(self):
        request = export(ISSUE, "site_301")
        self.assertEqual(request["fromDate"], "2026-12-07 15:00:00")
        self.assertEqual(request["toDate"], "2026-12-14 19:00:00")
        self.assertEqual(request["avgPeriod"], "15M")
        self.assertIn("gfs.20261214%2F06%2Fatmos", gfs_url(ISSUE, 39))

    def test_notice_eligibility_calendar_horizon(self):
        before = calendar(date(2026, 12, 14))[1]
        self.assertFalse(before.public_holiday.any())
        daily, hourly = calendar(TARGET)
        self.assertEqual(daily.public_holiday_hours.iloc[0], 8)
        self.assertEqual(daily.bulletin_days_from_diwali.iloc[0], 37)
        self.assertEqual(daily.rush_pm_hours.iloc[0], 0)
        self.assertEqual(list(hourly.lead_hours), list(range(2, 26)))
        with self.assertRaises(ValueError):
            calendar(date(2028, 1, 1))

    def test_calendar_2027(self):
        daily, hours = calendar(date(2027, 1, 1))
        self.assertEqual(hours.days_from_diwali.iloc[0], -301)
        self.assertEqual(daily.public_holiday_hours.iloc[0], 0)
        festival, hours = calendar(date(2027, 10, 29))
        self.assertEqual(festival.diwali_hours.iloc[0], 16)
        self.assertEqual(hours.diwali_evening.sum(), 6)
        self.assertEqual(hours.public_holiday.sum(), 24)
        self.assertEqual(hours.rush_pm.sum(), 0)
        after, _ = calendar(date(2027, 10, 30))
        self.assertEqual(after.diwali_evening_hours.iloc[0], 6)
        self.assertEqual(calendar(date(2027, 12, 31))[1].shape[0], 24)

    def test_name_agency_location_all_required(self):
        y, x = COORDS["site_301"]
        row = {
            "station": NAMES["site_301"] + " ",
            "latitude": y,
            "longitude": x,
            "state": "Delhi",
            "city": "Delhi",
            "pollutant_id": "PM2.5",
        }
        self.assertEqual(station_matches([row]), (1, {"site_301"}))
        for change in ({"longitude": x + 0.01}, {"station": row["station"].replace("DPCC", "IITM")}):
            self.assertFalse(station_matches([row | change])[1])
        with self.assertRaises(ValueError):
            station_matches([row, row])

    def test_manifest_and_categories(self):
        models, _ = schemas()
        self.assertEqual(len(models), 8)
        self.assertEqual(len(models["daily_point_3h"]["features"]), 48)
        self.assertEqual(len(models["hourly_point_3h"]["features"]), 39)
        self.assertEqual(len(models["hourly_warning_3h"]["features"]), 36)

    def test_precipitation_math_and_bad_framing(self):
        # Algebraic reset control, not an input to a forecast.
        np.testing.assert_array_equal(
            increments(np.array([2.0, 5.0, 1.0, 3.0, 4.0])), [3.0, 1.0, 2.0, 4.0]
        )
        with self.assertRaises(ValueError):
            increments(np.array([2.0, 1.0, 0.0]))
        for data in (b"", b"GRIB", b"not grib"):
            with self.assertRaises(ValueError):
                decode(data, ISSUE, 3)

    def test_invalid_response_never_checkpointed(self):
        with TemporaryDirectory() as tmp, patch("phase13a.collect.download", return_value=b"<html>"):
            folder = Path(tmp)
            with self.assertRaises(ValueError):
                Collector(folder, ISSUE).save("directory.pdf", DIRECTORY["source_url"], b"%PDF")
            self.assertEqual(list(folder.iterdir()), [])

    def test_stale_inventory_or_transfer_crossing_deadline(self):
        stale = {"total": 1, "records": [{"last_update": "13-12-2026 23:00:00"}]}
        with TemporaryDirectory() as tmp, patch("phase13a.collect.download") as download:
            folder = Path(tmp)
            download.return_value = json.dumps(stale).encode()
            with self.assertRaisesRegex(ValueError, "Stale OGD"):
                Collector(folder, ISSUE).save("ogd.json", OGD, b"{")
            download.return_value = b"%PDF"
            with patch("phase13a.collect.datetime") as clock:
                clock.now.side_effect = [ISSUE - HOUR, ISSUE]
                with self.assertRaisesRegex(ValueError, "Late transfer"):
                    Collector(folder, ISSUE, deadline=ISSUE).save(
                        "directory.pdf", DIRECTORY["source_url"], b"%PDF"
                    )
            self.assertEqual(list(folder.iterdir()), [])


@unittest.skipUnless(os.getenv("PHASE13A_SNAPSHOT"), "requires a local measured snapshot")
class Measured(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.target = date.fromisoformat(os.environ["PHASE13A_SNAPSHOT"])
        cls.folder = BASE / str(cls.target)
        cls.models, cls.sha = schemas()
        cls.data = Inputs.load(cls.folder, cls.target)

    def test_download_resume_does_not_touch_the_network(self):
        collector = Collector(self.folder, self.data.issue)
        with patch("phase13a.collect.download", side_effect=AssertionError("cache miss")):
            for source in ("weather", "stations", "bulletins", "ogd"):
                collector.collect(source)

    def test_corruption_wrong_issue_and_wrong_source(self):
        f = self.folder / "directory.pdf"
        url = DIRECTORY["source_url"]
        with self.assertRaises(ValueError):
            read(f, self.data.issue + 24 * HOUR, url)
        with self.assertRaises(ValueError):
            read(f, self.data.issue, url + "/other")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / f.name
            path.write_bytes(f.read_bytes()[:-1])
            path.with_suffix(".pdf.json").write_bytes(f.with_suffix(".pdf.json").read_bytes())
            with self.assertRaises(ValueError):
                read(path, self.data.issue, url)

    def test_wrong_station_and_grib_lead(self):
        with self.assertRaises(ValueError):
            workbook((self.folder / "site_301.xlsx").read_bytes(), "site_103", self.data.issue)
        with self.assertRaises(ValueError):
            decode((self.folder / "f003.grib2").read_bytes(), self.data.issue, 6)

    def test_providers_and_issue_boundary(self):
        audit = self.data.audit(self.models)
        json.dumps(audit, allow_nan=False)
        for delay in (3, 6):
            stations = audit["delays"][delay]["matched_and_complete"]
            self.assertTrue(stations)
            for kind, provider in zip(
                ("pollution", "weather"), self.data.providers(delay, stations), strict=True
            ):
                rows = provider(self.data.issue, timeout=15)
                self.assertEqual({r["station"] for r in rows}, set(stations))
                for row in rows:
                    key = row["station"] if kind == "pollution" else "weather"
                    self.assertEqual(row["received"], self.data.receipts[key].isoformat())
                if kind == "weather":
                    self.assertEqual(len(rows), 24 * len(stations))
                if any(
                    self.data.receipts[k] > self.data.issue
                    for k in (stations if kind == "pollution" else ["weather"])
                ):
                    with self.assertRaisesRegex(ValueError, "Late receipt"):
                        normalize(rows, kind, self.data.issue, delay, stations)
            if audit["late"]:
                with TemporaryDirectory() as tmp:
                    with self.assertRaisesRegex(ValueError, "Late receipts"):
                        self.data.batch(Path(tmp), delay, self.models, self.sha)
                    self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_offline_model_compatibility_only(self):
        # Dry run on measured frames, including late evidence. Never return,
        # persist or present the numerical results as issued predictions.
        from phase2.common import ROOT
        from phase6a.final import FinalModels

        for delay in (3, 6):
            release = FinalModels(ROOT / "data/serving/phase10/phase10a-v1", self.sha, delay)
            joined, coverage = self.data.project(delay, self.models)
            for product, frame in joined.items():
                if product == HOURLY:
                    frame = frame.loc[frame.station_id.isin(coverage["matched_and_complete"])]
                for model in release.pair(product):
                    x = frame[list(model.spec.features)]
                    self.assertFalse(x.isna().any().any())
                    self.assertTrue(np.isfinite(model.predict(x)).all())
