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


def direct_archives(batch,group,control,rows):
    start,end=map(lambda stamp:datetime.strptime(stamp,"%Y%m%d%H%M").date(),
                  control["date"].split("/to/"))
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    expected={f"gfs.0p25.{day:%Y%m%d}06.f{lead:03}.grib2.nc"
              for day in days for lead in range(3,40,3)}
    selected={row["wfile"]:row for row in rows if row["wfile"] in expected}
    if set(selected)!=expected or sum(row["wfile"] in expected for row in rows)!=len(expected):
        raise ValueError("Provider inventory is missing or duplicates required 06 UTC members")
    individual=all(urlsplit(row["web_path"]).path.endswith("/"+name)
                   for name,row in selected.items())
    if not individual:
        return None
    def fetch(day):
        names=sorted(name for name in expected if name.startswith(f"gfs.0p25.{day:%Y%m%d}06."))
        dest=batch/f"{group}-{day:%Y%m%d}06-f003.tar"
        if not dest.exists():
            spool=batch/f"direct-{group}"
            spool.mkdir(exist_ok=True)
            with requests.Session() as session:
                for name in names:
                    row=selected[name]
                    url=urlsplit(row["web_path"])
                    if url.scheme!="https" or url.netloc!="request.gdex.ucar.edu" or url.query or url.fragment:
                        raise ValueError("Unexpected direct delivery URL")
                    path=spool/name
                    size=int(row["size"])
                    if not 0<size<=1_000_000:
                        raise ValueError("Unexpected direct member size")
                    if not path.is_file():
                        download(session,row["web_path"],path,limit=size)
                    if path.stat().st_size!=size:
                        raise ValueError("Direct member size differs from provider inventory")
            tmp=dest.with_suffix(".part")
            with tarfile.open(tmp,"w") as out:
                for name in names:
                    out.add(spool/name,arcname=name)
            tmp.replace(dest)
        with tarfile.open(dest) as archive:
            actual=[(member.name,member.size) for member in archive if member.isfile()]
        if actual!=[(name,int(selected[name]["size"])) for name in names]:
            raise ValueError("Packaged direct members differ from provider inventory")
        return dest.name,hashlib.sha256(dest.read_bytes()).hexdigest()
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(fetch,days))


def collect(batch, available_only=False):
    pending = False
    for group in GROUPS:
        path = batch / (group + ".json")
        if available_only and not path.is_file():
            continue
        job = json.loads(path.read_text())
        if job.get("download_complete"):
            continue
        status = api("status/" + str(job["id"]))["status"]
        print(group,status,flush=True)
        if status not in {"Completed","Error"}:
            if not any(word in status.lower() for word in ("queue","process","running","progress")):
                raise RuntimeError("Provider status " + status)
            pending = True
            continue
        if job.get("inventory"):
            entries=job["inventory"]
        else:
            entries=api("get_req_files/" + str(job["id"]))["web_files"]
        by_url = defaultdict(list)
        for row in entries:
            by_url[row["web_path"]].append(row["wfile"])
        job["inventory"] = entries
        job["provider_terminal_status"]=status
        save(path,job)
        if any(row["wfile"].endswith(".grib2.nc") and urlsplit(row["web_path"]).path.endswith("/"+row["wfile"])
               for row in entries):
            direct=direct_archives(batch,group,job["control"],entries)
            if direct is not None:
                job.update(download_complete=True,downloads=direct,delivery="individual_netcdf")
                save(path,job)
                print(group,len(direct),"dates recovered from individual deliveries",flush=True)
                continue
        if status=="Error":
            raise RuntimeError(f"Failed GDEX request {job['id']} has no complete individual delivery")
        downloaded = {}
        for url,names in by_url.items():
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
                        downloaded.update(get_cycles(url,rows,batch,group))
                        continue
                    except (TransferExhausted, RangeProtocolError, tarfile.TarError) as error:
                        event("alternate-weather-tar",request=job["id"],group=group,error=type(error).__name__)
                    except ValueError as error:
                        if str(error)!="Provider inventory order or TAR layout differs":raise
                downloaded.update(recover_reordered(url,rows,batch,group))
            except (TransferExhausted, RangeProtocolError, tarfile.TarError, ValueError) as error:
                job["isolated_archive"]={"filename":Path(parsed.path).name,"error":type(error).__name__}
                save(path,job)
                event("isolated-archive",request=job["id"],group=group,**job["isolated_archive"])
                raise RuntimeError(f"Isolated GDEX request {job['id']} ({group}); retained existing IDs and files") from None
        job.pop("isolated_archive",None)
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
