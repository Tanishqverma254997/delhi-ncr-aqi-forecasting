"""Tests for persistent, bounded acquisition recovery."""
from datetime import date
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock,patch

import numpy as np
from scipy.io import netcdf_file

import collect_historical
import run_historical

class AutonomousRecoveryTests(unittest.TestCase):
    def test_bad_date_is_deferred_while_healthy_batch_finishes(self):
        bad,good=date(2025,3,22),date(2025,2,1)
        chosen={bad:{},good:{}}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            progress=set()
            calls=[]
            def prepare(folder,first,last,selected,offline):
                folder.mkdir(exist_ok=True)
                return {first}
            def process(folder,day,offline):
                calls.append(day)
                if day==bad:
                    raise ValueError("NCSS has no exact accumulation interval")
                progress.add(day)
            with patch.object(run_historical,"CACHE",root),patch.object(run_historical,"staged",side_effect=progress.__contains__), \
                 patch.object(run_historical,"prepare",side_effect=prepare),patch.object(run_historical,"process_day",side_effect=process):
                with self.assertRaisesRegex(RuntimeError,"1 selected dates remain unresolved.*No release"):
                    run_historical.main(chosen)
                self.assertEqual(calls,[bad,good,bad,bad])
                with self.assertRaisesRegex(RuntimeError,"1 selected dates remain unresolved"):
                    run_historical.main(chosen)
                self.assertEqual(calls.count(bad),3)
            state=json.loads((root/"unresolved-weather-dates.json").read_text())
            self.assertEqual(state[str(bad)]["state"],"exhausted")
            self.assertNotIn(str(good),state)
            self.assertTrue((root/f"historical-{good}-{good}"/"validated.json").is_file())

    def test_duplicate_candidates_require_valid_identity_and_agreement(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            name="gfs.0p25.2025032206.f003.grib2.nc"
            payload={}
            urls=[f"https://request.gdex.ucar.edu/{i}/{name}" for i in range(3)]
            for i,(cycle,marker) in enumerate((("2025032206",1),("2025032206",2),("2025032106",1))):
                p=root/f"{i}.nc"
                with netcdf_file(p,"w") as f:
                    for dim,count in (("stamp",10),("time",1),("lat",25),("lon",25)):
                        f.createDimension(dim,count)
                    f.createVariable("ref_date_time","c",("stamp",))[:]=list(cycle)
                    f.createVariable("forecast_hour","i",("time",))[:]=[3]
                    f.createVariable("lat","f",("lat",))[:]=np.arange(25)
                    f.createVariable("lon","f",("lon",))[:]=np.arange(25)
                    f.createVariable("data","i",("time",))[:]=[marker]
                payload[urls[i]]=p.read_bytes()
            rows=[{"wfile":name,"web_path":url,"size":len(payload[url])} for url in urls]
            def get(session,url,path,*,limit):
                path.write_bytes(payload[url])
            with patch.object(collect_historical,"download",side_effect=get),patch.object(collect_historical,"event"):
                good=collect_historical.direct_member(Mock(),root,"surface",name,[rows[0],rows[2]])
                self.assertEqual(good.read_bytes(),payload[urls[0]])
                self.assertIsNone(collect_historical.direct_member(Mock(),root,"surface",name,rows[:2]))
            _,report=collect_historical.member_inventory({"date":"202503220600/to/202503220600"},rows)
            self.assertEqual(report["duplicates"],{name:3})
            self.assertEqual(len(report["missing"]),12)

    def test_missing_group_day_uses_only_that_groups_thirteen_leads(self):
        import hashlib
        import shutil
        import tarfile
        import verify_batch
        import stage_weather
        cache=Path("data/experimental/weather_census_v1")
        original=cache/"historical-2025-11-01-2025-11-29"
        day="2025-11-16"
        sources=list(original.glob("surface-2025111606-*.tar"))
        if len(sources)!=1:
            self.skipTest("requires cached November surface archive")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for group in ("surface","screen","wind","pressure"):
                job=json.loads((original/(group+".json")).read_text())
                for name in job["downloads"]:
                    if "2025111606" in name and group!="surface":
                        shutil.copyfile(original/name,root/name)
                if group=="surface":
                    job["downloads"]={}
                (root/(group+".json")).write_text(json.dumps(job))
            seen=[]
            def fallback(folder,group,day,lead,lat,lon):
                seen.append((group,lead))
                member=f"gfs.0p25.2025111606.f{lead:03}.grib2.nc"
                nc=folder/f"nc-{lead:03}"
                with tarfile.open(sources[0]) as archive:
                    nc.write_bytes(archive.extractfile(member).read())
                tar=folder/f"{group}-2025111606-supplement-f{lead:03}.tar"
                with tarfile.open(tar,"w") as output:
                    output.add(nc,arcname=member)
                return tar,dict(path=nc.name,sha256=hashlib.sha256(nc.read_bytes()).hexdigest(),group=group)
            with patch.object(verify_batch,"normalize",side_effect=fallback), \
                 patch.object(stage_weather,"STAGING",root/"staged"),patch.object(stage_weather,"update"):
                verify_batch.verify(root,day)
                stage_weather.produce(root,day)
            self.assertEqual(seen,[("surface",lead) for lead in range(3,40,3)])
            attempts=json.loads((root/"surface.json").read_text())
            self.assertEqual(attempts["downloads"],{})
            self.assertEqual(len(attempts["lead_supplements"]),13)
            receipt=json.loads((root/"staged"/day/"receipt.json").read_text())
            self.assertEqual(receipt["requests"]["surface"],attempts["id"])
            with np.load(root/"staged"/day/"native.npz") as new,np.load(cache/"operational-staging"/day/"native.npz") as old:
                np.testing.assert_array_equal(new["A_PCP_L1_Accum_1"],old["A_PCP_L1_Accum_1"])
