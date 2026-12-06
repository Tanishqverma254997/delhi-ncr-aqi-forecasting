"""Regression tests for the Phase 3A issue clock and information boundary."""

import argparse
from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from phase2d.calendar_features import load_holidays, target_features
from phase3a.access import add_holdout_access_flag, require_full_release_access
from phase3a.build import publish_or_verify
from phase3a.features import city_history, daily_product, issue_snapshots, station_product
from phase3a.sources import EXPERIMENTAL, HOUR, SPECIES, ZONE, digest, read_json, unknown_receipts


def calendar_for(day):
    daily_record, hourly_records = target_features(day, *load_holidays())
    daily, hourly = pd.DataFrame([daily_record]), pd.DataFrame(hourly_records)
    for frame in (daily, hourly):
        frame["issue_time_utc"] = pd.to_datetime(frame.issue_time_utc, utc=True)
    for frame, columns in (
        (daily, ("window_start_ist", "window_end_ist")),
        (hourly, ("interval_start_ist", "interval_end_ist")),
    ):
        for col in columns:
            frame[col] = pd.to_datetime(frame[col], utc=True).dt.tz_convert(ZONE)
    return daily, hourly


def observations(start, hours, value=None):
    times = pd.date_range(start, periods=hours, freq="h", tz=ZONE)
    readings = np.arange(1, hours + 1, dtype=float) if value is None else np.full(hours, value)
    return pd.DataFrame({p: readings.copy() for p in SPECIES}, index=times)


