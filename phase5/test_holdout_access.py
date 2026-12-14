"""Exercise holdout boundaries with synthetic timestamps and Parquet data."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
import pyarrow as pa

from phase2.common import ZONE, digest
from phase3a import test_phase3a
from phase3a.access import read_development_table, require_full_release_access
from phase3a.build import build_into
from phase3a.sources import HOUR, load_bulletin, load_observations
from phase4.audit import audit, reconcile
from phase4.baselines import reference_forecasts
from phase4.design import DAILY, END, HOURLY, START, TARGET, development_data
from phase4.evaluate import score
from .evaluate import compare


class DevelopmentAccessTests(unittest.TestCase):
    def test_development_reader_rejects_issue_time_as_a_target_clock(self):
        with patch("phase3a.access.pq.read_table") as read:
            with self.assertRaisesRegex(ValueError, "physical target clock"):
                read_development_table(Path("synthetic.parquet"), "issue_time_utc")
        read.assert_not_called()

    def test_reads_only_development_targets_for_both_product_clocks(self):
        dates = pd.DatetimeIndex(["2022-12-31", "2023-01-01", "2024-12-31", "2025-01-01"], tz=ZONE)
        for name in (DAILY, HOURLY):
            with self.subTest(product=name), TemporaryDirectory() as directory:
                starts = dates - 8 * HOUR if name == DAILY else dates + 23 * HOUR
                ends = dates + 16 * HOUR if name == DAILY else starts + HOUR
                frame = pd.DataFrame({
                    "issue_time_utc": (dates - 2 * HOUR).tz_convert("UTC"),
                    START[name]: starts, END[name]: ends, TARGET[name]: [31., 41., 51., 999.],
                })
                root = Path(directory)
                path = root / (name + ".parquet")
                frame.to_parquet(path)
                entry = {"sha256": digest(path), "coverage_by_target_year": {
                    year: {"rows": 1, "targets": 1} for year in ("2023", "2024")
                }}
                with patch("phase4.design.release", return_value=(root, {"products": {name: entry}})):
                    loaded, _ = development_data(name, 3)
                pd.testing.assert_frame_equal(loaded.reset_index(drop=True),
                                              frame.iloc[1:3].reset_index(drop=True))
                self.assertEqual(frame.issue_time_utc.iloc[-1].year, 2024)
                if name == HOURLY:
                    self.assertEqual(loaded[END[name]].iloc[-1].year, 2025)

    def test_unexpected_reader_output_is_rejected_before_label_conversion(self):
        time = pd.Timestamp("2024-12-31 18:30", tz="UTC")  # 2025 in IST
        table = MagicMock()
        table.__getitem__.return_value = pa.array(pd.DatetimeIndex([time]))
        with patch("phase3a.access.pq.read_table", return_value=table) as read:
            with self.assertRaisesRegex(ValueError, "only 2023 and 2024 targets"):
                read_development_table(Path("synthetic.parquet"), "interval_start_ist")
        self.assertEqual(read.call_args.kwargs["filters"], [
            ("interval_start_ist", ">=", pd.Timestamp("2023-01-01", tz=ZONE)),
            ("interval_start_ist", "<", pd.Timestamp("2025-01-01", tz=ZONE)),
        ])
        table.to_pandas.assert_not_called()

    def test_scorers_reject_holdout_target_keys_before_accessing_outcomes(self):
        holdout = pd.Timestamp("2025-01-01", tz=ZONE)
        for name in (DAILY, HOURLY):
            start = holdout - 8 * HOUR if name == DAILY else holdout
            rows = pd.DataFrame(dict(issue=[holdout - 2 * HOUR], start=[start], station=["x"]))
            for scorer in (score, compare):
                with self.subTest(product=name, scorer=scorer.__name__):
                    with self.assertRaisesRegex(ValueError, "unique 2024 development targets"):
                        scorer(name, rows, {})

    def test_hourly_references_cannot_open_holdout_station_partitions(self):
        clocks = pd.DataFrame({"interval_start_ist": [pd.Timestamp("2025-01-01", tz=ZONE)]})
        with patch("phase4.baselines.release") as release:
            with self.assertRaisesRegex(ValueError, "only 2023 and 2024 targets"):
                reference_forecasts(clocks, pd.DataFrame(), HOURLY, 3)
        release.assert_not_called()


class FullReleaseAccessTests(unittest.TestCase):
    def test_full_release_requires_an_explicit_boolean_opt_in(self):
        for inactive in (False, None, "true"):
            with self.subTest(value=inactive):
                with self.assertRaisesRegex(PermissionError, "Development mode"):
                    require_full_release_access(inactive)
        require_full_release_access(True)

    def test_unapproved_release_checks_stop_before_source_access(self):
        with (patch("phase3a.sources.release_manifest") as manifest,
              patch("phase3a.build.load_calendar") as build_calendar,
              patch("phase4.audit.load_calendar") as audit_calendar,
              patch("phase4.audit.checked") as reconcile_hash,
              patch.object(test_phase3a, "EXPERIMENTAL") as test_root):
            for call, args in (
                (load_bulletin, ({},)), (load_observations, ({},)),
                (build_into, (Path("unused"), 3)), (audit, ()), (reconcile, ()),
            ):
                with self.subTest(operation=call.__name__):
                    with self.assertRaisesRegex(PermissionError, "Development mode"):
                        call(*args)
            with self.assertRaisesRegex(unittest.SkipTest, "Development mode"):
                test_phase3a.PublishedTests.setUpClass()
            for operation in (manifest, build_calendar, audit_calendar, reconcile_hash):
                operation.assert_not_called()
            test_root.__truediv__.assert_not_called()


if __name__ == "__main__":
    unittest.main()
