"""Fetch only historical 06 UTC tarballs whose file inventories match the requested scope."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
import requests
from pathlib import Path
import hashlib
import json
import re
import time
from urllib.parse import urlsplit

import tarfile
from range_cycles import get_cycles, recover_reordered
from network_recovery import TransferExhausted, RangeProtocolError, event, download
from narrow_bulk import api, save, CACHE, GROUPS
from scipy.io import netcdf_file


def member_inventory(control,rows):
    start,end=map(lambda stamp:datetime.strptime(stamp,"%Y%m%d%H%M").date(),
                  control["date"].split("/to/"))
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    expected={f"gfs.0p25.{day:%Y%m%d}06.f{lead:03}.grib2.nc"
              for day in days for lead in range(3,40,3)}
    indexed=defaultdict(list)
    for row in rows:
        if row["wfile"] in expected:
            indexed[row["wfile"]].append(row)
    return indexed,{"missing":sorted(expected-indexed.keys()),
                    "duplicates":{name:len(copies) for name,copies in sorted(indexed.items()) if len(copies)>1}}

def direct_member(session,batch,group,name,rows):
    cycle,forecast=name.split(".")[2:4]
    candidates={}
    for row in rows:
        url=urlsplit(row["web_path"])
        if (url.scheme!="https" or url.netloc!="request.gdex.ucar.edu" or url.query or url.fragment or
            not url.path.endswith("/"+name)):
            continue
        size=int(row["size"])
        if not 0<size<=1_000_000:
            continue
        candidates[row["web_path"],size]=row
    copies={}
    for url,size in candidates:
        spool=batch/f"direct-{group}"
        if len(candidates)>1:
            spool/=hashlib.sha256(f"{url}:{size}".encode()).hexdigest()[:20]
        spool.mkdir(parents=True,exist_ok=True)
        path=spool/name
        try:
            if not path.is_file():
                download(session,url,path,limit=size)
            if path.stat().st_size!=size:
                raise ValueError("Direct member size differs")
            if len(rows)>1:
                with netcdf_file(path,mmap=False) as nc:
                    v=nc.variables
                    clocks=[field[:].tobytes().decode() for key,field in v.items() if key.startswith("ref_date_time")]
                    leads=[int(field[:].item()) for key,field in v.items() if key.startswith("forecast_hour")]
                    if (not clocks or set(clocks)!={cycle} or int(forecast[1:]) not in leads or
                        len(v["lat"][:])!=25 or len(v["lon"][:])!=25):
                        raise ValueError("Duplicate delivery has the wrong cycle, lead or grid")
            copies[hashlib.sha256(path.read_bytes()).hexdigest()]=path
        except (TransferExhausted,RangeProtocolError,ValueError,KeyError,OSError,TypeError) as exc:
            event("invalid-direct-member",group=group,member=name,error=type(exc).__name__)
    # Conflicting valid copies are quarantined. The verifier requests the original NCSS lead.
    return next(iter(copies.values())) if len(copies)==1 else None

def direct_archives(batch,group,control,rows,*,diagnostics=None):
    selected,inventory=member_inventory(control,rows)
    if diagnostics is not None:
        diagnostics.update(inventory)
    if not any(urlsplit(r["web_path"]).path.endswith("/"+name) for name,copies in selected.items() for r in copies):
        return None
    by_cycle=defaultdict(list)
    for name in selected:
        by_cycle[name.split(".")[2]].append(name)

    def fetch(item):
        cycle,names=item
        dest=batch/f"{group}-{cycle}-f003.tar"
        if not dest.exists():
            with requests.Session() as session:
                files=[(name,direct_member(session,batch,group,name,selected[name])) for name in sorted(names)]
            files=[(name,path) for name,path in files if path is not None]
            if not files:
                return None
            tmp=dest.with_suffix(".part")
            with tarfile.open(tmp,"w") as out:
                for name,path in files:
                    out.add(path,arcname=name)
            tmp.replace(dest)
        with tarfile.open(dest) as archive:
            members=archive.getmembers()
            actual={m.name for m in members}
            if (len(actual)!=len(members) or not actual<=set(names) or
                not all(m.isfile() and m.size in {int(r["size"]) for r in selected[m.name]} for m in members)):
                raise ValueError("Packaged direct members differ from provider inventory")
        return dest.name,hashlib.sha256(dest.read_bytes()).hexdigest()
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(result for result in pool.map(fetch,sorted(by_cycle.items())) if result)

def collect(batch, available_only=False, *, recover=True):
    pending = False
    for group in GROUPS:
        path = batch / (group + ".json")
        if available_only and not path.is_file():
            continue
        job = json.loads(path.read_text())
        if job.get("download_complete"):
            continue
        try:
            status=api("status/"+str(job["id"]))["status"]
        except TransferExhausted:
            pending=True
            continue
        print(group,status,flush=True)
        if status not in {"Completed","Error"}:
            if not any(word in status.lower() for word in ("queue","process","running","progress")):
                raise RuntimeError("Provider status " + status)
            pending = True
            continue
        if job.get("inventory"):
            entries=job["inventory"]
        else:
            try:
                entries=api("get_req_files/"+str(job["id"]))["web_files"]
            except TransferExhausted:
                pending=True
                continue
            except RuntimeError:
                if not recover or status!="Error":
                    raise
                entries=[]
        by_url = defaultdict(list)
        for row in entries:
            by_url[row["web_path"]].append(row["wfile"])
        job["inventory"] = entries
        job["provider_terminal_status"]=status
        save(path,job)
        _,diagnostics=member_inventory(job["control"],entries)
        job["inventory_diagnostics"]=diagnostics
        save(path,job)
        if diagnostics["missing"] or diagnostics["duplicates"]:
            print(group,"inventory gaps:",len(diagnostics["missing"]),"duplicates:",len(diagnostics["duplicates"]),flush=True)
        direct=direct_archives(batch,group,job["control"],entries)
        downloaded=dict(job.get("downloads",{}))
        if direct is not None:
            downloaded.update(direct)
            job.update(downloads=downloaded,delivery="individual_netcdf")
            save(path,job)
            print(group,len(direct),"dates recovered from individual deliveries",flush=True)
        if status=="Error" and not by_url and not recover:
            raise RuntimeError(f"Failed GDEX request {job['id']} has no delivery")
        direct_cycles={name.split("-")[1] for name in (direct or {})}
        delivered=set(job.get("processed_delivery_urls",[]))
        for url,names in by_url.items():
            if url in delivered or all(urlsplit(url).path.endswith("/"+name) for name in names):
                continue
            matches = [re.fullmatch(r"gfs\.0p25\.(\d{8})(\d{2})\.f(\d{3})\.grib2\.nc",n) for n in names]
            if not any(matches) and all(n.startswith("core.subconv.") for n in names):
                print(group,"skipped separate provider crash diagnostic",flush=True)
                continue
            if not all(matches):
                raise ValueError("Unrecognized GDEX member " + str(names[:1]))
            if not any(m[2]=="06" for m in matches):
                continue
            parsed=urlsplit(url)
            if parsed.scheme!="https" or parsed.netloc!="request.gdex.ucar.edu" or parsed.query or parsed.fragment:
                raise ValueError("Unexpected GDEX delivery URL")
            rows=[r for r in job["inventory"] if r["web_path"]==url]
            try:
                if Path(parsed.path).name.startswith(rows[0]["wfile"].split(".grib2")[0]):
                    try:
                        artifacts=get_cycles(url,rows,batch,group,exclude_cycles=direct_cycles)
                        downloaded.update(artifacts)
                        delivered.add(url)
                        job.update(downloads=downloaded,processed_delivery_urls=sorted(delivered))
                        save(path,job)
                        continue
                    except (TransferExhausted, RangeProtocolError, tarfile.TarError) as error:
                        event("alternate-weather-tar",request=job["id"],group=group,error=type(error).__name__)
                    except ValueError as error:
                        if str(error)!="Provider inventory order or TAR layout differs":raise
                downloaded.update(recover_reordered(url,rows,batch,group,exclude_cycles=direct_cycles))
            except (TransferExhausted, RangeProtocolError, tarfile.TarError, ValueError) as error:
                job.setdefault("isolated_archives",{})[Path(parsed.path).name]=type(error).__name__
                save(path,job)
                event("isolated-archive",request=job["id"],group=group,filename=Path(parsed.path).name,error=type(error).__name__)
                if not recover:
                    raise RuntimeError(f"Isolated GDEX request {job['id']} ({group})") from None
            else:
                delivered.add(url)
                job.update(downloads=downloaded,processed_delivery_urls=sorted(delivered))
                save(path,job)
        job.update(download_complete=True,downloads=downloaded)
        save(path,job)
    return not pending

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    parser.add_argument("--available-only", action="store_true", help="Collect accepted groups in a partially submitted batch")
    args = parser.parse_args()
    for poll in range(120):
        if collect(CACHE / args.batch,args.available_only):
            break
        time.sleep(25)
    else:
        raise TimeoutError("Consult the saved provider request IDs")