class FeatureTests(unittest.TestCase):
    def test_hourly_cutoff_and_rolling_statistics(self):
        history = observations("2024-01-01", 260)
        issue = pd.Timestamp("2024-01-10 22:00", tz=ZONE)
        snapshot = issue_snapshots(history, [issue], 3 * HOUR).iloc[0]
        anchor = issue - 4 * HOUR
        i = history.index.get_loc(anchor)
        values = history.pm25.iloc[i - 23:i + 1]
        self.assertEqual(snapshot.pm25_at_cutoff, history.loc[anchor, "pm25"])
        self.assertEqual(snapshot.pm25_latest_end_utc, issue - 3 * HOUR)
        self.assertEqual(snapshot.pm25_latest_assumed_available_at_utc, issue)
        self.assertEqual(snapshot.pm25_age_hours, 3)
        self.assertEqual(snapshot.pm25_lag_24h, history.pm25.iloc[i - 24])
        self.assertEqual(snapshot.pm25_lag_168h, history.pm25.iloc[i - 168])
        self.assertEqual(snapshot.pm25_mean_24h, values.mean())
        self.assertEqual(snapshot.pm25_min_24h, values.min())
        self.assertEqual(snapshot.pm25_max_24h, values.max())
        self.assertAlmostEqual(snapshot.pm25_std_24h, values.std(ddof=0))
        self.assertEqual(snapshot.pm25_mean_168h, history.pm25.iloc[i - 167:i + 1].mean())
        self.assertEqual(snapshot.pm25_trend_6h_per_hour, 1)
        self.assertEqual(snapshot.pm25_pm10_ratio_at_cutoff, 1)

        late = history.copy()
        late.loc[anchor + HOUR:] = 10_000
        pd.testing.assert_frame_equal(
            issue_snapshots(history, [issue], 3 * HOUR),
            issue_snapshots(late, [issue], 3 * HOUR),
        )
        longer = issue_snapshots(history, [issue], 6 * HOUR).iloc[0]
        self.assertEqual(longer.pm25_at_cutoff, history.loc[anchor - 3 * HOUR, "pm25"])
        self.assertEqual(longer.pm25_latest_end_utc, issue - 6 * HOUR)

    def test_missing_values_reduce_coverage_without_replacing_lags(self):
        history = observations("2024-01-01", 48, 20.0)
        history.loc[history.index[-1], "pm10"] = 0.0
        history.iloc[-7:, history.columns.get_loc("pm25")] = np.nan
        issue = history.index[-1] + 4 * HOUR
        row = issue_snapshots(history, [issue], 3 * HOUR).iloc[0]
        self.assertTrue(pd.isna(row.pm25_at_cutoff))
        self.assertTrue(pd.isna(row.pm25_mean_24h))
        self.assertTrue(pd.isna(row.pm25_pm10_ratio_at_cutoff))
        self.assertEqual(row.pm25_valid_hours_24h, 17)
        self.assertEqual(row.pm25_lag_24h, 20)
        self.assertEqual(row.pm25_age_hours, 10)
        history.loc[history.index[-1], "pm25"] = 20
        row = issue_snapshots(history, [issue], 3 * HOUR).iloc[0]
        self.assertEqual(row.pm25_mean_24h, 20)
        self.assertTrue(pd.isna(row.pm25_pm10_ratio_at_cutoff))

    def test_age_and_rolling_history_are_bounded(self):
        history = observations("2024-01-01", 170, 1.0)
        history.loc[history.index[1:], "pm25"] = np.nan
        issue = history.index[-1] + 4 * HOUR
        row = issue_snapshots(history, [issue], 3 * HOUR).iloc[0]
        self.assertTrue(pd.isna(row.pm25_age_hours))
        self.assertTrue(pd.isna(row.pm25_mean_168h))
        self.assertEqual(row.pm25_valid_hours_168h, 0)

    def test_hourly_forecast_freezes_pollution_and_preserves_missing_targets(self):
        _, calendar = calendar_for(date(2024, 2, 29))
        history = observations("2024-02-28", 48)
        history.loc[pd.Timestamp("2024-02-29 11:00", tz=ZONE), "pm25"] = np.nan
        frame = station_product(calendar, {2024: history}, "x", {"x": (28.6, 77.2)}, 3 * HOUR)
        self.assertEqual(frame.lead_hours.tolist(), list(range(2, 26)))
        self.assertEqual(frame.interval_start_ist.iloc[0].day, 29)
        self.assertEqual(frame.interval_end_ist.iloc[-1].day, 1)
        self.assertEqual(frame.pm25_at_cutoff.unique().tolist(), [19.0])
        self.assertEqual(frame.target_pm25.count(), 23)
        self.assertEqual(frame.target_pm25.iloc[0], 25)
        self.assertTrue(pd.isna(frame.target_pm25.iloc[11]))
        self.assertTrue(frame.latitude.eq(28.6).all())
        updated = history.copy()
        updated.loc[updated.index[24]:, "pm25"] = 9999
        changed = station_product(calendar, {2024: updated}, "x", {"x": (28.6, 77.2)}, 3 * HOUR)
        pd.testing.assert_frame_equal(frame.drop(columns="target_pm25"), changed.drop(columns="target_pm25"))

    def test_exact_lags_do_not_bridge_a_quarantined_station_year(self):
        _, calendar = calendar_for(date(2025, 1, 1))
        past = observations("2023-12-25", 168, 99.0)
        recent = observations("2024-12-25", 168, 10.0)
        target = observations("2025-01-01", 24, 5.0)
        gapped = station_product(calendar, {2023: past, 2025: target}, "x", {}, 3 * HOUR)
        self.assertEqual(len(gapped), 24)
        self.assertTrue(gapped.interval_start_ist.dt.year.eq(2025).all())
        self.assertTrue(gapped.pm25_at_cutoff.isna().all())
        self.assertTrue(gapped.pm25_lag_24h.isna().all())
        self.assertTrue(gapped.pm25_mean_168h.isna().all())
        self.assertTrue(gapped.pm25_valid_hours_24h.eq(0).all())
        self.assertTrue(gapped.latitude.isna().all())
        self.assertTrue(gapped.target_pm25.eq(5).all())
        contiguous = station_product(calendar, {2024: recent, 2025: target}, "x", {}, 3 * HOUR)
        self.assertTrue(contiguous.pm25_at_cutoff.eq(10).all())
        self.assertTrue(contiguous.pm25_lag_24h.eq(10).all())

    def test_city_network_median_and_ratio_need_five_stations(self):
        stations = {str(i): {2024: observations("2024-01-01", 2, float(i + 1))}
                    for i in range(5)}
        frames = [years[2024] for years in stations.values()]
        for i, frame in enumerate(frames):
            frame["pm10"] = 2 * (i + 1)
        frames[0].iloc[1, frames[0].columns.get_loc("pm25")] = np.nan
        network = city_history(stations)
        self.assertEqual(network.pm25.iloc[0], 3)
        self.assertEqual(network.pm25_pm10_ratio.iloc[0], 0.5)
        self.assertTrue(pd.isna(network.pm25.iloc[1]))
        self.assertTrue(pd.isna(network.pm25_pm10_ratio.iloc[1]))
        self.assertEqual(network.network_pm25_station_count_at_cutoff.tolist(), [5, 4])

    def test_bulletin_window_and_label_lag_are_distinct(self):
        daily, _ = calendar_for(date(2025, 1, 1))
        city = observations("2024-12-24", 24 * 9, 50.0)
        ends = pd.date_range("2024-12-24 16:00", periods=9, freq="D", tz=ZONE)
        bulletin = pd.Series(pd.array([1, 2, 3, 4, 5, 6, 7, 999, None], dtype="Int16"), index=ends)
        output = daily_product(daily, bulletin, city, 3 * HOUR).iloc[0]
        self.assertEqual(output.issue_time_utc, pd.Timestamp("2024-12-31 16:30Z"))
        self.assertEqual(output.window_start_ist, output.issue_time_utc - 6 * HOUR)
        self.assertEqual(output.window_end_ist, output.issue_time_utc + 18 * HOUR)
        self.assertEqual(output.aqi_lag_2d, 7)
        self.assertEqual(output.aqi_lag_7d, 2)
        self.assertTrue(pd.isna(output.target_national_aqi))
        revised = bulletin.copy()
        revised.iloc[-2:] = [500, 100]
        changed = daily_product(daily, revised, city, 3 * HOUR).iloc[0]
        pd.testing.assert_series_equal(output.drop("target_national_aqi"), changed.drop("target_national_aqi"))

    def test_unknown_receipt_contract_fails_closed_on_schema_vintage_change(self):
        unknown_receipts(pd.DataFrame({"available_at_utc": [pd.NaT]}), "source")
        with self.assertRaisesRegex(ValueError, "Measured receipt"):
            measured = pd.DataFrame({"available_at_utc": [pd.Timestamp("2024-01-01T00:00Z")]})
            unknown_receipts(measured, "source")

    def test_different_manifest_cannot_overwrite_existing_publication(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            final = root / "published"
            final.mkdir()
            (final / "manifest.json").write_text('{"original": true}', encoding="utf-8")
            stage = root / "staged"
            stage.mkdir()
            (stage / "manifest.json").write_text('{"original": false}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Existing release differs"):
                publish_or_verify(stage, final, {"original": False})
            self.assertEqual((final / "manifest.json").read_text(encoding="utf-8"), '{"original": true}')


class PublishedTests(unittest.TestCase):
    allow_holdout_labels = False

    @classmethod
    def setUpClass(cls):
        try:
            require_full_release_access(cls.allow_holdout_labels)
        except PermissionError as exc:
            raise unittest.SkipTest(str(exc)) from None
        cls.release = EXPERIMENTAL / "phase3a_v1"
        if not cls.release.is_dir():
            raise unittest.SkipTest("Build the published Phase 3A release first")
        cls.manifest = read_json(cls.release / "manifest.json")

    def test_daily_target_matches_every_national_source_value(self):
        columns = ["window_start_ist", "window_end_ist"]
        source = pq.read_table(
            EXPERIMENTAL / "bulletin_aqi_v1/delhi_daily.parquet",
            columns=[*columns, "national_aqi"],
        ).to_pandas()
        expected = source.loc[source.window_end_ist.dt.year.ge(2023)].reset_index(drop=True)
        output = pq.read_table(self.release / "daily_aqi.parquet").to_pandas()
        pd.testing.assert_frame_equal(expected[columns], output[columns])
        np.testing.assert_array_equal(
            expected.national_aqi, output.target_national_aqi.to_numpy(dtype=float)
        )
        self.assertEqual(output.loc[output.target_national_aqi.isna(), "bulletin_date_ist"].tolist(), ["2025-01-01"])

    def test_hourly_grid_and_every_target_match_the_accepted_partitions(self):
        output = pq.read_table(
            self.release / "hourly_pm25.parquet",
            columns=["station_id", "interval_start_ist", "target_pm25"],
        ).to_pandas()
        output["year"] = output.interval_start_ist.dt.year
        partitions = EXPERIMENTAL / "observations_v2/hourly"
        expected = {p.stem for p in partitions.glob("*.parquet")
                    if p.stem.endswith(("_2023", "_2024", "_2025"))}
        actual = set()
        for (sid, year), frame in output.groupby(["station_id", "year"]):
            partition = f"{sid}_{year}"
            actual.add(partition)
            original = pq.ParquetFile(partitions / f"{partition}.parquet").read(
                ["start_ist", "pm25"]
            ).to_pandas(ignore_metadata=True).set_index("start_ist").pm25
            grid = pd.date_range(str(year), str(year + 1), freq="h", inclusive="left", tz=ZONE)
            self.assertTrue(pd.DatetimeIndex(frame.interval_start_ist).equals(grid))
            np.testing.assert_array_equal(frame.target_pm25, original.reindex(grid))
        self.assertEqual(actual, expected)

    def test_latency_scenarios_change_features_but_preserve_outcomes(self):
        longer = EXPERIMENTAL / "phase3a_v1_delay6h"
        if not longer.is_dir():
            self.skipTest("Build the six-hour scenario first")
        long_manifest = read_json(longer / "manifest.json")
        self.assertEqual(self.manifest["source_sha256"], long_manifest["source_sha256"])
        for name, product in self.manifest["products"].items():
            age, delay, clock = "pm25_age_hours", "obs_latest_eligible_end_utc", "issue_time_utc"
            keys = [c for c in product["metadata_columns"] if c in (clock, "interval_start_ist", "bulletin_date_ist")]
            labels = [*keys, product["target_column"]]
            if name == "hourly_pm25":
                labels.insert(0, "station_id")
            features = [age, delay, "pm25_at_cutoff"]
            path = self.release / f"{name}.parquet"
            slower = longer / path.name
            self.assertEqual(digest(path), product["sha256"])
            self.assertEqual(digest(slower), long_manifest["products"][name]["sha256"])
            default = pq.read_table(path, columns=[*labels, *features]).to_pandas()
            delayed = pq.read_table(slower, columns=[*labels, *features]).to_pandas()
            pd.testing.assert_frame_equal(default[labels], delayed[labels])
            self.assertTrue(default[delay].sub(delayed[delay]).eq(3 * HOUR).all())
            pd.testing.assert_series_equal(
                delayed[age].lt(6), pd.Series(False, index=delayed.index, name=age)
            )
            self.assertGreater(default.pm25_at_cutoff.ne(delayed.pm25_at_cutoff).sum(), 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    add_holdout_access_flag(parser)
    args, unittest_args = parser.parse_known_args()
    PublishedTests.allow_holdout_labels = args.allow_holdout_labels
    unittest.main(argv=[sys.argv[0], *unittest_args])
