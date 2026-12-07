"""Release only this build's expiring GDEX staging copies after verifying the local outputs."""
import argparse
import hashlib
import json
import tarfile
from pathlib import Path

import requests
from gdex_auth import load_gdex_token
from narrow_bulk import CACHE,api,save
from network_recovery import event

def release(folder):
    complete=json.loads((folder/"validated.json").read_text())
    if not folder.resolve().is_relative_to(CACHE.resolve()) or not folder.name.startswith("historical-"):
        raise ValueError("Outside historical batch folder")
    for day in complete["issue_dates"]:
        sub=CACHE/"operational-staging"/day
        receipt=json.loads((sub/"receipt.json").read_text())
        if not all(hashlib.sha256((sub/f).read_bytes()).hexdigest()==h for f,h in receipt["files"].items()):
            raise ValueError("Local data must pass hash verification")
        sources={**receipt.get("rain_fallback",{}),**receipt.get("lead_fallback",{}),**receipt.get("field_fallback",{})}
        for source in sources.values():
            artifact=(folder/source["path"]).resolve()
            if (not artifact.is_relative_to(folder.resolve()) or
                hashlib.sha256(artifact.read_bytes()).hexdigest()!=source["sha256"]):
                raise ValueError("Rain fallback source must pass hash verification")
    for group in ("surface","screen","wind","pressure"):
        path=folder/(group+".json")
        if not path.is_file():
            continue
        job=json.loads(path.read_text())
        if job.get("staging_released") or job.get("provider_terminal_status")=="Error" or not job.get("download_complete"):continue
        expected={day.replace("-","")+"06" for day in complete["issue_dates"]}
        found=set()
        members=[]
        downloads={**job["downloads"],**{name:r["tar_sha256"] for name,r in job.get("lead_supplements",{}).items()}}
        for name,h in downloads.items():
            if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=h:raise ValueError("Changed cache")
            found.update(c for c in expected if c in name)
            with tarfile.open(folder/name) as archive:
                members.extend(m.name for m in archive if m.isfile())
        expected_files={f"gfs.0p25.{cycle}.f{lead:03}.grib2.nc" for cycle in expected for lead in range(3,40,3)}
        if found!=expected or set(members)!=expected_files or len(members)!=len(expected_files):
            raise ValueError("Incomplete source copies")
        for day in complete["issue_dates"]:
            receipt=json.loads((CACHE/"operational-staging"/day/"receipt.json").read_text())
            if str(receipt["requests"][group])!=str(job["id"]):
                raise ValueError("Request provenance mismatch")
            local={name:sha for name,sha in receipt["source_sha256"].items() if name.startswith(group+"-")}
            if not local or any(downloads.get(name)!=sha for name,sha in local.items()):
                raise ValueError("Source checksum differs from validated receipt")
        jobid=str(job["id"])
        detail=api("status/"+jobid)
        if str(detail["request_index"])!=jobid:
            raise ValueError("Unexpected remote request identity")
        if detail["status"]=="Set for Purge":
            job["staging_released"]=True
            save(path,job)
            continue
        if detail["status"]!="Completed" or str(detail["request_index"])!=jobid:
            raise ValueError("Unexpected remote job state")
        job["provider_subset_info"]=detail["subset_info"]
        save(path,job)
        try:
            with requests.delete("https://gdex.ucar.edu/api/purge/"+jobid+"/",
                                 params={"token":load_gdex_token()},timeout=(15,45),allow_redirects=False) as response:
                data=response.json()
        except (requests.RequestException,ValueError):
            data={}
        if data.get("status")!="ok":
            # DELETE may have been accepted even if its reply was interrupted.
            event("reconcile-staging-release",request=jobid)
            if api("status/"+jobid)["status"]!="Set for Purge":
                raise RuntimeError(f"Staging release for {jobid} was not confirmed; local files preserved")
        job["staging_released"]=True;save(path,job)
        print("Released temporary provider staging",jobid,flush=True)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("batch")
    args=parser.parse_args()
    release(CACHE/args.batch)
