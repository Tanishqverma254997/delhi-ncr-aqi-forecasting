"""Check exact intent matching and alternate-route queue semantics."""
from datetime import date,datetime,timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gdex_reconcile as reconciliation
import run_historical

class ReconciliationTests(unittest.TestCase):
    def test_only_exact_unique_provider_control_is_adopted(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            control={"date":"202410150600/to/202410150600","param":"TMP","level":"HTGL:2"}
            (root/"screen.json").write_text(json.dumps({"control":control}))
            batch=root/"batch";batch.mkdir()
            path=batch/"screen.submission"
            expected=dict(control={**control,"date":"202410160600/to/202410310600"},
                          submitted=datetime(2026,12,5,tzinfo=timezone.utc).timestamp())
            path.write_text(json.dumps(expected))
            meta="dsnum=d084001;startdate=2024-10-15 06:00;enddate=2024-10-15 06:00;parameters=a,b;product=x,y;level=221;nlat=33;slat=27;wlon=73;elon=79;ofmt=netCDF;dates=init"
            def row(id,description):
                return dict(request_index=id,dsid="d084001",status="Completed",date_rqst="2026-12-05",rinfo=description)
            exact=meta.replace("2024-10-15","2024-10-16",1).replace("2024-10-15","2024-10-31").replace("a,b","b,a")
            template=row(1018473,meta)
            wrong=row(1019,exact.replace("level=221","level=107"))
            good=row(1020,exact)
            with patch.object(reconciliation,"OUT",root):
                self.assertEqual(reconciliation.reconcile(batch,[template,wrong])["screen"]["state"],"unmatched")
                self.assertFalse((batch/"screen.json").exists())
                self.assertEqual(reconciliation.reconcile(batch,[template,good,row(1021,exact)])["screen"]["state"],"ambiguous")
                self.assertEqual(reconciliation.reconcile(batch,[template,wrong,good])["screen"]["state"],"adopted")
            self.assertEqual(json.loads((batch/"screen.json").read_text())["id"],"1020")
            self.assertEqual(json.loads(path.read_text()),expected)

    def test_alternative_strategy_is_bounded_and_never_submits(self):
        issue=date(2023,12,15)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            folder=root/f"historical-{issue}-{issue}";folder.mkdir()
            queue=root/"unresolved-weather-dates.json"
            queue.write_text(json.dumps({str(issue):{"attempts":3,"detail":"old failure","state":"exhausted"}}))
            with patch.object(run_historical,"CACHE",root),patch.object(run_historical,"staged",return_value=False), \
                 patch.object(run_historical,"submit",side_effect=AssertionError("POST prohibited")), \
                 patch.object(run_historical,"collect",return_value=True), \
                 patch.object(run_historical,"process_day",side_effect=ValueError("source missing")) as repair:
                for _ in range(2):
                    with self.assertRaisesRegex(RuntimeError,"No release published"):
                        run_historical.main({issue:{}},ncss_missing=True)
                self.assertEqual(repair.call_count,3)
            record=json.loads(queue.read_text())[str(issue)]
            self.assertEqual(record["attempts"],3)
            self.assertEqual(record["previous"],[{"attempts":3,"detail":"old failure"}])

    def test_standalone_ncss_mode_reuses_cached_bundle_without_gdex_request(self):
        import shutil
        import subprocess
        import sys
        source=run_historical.CACHE/"ncss-2023-2024-pilot"/"lead-fallback"
        issue="2023-12-01"
        if not (source/f"{issue}-06-003.json").exists():
            self.skipTest("requires bounded NCSS pilot cache")
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            report=root/"reports/meteorology";report.mkdir(parents=True)
            for name in ("CENSUS_DATES.csv","CENSUS_RESULTS.json","STATION_GRID_POINTS.json"):
                shutil.copyfile(run_historical.REPORT/name,report/name)
            (report/"PROGRESS.md").write_text("# Isolated NCSS test\n")
            cache=root/run_historical.CACHE
            folder=cache/f"historical-{issue}-{issue}"
            (folder/"lead-fallback").mkdir(parents=True)
            for p in source.glob(f"{issue}-06-*"):
                if p.is_file():
                    shutil.copyfile(p,folder/"lead-fallback"/p.name)
            cmd=[sys.executable,"-B",str(run_historical.REPORT/"run_historical.py"),
                 "--target-start","2023-12-02","--target-end","2023-12-02","--ncss-missing"]
            result=subprocess.run(cmd,cwd=root,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn("validated batch",result.stdout)
            rec=json.loads((cache/"operational-staging"/issue/"receipt.json").read_text())
            self.assertEqual(set(rec["requests"].values()),{None})
            self.assertEqual(rec["rows"],1920)
            self.assertEqual(len(rec["lead_fallback"]),52)
            self.assertEqual(len(list(folder.glob("*.submission"))),0)
