"""Regression coverage for corrupt, mistimed and unreadable NCSS responses."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import netcdf_file

from lead_fallback import GROUPS, fetch, register_replacement, validate_selection
from rain_fallback import decode
from weather_checkpoints import staged_receipt, window_receipt


DAY="2024-04-07"
LAT=np.arange(33,26.99,-.25)
LON=np.arange(73,79.01,.25)
KEYS={key for fields in GROUPS.values() for key in fields}
CACHE=Path("data/experimental/weather_census_v1")


class TestThreeDateRecovery(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/"response.nc"

    def make_fixture(self,times,pressure=100_000,rain_bounds=(0,6)):
        with netcdf_file(self.path,"w") as f:
            clock=f"Hour since {DAY}T06:00:00Z"
            for axis,coords in (("latitude",LAT),("longitude",LON),("forecast",times)):
                f.createDimension(axis,len(coords))
                f.createVariable(axis,"d",(axis,))[:]=coords
            f.createVariable("reftime","d",()).data[...]=0
            f.variables["reftime"].units=clock
            f.variables["forecast"].units=clock
            f.variables["forecast"].bounds="forecast_bounds"
            f.createDimension("interval",2)
            f.createVariable("forecast_bounds","d",("forecast","interval"))[:]=rain_bounds
            dims=("forecast","latitude","longitude")
            f.createVariable("Pressure_surface","f",dims)[:]=pressure
            f.variables["Pressure_surface"].units="Pa"
            rain=f.createVariable("Total_precipitation_surface_6_Hour_Accumulation","f",dims)
            rain.units="kg.m-2"
            rain[:]=2

    def test_wrong_or_duplicate_valid_time_is_rejected(self):
        for times in ([3],[6,6]):
            with self.subTest(times=times):
                self.make_fixture(times)
                with self.assertRaisesRegex(ValueError,"need one exact valid time"):
                    validate_selection(self.path,DAY,6,{"PRES_L1"})
        self.make_fixture([3,6,9])
        validate_selection(self.path,DAY,6,{"PRES_L1"})

    def test_valid_header_and_clock_do_not_hide_corrupt_values(self):
        self.make_fixture([6],pressure=180)
        with self.assertRaisesRegex(ValueError,"Pressure_surface outside payload integrity bounds"):
            validate_selection(self.path,DAY,6,{"PRES_L1"})

    def test_accumulation_requires_both_valid_time_and_exact_bounds(self):
        for times,bounds in (([4],(0,6)),([6],(3,6))):
            with self.subTest(times=times,bounds=bounds):
                self.make_fixture(times,rain_bounds=bounds)
                with self.assertRaisesRegex(ValueError,"one exact accumulation interval"):
                    decode(self.path,DAY,6,LAT,LON)
        for valid_time in (3,6):
            self.make_fixture([valid_time])
            rain,mask=decode(self.path,DAY,6,LAT,LON)
            np.testing.assert_array_equal(rain,np.full((25,25),2))
            self.assertFalse(mask.any())

    def test_invalid_header_is_attributed_to_exact_run_and_lead(self):
        self.path.write_bytes(b"CDF\x01"+b"\xff"*40)
        with self.assertRaisesRegex(ValueError,r"2024-04-07 \+6h invalid NCSS payload"):
            validate_selection(self.path,DAY,6,{"PRES_L1"})

    def test_replacement_is_idempotent_and_used_offline(self):
        folder=self.path.parent
        (folder/"lead-fallback").mkdir()
        old=folder/"lead-fallback"/f"{DAY}-06-006-combined.nc"
        old.write_bytes(b"preserved original response")
        self.make_fixture([6])
        args=(folder,DAY,6,self.path,"https://example.com/ncss",old,"Wrong valid time")
        with patch("lead_fallback.validate_selection"):
            record=register_replacement(*args)
            self.assertEqual(register_replacement(*args),record)
        with patch("lead_fallback.download") as download:
            path,_,saved=fetch(folder,DAY,6,"surface",offline=True)
            download.assert_not_called()
        self.assertEqual(saved,record)
        self.assertEqual(path.read_bytes(),self.path.read_bytes())
        self.assertEqual(old.read_bytes(),b"preserved original response")
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"Replacement source evidence differs"):
            fetch(folder,DAY,6,"surface",offline=True)

    def test_local_recovery_replays_original_and_replacement_evidence(self):
        dates=(
            ("2024-09-17",3,"2024-09-01-2024-09-30","payload integrity bounds",2.6875),
            (DAY,6,"2024-04-01-2024-04-30","need one exact valid time",7.1875),
            ("2023-07-26",39,"2023-07-01-2023-07-31","Unexpected header",11.875),
        )
        for day,lead,batch,message,maximum in dates:
            with self.subTest(day=day):
                folder=CACHE/("historical-"+batch)
                old=folder/"lead-fallback"/f"{day}-06-{lead:03}-combined.nc"
                if not old.exists():
                    self.skipTest("Original NCSS responses are in the ignored acquisition cache")
                with self.assertRaisesRegex(ValueError,message):
                    validate_selection(old,day,lead,KEYS)
                path,_,_ = fetch(folder,day,lead,"surface",offline=True)
                validate_selection(path,day,lead,KEYS)
                self.assertAlmostEqual(decode(path,day,lead,LAT,LON)[0].max(),maximum)
                rec=window_receipt(folder,date.fromisoformat(day))
                self.assertEqual(len(rec["lead_fallback"]),52)
                self.assertEqual(staged_receipt(CACHE/"operational-staging",day)["rows"],1920)
