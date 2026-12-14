"""Use public GDEX origin directory metadata for conclusively post-cutoff copies.

The THREDDS collector independently handles any ambiguous or incomplete directory.
Only daily metadata for unfinished dates is fetched; no GRIB body is requested.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import hashlib
import os
import re
import json
import time as clock
from xml.etree import ElementTree as ET

from early_catalog import FIRST, STOP, checkpoint
from census import C, D, session

ORIGIN="https://ncar.nationalresearchplatform.org:8443/ncar/gdex/d084001"
DAV="{DAV:}"
REQUIRED={(h,f) for h in (0,6,12) for f in range(0,46,3)}

def obtain(day):
    url=f"{ORIGIN}/{day.year}/{day:%Y%m%d}"
    start=clock.monotonic()
    response=session().request("PROPFIND",url,headers={"Depth":"1"},timeout=(8,25))
    response.raise_for_status()
    if response.status_code!=207:
        raise ValueError("Expected a WebDAV multi-status response")
    objects={}
    pattern=rf"gfs\.0p25\.{day:%Y%m%d}(\d\d)\.f(\d{{3}})\.grib2"
    for item in ET.fromstring(response.content).findall(DAV+"response"):
        href=item.findtext(DAV+"href")
        if href.rsplit("/",1)[0]!=f"/ncar/gdex/d084001/{day.year}/{day:%Y%m%d}":
            continue
        match=re.fullmatch(pattern,href.split("/")[-1])
        if match:
            for stat in item.findall(DAV+"propstat"):
                if " 200 " in stat.findtext(DAV+"status",""):
                    stamp=stat.findtext(DAV+"prop/"+DAV+"getlastmodified")
                    if stamp:
                        objects[tuple(map(int,match.groups()))]=parsedate_to_datetime(stamp)
    return objects,dict(method="PROPFIND",depth=1,url=url,status=207,bytes=len(response.content),
                        sha256=hashlib.sha256(response.content).hexdigest(),elapsed=clock.monotonic()-start)

def verify_pilot(day):
    origin,meta=obtain(day)
    xml=D/f"{day}-catalog.xml"
    stored={}
    for n in ET.parse(xml).iter():
        name=n.get("name","")
        if name.startswith(f"gfs.0p25.{day:%Y%m%d}") and name.endswith(".grib2"):
            stored[(int(name.split(".")[2][-2:]),int(name.split(".")[3][1:]))]=datetime.fromisoformat(n.findtext("{*}date"))
    assert set(stored)==set(origin)
    assert all(stored[k].replace(microsecond=0)==v for k,v in origin.items())
    return dict(day=str(day),matched=len(stored),max_seconds=max((stored[k]-v).total_seconds() for k,v in origin.items()),
                pilot_sha256=hashlib.sha256(xml.read_bytes()).hexdigest(),**meta)

def inspect_missing(day):
    dst=checkpoint(day)
    if dst.exists() or (D/f"{day}-catalog.xml").exists():
        return
    try:
        all_objects,meta=obtain(day)
    except Exception as e:
        return (str(day),str(e))
    stamps={k:v for k,v in all_objects.items() if k in REQUIRED}
    cutoff=datetime.combine(day,time(16,30),timezone.utc)
    if set(stamps)!=REQUIRED or any(v<=cutoff for v in stamps.values()):
        return  # use the higher precision THREDDS catalogue for these dates
    meta["objects"]={f"{h}-{f}":stamp.isoformat() for (h,f),stamp in stamps.items()}
    dst.parent.mkdir(exist_ok=True)
    temporary=dst.with_suffix(".origin-writing")
    temporary.write_text(json.dumps(meta,sort_keys=True,indent=2)+"\n",encoding="utf8")
    try:
        # Atomic publication without clobbering an existing THREDDS receipt.
        os.link(temporary,dst)
    except FileExistsError:
        pass
    finally:
        temporary.unlink()

def main():
    from datetime import date
    from census import commit_json
    checks=C/"origin-method-validation.json"
    if not checks.exists():
        commit_json(checks,[verify_pilot(date(y,7,15)) for y in (2018,2019,2020)])
    # Work back from the end; the active THREDDS collector works forwards.
    end=STOP-timedelta(days=1)
    pending=[end-timedelta(days=i) for i in range((STOP-date(2018,1,1)).days)]
    with ThreadPoolExecutor(3) as pool:
        errors=[e for e in pool.map(inspect_missing,pending) if e]
    commit_json(C/"origin-run.json",dict(errors=errors))

if __name__=="__main__":
    main()
