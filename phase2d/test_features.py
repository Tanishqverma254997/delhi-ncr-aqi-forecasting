import csv
import hashlib
import json
from datetime import date, datetime, timedelta

import tempfile
import unittest
from pathlib import Path

from phase2d.calendar_features import load_holidays, target_features, write_release
from phase2d.fire_pilot import MAX_RANGE, MAX_REQUESTS, ROOT as PILOT_ROOT, SAMPLES, summarize, wind_weight


def check_diwali(festival, calendar):
    bulletin, hourly = target_features(festival, *calendar)
    tomorrow, next_hours = target_features(festival + timedelta(days=1), *calendar)
    assert bulletin["diwali_hours"] == 16
    assert bulletin["diwali_evening_hours"] == 0
    assert tomorrow["diwali_hours"] == 8
    assert tomorrow["diwali_evening_hours"] == 6
    assert [row["hour"] for row in hourly] == list(range(24))
    assert all(row["public_holiday"] and row["days_from_diwali"] == 0 for row in hourly)
    assert sum(row["diwali_evening"] for row in hourly) == 6
    assert next_hours[0]["days_from_diwali"] == 1
    assert target_features(festival - timedelta(days=1), *calendar)[1][0]["days_from_diwali"] == -1


def check_holiday_vintage(calendar):
    # February amendment was public before the prior evening's forecast.
    assert target_features(date(2025, 2, 12), *calendar)[1][8]["public_holiday"] == 1
    # Date-only November evidence carries to midnight after the forecast.
    daily, hourly = target_features(date(2025, 11, 25), *calendar)
    assert hourly[8]["public_holiday"] == 0
    assert daily["public_holiday_hours"] == 0
    assert target_features(date(2025, 11, 26), *calendar)[0]["public_holiday_hours"] == 8


def check_weekend_leap_day_and_rush(calendar):
    _, weekday = target_features(date(2024, 2, 29), *calendar)
    assert weekday[0]["day_of_week"] == 3
    assert weekday[0]["month"] == 2 and weekday[0]["season"] == "winter"
    assert [r["hour"] for r in weekday if r["rush_am"]] == [8, 9, 10]
    assert [r["hour"] for r in weekday if r["rush_pm"]] == [17, 18, 19, 20]
    _, weekend = target_features(date(2024, 3, 2), *calendar)
    assert all(row["saturday"] == row["weekend"] == 1 and row["rush_am"] == 0 for row in weekend)
    _, holiday = target_features(date(2024, 3, 25), *calendar)
    assert holiday[17]["public_holiday"] == 1 and holiday[17]["rush_pm"] == 0


def check_full_release(tmp_path):
    write_release(tmp_path)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["files"]["daily_aqi.csv"]["rows"] == 1096
    assert manifest["files"]["hourly_pm25.csv"]["rows"] == 26304
    with (tmp_path / "daily_aqi.csv").open(newline="") as file:
        daily = list(csv.DictReader(file))
    with (tmp_path / "hourly_pm25.csv").open(newline="") as file:
        hourly = list(csv.DictReader(file))
    assert daily[0]["issue_time_utc"] == "2022-12-31T16:30:00+00:00"
    assert daily[0]["public_holiday_hours"] == ""
    assert daily[-1]["bulletin_date_ist"] == "2025-12-31"
    assert hourly[-1]["interval_end_ist"] == "2026-01-01T00:00:00+05:30"
    assert len({r["interval_start_ist"] for r in hourly}) == 26304
    for index, end in enumerate(daily):
        hours = hourly[index * 24:(index + 1) * 24]
        assert all(row["issue_time_utc"] == end["issue_time_utc"] for row in hours)
        assert datetime.fromisoformat(end["window_end_ist"]) - datetime.fromisoformat(
            end["window_start_ist"]
        ) == timedelta(hours=24)
    write_release(tmp_path)
    for name, metadata in manifest["files"].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == metadata["sha256"]


def check_fire_direction_and_missing_power():
    assert wind_weight(31, 75, 1, -1) > 0.9
    assert wind_weight(31, 75, -1, 1) == 0
    assert wind_weight(31, 75, 0, 0) is None
    rows = [{"latitude": "31", "longitude": "75", "frp": value} for value in ("4", "")]
    region = summarize(rows)["punjab_corridor"]
    assert region["detections"] == 2
    assert region["valid_frp_rows"] == 1
    assert region["sampled_frp_sum_mw"] == 4
    assert 3.6 < region["synthetic_nw_wind_weighted_frp_mw"] <= 4
    assert summarize(rows)["western_rajasthan_corridor"]["sampled_frp_sum_mw"] is None


class Phase2DTests(unittest.TestCase):
    def test_diwali(self):
        calendar = load_holidays()
        for festival in (date(2023, 11, 12), date(2024, 10, 31), date(2025, 10, 20)):
            with self.subTest(festival=festival):
                check_diwali(festival, calendar)

    def test_holiday_vintage(self):
        check_holiday_vintage(load_holidays())

    def test_weekend_leap_day_and_rush(self):
        check_weekend_leap_day_and_rush(load_holidays())

    def test_full_release(self):
        with tempfile.TemporaryDirectory() as directory:
            check_full_release(Path(directory))

    def test_fire_direction_and_missing_power(self):
        check_fire_direction_and_missing_power()

    def test_saved_fire_samples(self):
        records = json.loads((PILOT_ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(records), len(SAMPLES))
        for (year, sensor), evidence in zip(SAMPLES, records, strict=True):
            with self.subTest(year=year, sensor=sensor):
                path = PILOT_ROOT / f"{year}-{sensor}.csv"
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), evidence["sample_sha256"])
                with path.open(newline="", encoding="utf-8") as file:
                    rows = list(csv.DictReader(file))
                self.assertEqual(len(rows), evidence["india_rows"])
                self.assertEqual({row["acq_date"] for row in rows}, {f"{year}-11-01"})
                self.assertFalse(evidence["historical_release_verified"])
                requests = evidence["requests"]
                self.assertLessEqual(len(requests), MAX_REQUESTS)
                self.assertTrue(all(0 < row["body_bytes"] <= MAX_RANGE for row in requests))
                self.assertEqual(sum(row["body_bytes"] for row in requests), evidence["body_bytes"])
                self.assertEqual(
                    summarize([row for row in rows if row["acq_time"].zfill(4) <= "1330"]),
                    evidence["retrospective_regions_observed_by_1330_utc"],
                )
