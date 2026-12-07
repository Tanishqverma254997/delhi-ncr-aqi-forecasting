"""Checkpoint daily GDEX metadata and retry only unresolved issue dates."""
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET
import hashlib
import time
import requests
from census import C, D, commit_json, session

FIRST = date(2016, 1, 1)
STOP = date(2021, 3, 23)

def checkpoint(day):
    return C / f"catalog-{day.year}" / f"{day}.json"

def inspect(day):
    out = checkpoint(day)
    if out.exists():
        return
    out.parent.mkdir(exist_ok=True)
    pilot = D / f"{day}-catalog.xml"
    url = f"https://tds.gdex.ucar.edu/thredds/catalog/files/g/d084001/{day.year}/{day:%Y%m%d}/catalog.xml"
    elapsed = 0
    if pilot.exists():
        raw = pilot.read_bytes()
    else:
        started = time.monotonic()
        response = session().get(url, timeout=(10, 35))
        elapsed = time.monotonic() - started
        if response.status_code == 404:
            commit_json(out, dict(url=url, status=404, objects={}))
            return
        response.raise_for_status()
        raw = response.content
    tree = ET.fromstring(raw)
    objects = {}
    for node in tree.iter():
        name = node.get("name", "")
        if name.startswith(f"gfs.0p25.{day:%Y%m%d}") and name.endswith(".grib2"):
            cycle = int(name.split(".")[2][-2:])
            lead = int(name.split(".")[3][1:])
            if cycle in (0, 6, 12) and lead <= 45:
                objects[f"{cycle}-{lead}"] = node.findtext("{*}date")
    if not objects:
        raise ValueError(f"No matching forecast objects in HTTP 200 response for {day}")
    commit_json(out, dict(url=url, status=200, sha256=hashlib.sha256(raw).hexdigest(),
                          bytes=len(raw), elapsed=elapsed, objects=objects))

def attempt(day):
    try:
        inspect(day)
    except (requests.RequestException, ET.ParseError, ValueError) as error:
        return {"day":str(day),"error":str(error)}

def main():
    days = [FIRST + timedelta(days=i) for i in range((STOP-FIRST).days)]
    for retry in range(4):
        pending = [day for day in days if not checkpoint(day).exists()]
        if not pending:
            break
        print(f"{len(days)-len(pending)} cached, {len(pending)} pending", flush=True)
        if retry:
            time.sleep(2**retry)
        with ThreadPoolExecutor(4) as pool:
            errors = [error for error in pool.map(attempt,pending) if error]
        if errors:
            print(f"{len(errors)} unresolved after pass: {errors[:2]}",flush=True)
    missing = [str(day) for day in days if not checkpoint(day).exists()]
    commit_json(C/"early-catalog-status.json",dict(expected=len(days),missing=missing))
    if missing:
        raise SystemExit(f"{len(missing)} unresolved")
    print(f"Complete: {len(days)} daily metadata checkpoints", flush=True)

if __name__ == "__main__":
    main()
