"""Offline regression of the standalone rain recovery and receipt handling."""
from datetime import date
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import netcdf_file

import run_historical
from rain_fallback import gdex_grid

CACHE=Path("data/experimental/weather_census_v1")
NOVEMBER=CACHE/"historical-2025-11-01-2025-11-29"

class StandaloneResumption(unittest.TestCase):
    def test_gdex_renumbered_field_requires_matching_accumulation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"gdex.nc"
            with netcdf_file(path,"w") as n:
                for name,value in (("time0",1),("stamp",10),("edges",2),("lat",2),("lon",2)):
                    n.createDimension(name,value)
                t=n.createVariable("time0","f",("time0",))
                t.units=b"hours since 2025-11-17 00:00:00.0 +0:00"; t[:]=[9]
                n.createVariable("ref_date_time0","c",("stamp",))[:]=list("2025111706")
                n.createVariable("time_bnds0","f",("time0","edges"))[:]=[[6,9]]
                a=n.createVariable("A_PCP_L1_Accum_2","f",("time0","lat","lon"))
                a.units=b"kg m-2"; a._FillValue=np.float32(3.4e38); a[:]=np.arange(4).reshape(1,2,2)
            with netcdf_file(path,mmap=False) as n:
                grid,mask=gdex_grid(n,"2025-11-17",3)
                np.testing.assert_array_equal(grid,np.arange(4).reshape(2,2))
                self.assertFalse(mask.any())
                with self.assertRaisesRegex(ValueError,"accumulation interval"):
                    gdex_grid(n,"2025-11-17",6)
                with self.assertRaisesRegex(ValueError,"initialization"):
                    gdex_grid(n,"2025-11-18",3)

    def test_existing_november_checkpoints_require_no_steps_or_downloads(self):
        selected={date(2025,11,day):{} for day in range(1,30)}
        if not all((CACHE/"operational-staging"/str(d)/"receipt.json").exists() for d in selected):
            self.skipTest("requires actual verified November partitions")
        with patch.object(run_historical,"submit",side_effect=AssertionError("submitted")), \
             patch.object(run_historical,"collect",side_effect=AssertionError("downloaded")), \
             patch.object(run_historical,"run_step",side_effect=AssertionError("reprocessed")):
            run_historical.main(selected,offline=True)

    def test_pending_november_day_replays_real_fallback_without_network(self):
        if not (NOVEMBER/"rain-fallback").is_dir():
            self.skipTest("requires the original November NetCDF cache")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cache=root/CACHE
            folder=cache/NOVEMBER.name
            folder.mkdir(parents=True)
            reports=root/"reports/meteorology"
            reports.mkdir(parents=True)
            for filename in ("CENSUS_DATES.csv","CENSUS_RESULTS.json","STATION_GRID_POINTS.json"):
                shutil.copyfile(run_historical.REPORT/filename,reports/filename)
            (reports/"PROGRESS.md").write_text("# Offline regression\n")
            shutil.copytree(NOVEMBER/"rain-fallback",folder/"rain-fallback")
            for group in ("surface","screen","wind","pressure"):
                shutil.copyfile(NOVEMBER/(group+".json"),folder/(group+".json"))
                for archive in NOVEMBER.glob(f"{group}-202511*06-*.tar"):
                    if archive.name.split("-")[1][:8] in {"20251117","20251118"}:
                        shutil.copyfile(archive,folder/archive.name)
            # The first date needs verification; the second stopped after writing its window receipt.
            filename="2025-11-18-windows.json"
            shutil.copyfile(NOVEMBER/filename,folder/filename)
            command=[sys.executable,"-B",str(run_historical.REPORT/"run_historical.py"),"--offline",
                     "--target-start","2025-11-18","--target-end","2025-11-19"]
            run=subprocess.run(command,cwd=root,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            self.assertIn("2025-11-17 passed",run.stdout)
            self.assertNotIn("2025-11-18 passed",run.stdout)
            staged=cache/"operational-staging"
            for day in ("2025-11-17","2025-11-18"):
                result=json.loads((staged/day/"receipt.json").read_text())
                self.assertEqual(set(result["rain_fallback"]),{"3","6"})
                self.assertEqual(result["units"]["A_PCP_L1_Accum_1"],"kg m-2")
                self.assertEqual(result["rows"],1920)
                normal=CACHE/"operational-staging"/day/"native.npz"
                with np.load(normal) as expected,np.load(staged/day/"native.npz") as observed:
                    for key in ("A_PCP_L1_Accum_1","A_PCP_L1_Accum_1_mask"):
                        np.testing.assert_array_equal(observed[key],expected[key])
            resumed=subprocess.run(command,cwd=root,check=True,capture_output=True,text=True)
            self.assertEqual(resumed.stdout,"")
            receipt_path=folder/"2025-11-17-windows.json"
            window=json.loads(receipt_path.read_text())
            window["rain_fallback"]["3"]["sha256"]="0"*64
            receipt_path.write_text(json.dumps(window))
            with self.assertRaisesRegex(ValueError,"checksum mismatch"):
                run_historical.window_receipt(folder,"2025-11-17")

    def test_standalone_child_uses_runner_interpreter(self):
        with patch.object(run_historical.subprocess,"run") as child:
            run_historical.run_step("verify_batch.py",Path("batch"),"2025-11-17","--offline")
        command=child.call_args.args[0]
        self.assertEqual(command[0],sys.executable)
        self.assertTrue(Path(command[2]).is_absolute())
        self.assertTrue(child.call_args.kwargs["check"])
