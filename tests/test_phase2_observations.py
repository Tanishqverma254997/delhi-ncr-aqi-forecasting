import unittest

import numpy as np
import pandas as pd

from phase2.build import aggregate, valid_stamps
from phase2.common import SPECIES, ZONE, local_start
from phase2.verify import compare


def quarters(start, values):
    times = pd.date_range(start, periods=len(values), freq="15min", tz=ZONE)
    return pd.DataFrame({**{k: values for k in SPECIES}, "start_ist": times})


class PhaseTwoTests(unittest.TestCase):
    def test_midnight_and_year_in_utc(self):
        index = pd.DatetimeIndex(["2025-01-01 00:00"], tz="UTC")
        local = local_start(index, "local_start")
        self.assertEqual(str(local.tz_convert("UTC")[0]), "2024-12-31 18:30:00+00:00")
        self.assertEqual(
            str(local_start(index, "local_end")[0]), "2024-12-31 23:45:00+05:30"
        )
        self.assertEqual(
            str(local_start(index, "utc_start")[0]), "2025-01-01 05:30:00+05:30"
        )
        self.assertEqual(
            str(local_start(index, "utc_end")[0]), "2025-01-01 05:15:00+05:30"
        )

    def test_midnight_bins_use_ist_and_retain_nh3(self):
        q = quarters("2024-12-31 23:15", [1, 2, 3, 4, 5, 6, 7])
        h, _ = aggregate(q)
        self.assertEqual(h.nh3.tolist(), [2, 5.5])
        self.assertEqual(h.pm25_n.tolist(), [3, 4])
        self.assertEqual(h.start_utc.dt.minute.tolist(), [30, 30])
        self.assertTrue(h.available_at_utc.isna().all())

    def test_conflicts_duplicates_and_negative_values(self):
        q = quarters("2025-01-01", [1.0, 2.0, 3.0, 4.0])
        q.loc[1, "no2"] = -1
        q = pd.concat([q, q.iloc[[0]], q.iloc[[0]].assign(pm25=100.0)])
        h, quality = aggregate(q)
        self.assertEqual(h.pm25.iloc[0], 3)
        self.assertEqual(h.pm25_n.iloc[0], 3)
        self.assertTrue(h.pm25_conflict.iloc[0])
        self.assertEqual(h.nh3_n.iloc[0], 4)
        self.assertEqual(h.no2_n.iloc[0], 3)
        self.assertEqual(quality["pm25"]["conflicts"], 1)

    def test_gaps_and_extremes(self):
        q = quarters(
            "2025-01-01", [800.0, 810.0, 820.0, 830.0, 1.0, 2.0, 3.0, 4.0, 1.0, 2.0]
        ).drop(index=[4, 5, 6, 7])
        h, quality = aggregate(q)
        self.assertEqual(h.pm25.iloc[0], 815)
        self.assertTrue(h.pm25_review.iloc[0])
        self.assertEqual(h.pm25_n.tolist(), [4, 0, 2])
        self.assertTrue(h.pm25.iloc[1:].isna().all())
        self.assertEqual([quality["pm25"][k] for k in ("q1", "q3", "q4")], [2, 1, 1])

    def test_off_grid_timestamps(self):
        stamps = pd.Series(
            pd.to_datetime(["2025-01-01 00:15", "2025-01-01 00:07", None], utc=True)
        )
        self.assertEqual(valid_stamps(stamps).tolist(), [True, False, False])

    def test_distinguishes_four_hypotheses_and_rejects_flat_reference(self):
        ti = pd.date_range("2024-01-01", periods=200, freq="15min", tz="UTC")
        raw = pd.Series(np.random.default_rng(4).uniform(10, 300, len(ti)), index=ti)
        for key in ["utc_start", "utc_end", "local_start", "local_end"]:
            ref = raw.iloc[40:136].copy()
            ref.index = local_start(ref.index, key)
            result = compare(raw, ref)
            self.assertEqual(result["winner"], key)
            self.assertTrue(result["passed"])
        self.assertFalse(compare(raw * 0, ref * 0)["passed"])
