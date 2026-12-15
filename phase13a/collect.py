"""Collect once before issue, or obtain late evidence for a feasibility audit.

One writer per directory. Receipts record completion of transfer, never publication.
"""

import argparse
import hashlib
import json
import os
import subprocess
import time
from datetime import UTC, date, datetime
from urllib.parse import urlencode

import requests

from phase2.common import ROOT
from phase2.verify import URL
from phase3a.sources import load_coordinates, read_json
from phase4.design import HOURLY
from phase6a.contracts import IST, schedule_for
from phase10.operations import HOUR, fetch, timestamp

BASE = ROOT / "data/phase13a"
BULLETINS = "https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/"
OGD = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
FILTER = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
LEADS = range(3, 40, 3)
DIRECTORY = read_json(ROOT / "phase3a/stations.json")
NAMES = {s["id"]: f"{s['name']} - {s['agency']}" for s in DIRECTORY["stations"]}
COORDS = load_coordinates(NAMES, {})


def export(issue, sid):
    # Union of the two 169-hour windows, expressed in local civil time.
    return export_window(sid, issue - 175 * HOUR, issue - 3 * HOUR)


def export_window(sid, start, stop):
    now = datetime.now(IST)
    call = "get-real-time-report-excel"
    fields = "PM25,PM10,NO2,SO2,NH3,CO,Ozone"
    start = start.astimezone(IST)
    stop = stop.astimezone(IST)
    return {
        "reportDate": now.strftime("%d-%m-%Y"),
        "reportTime": now.strftime("%H:%M:%S"),
        "stationId": sid,
        "state": "Delhi",
        "city": "Delhi",
        "station": NAMES[sid],
        "parameters": fields,
        "columns": "from_time,to_time," + fields,
        "avgPeriod": "15M",
        "fromDate": start.strftime("%Y-%m-%d %H:%M:%S"),
        "toDate": stop.strftime("%Y-%m-%d %H:%M:%S"),
        "callid": call,
        "templateId": call,
        "callIdArguments": "stationId,fromDate,toDate,avgPeriod,parameters",
    }


def gfs_url(issue, lead):
    params = dict(
        file=f"gfs.t06z.pgrb2.0p25.f{lead:03d}",
        **{"var_" + v: "on" for v in ["TMP", "HGT", "RH", "HPBL", "UGRD", "VGRD", "PRES", "APCP"]},
        **{
            "lev_" + v: "on"
            for v in ["2_m_above_ground", "10_m_above_ground", "surface", "850_mb", "925_mb"]
        },
        subregion="",
        leftlon=76,
        rightlon=78,
        toplat=30,
        bottomlat=28,
        dir=f"/gfs.{issue:%Y%m%d}/06/atmos",
    )
    return FILTER + "?" + urlencode(params)


def download(url, body, timeout):
    # System curl works on the two sites that reset Python TLS on Windows.
    # The optional API key never goes into argv, exceptions or checkpoints.
    if url.startswith((BULLETINS, OGD)):
        result = subprocess.run(
            [
                "curl",
                "-q",
                "-s",
                "--proto",
                "=https",
                "--max-time",
                str(timeout),
                "--max-filesize",
                "10000000",
                "-w",
                "%{http_code}",
                "--config",
                "-",
            ],
            input=f'url="{url}"\n'.encode(),
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise ConnectionError(f"curl transport error {result.returncode}")
        status = int(result.stdout[-3:])
        content = result.stdout[:-3]
    else:
        try:
            r = requests.request(
                "POST" if body else "GET", url, json=body, timeout=timeout, allow_redirects=False
            )
        except requests.RequestException as exc:
            raise ConnectionError(type(exc).__name__) from None
        status, content = r.status_code, r.content
    if status >= 500 or status == 408:
        raise ConnectionError(f"HTTP {status}")
    if status != 200:
        raise ValueError(f"HTTP {status}")
    return content


def read(path, issue, expected_url):
    receipt = read_json(path.with_suffix(path.suffix + ".json"))
    content = path.read_bytes()
    received = timestamp(receipt["received"])
    if (
        timestamp(receipt["issue"]) != issue
        or receipt["file"] != path.name
        or receipt["url"] != expected_url
        or received > datetime.now(UTC)
        or len(content) != receipt["bytes"]
        or hashlib.sha256(content).hexdigest() != receipt["sha256"]
    ):
        raise ValueError(f"Invalid checkpoint {path.name}")
    if path.suffix == ".xlsx":
        expected = export(issue, path.stem)
        if any(
            receipt["request"][k] != v
            for k, v in expected.items()
            if k not in ("reportDate", "reportTime")
        ):
            raise ValueError("Export request mismatch")
    return content, received


class Collector:
    def __init__(self, folder, issue, *, deadline=None, checkpoint=None):
        self.folder, self.issue = folder, issue
        self.checkpoint = checkpoint
        self.deadline = deadline
        self.next_request = {}
        folder.mkdir(parents=True, exist_ok=True)

    def save(self, name, url, magic, *, sid=None, pause=2):
        path = self.folder / name
        meta = path.with_suffix(path.suffix + ".json")
        if meta.exists():
            read(path, self.issue, OGD if url.startswith(OGD) else url)
            return
        host = url.split("/")[2]

        def request(issue, *, timeout):
            time.sleep(max(0, self.next_request.get(host, 0) - time.monotonic()))
            if self.deadline and datetime.now(UTC) >= self.deadline:
                raise ValueError("Collection deadline passed")
            body = export(issue, sid) if sid else None
            try:
                data = download(url, body, timeout)
                received = datetime.now(UTC)
            finally:
                self.next_request[host] = time.monotonic() + pause
            if self.deadline and received >= self.deadline:
                raise ValueError("Late transfer, cannot stage this issue")
            if not data.startswith(magic):
                raise ValueError(f"Unexpected response for {name}")
            if url.startswith(OGD):
                result = json.loads(data)
                if not result.get("records") or int(result["total"]) != len(result["records"]):
                    raise ValueError("Incomplete OGD inventory")
                if any(
                    datetime.strptime(r["last_update"], "%d-%m-%Y %H:%M:%S").date() != issue.date()
                    for r in result["records"]
                ):
                    raise ValueError("Stale OGD inventory, leaving checkpoint empty")
                data = json.dumps(result["records"]).encode()
            receipt = {
                "issue": issue.isoformat(),
                "file": name,
                "received": received.isoformat(),
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "url": OGD if url.startswith(OGD) else url,
                "request": body,
            }
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            tmp.write_text(json.dumps(receipt, indent=2))
            tmp.replace(meta)
            print(name, receipt["received"], len(data), flush=True)
            return [receipt]

        fetch(request, self.issue)
        if self.checkpoint:
            self.checkpoint(self.folder)

    def collect(self, source):
        issue = self.issue
        if source == "weather":
            for lead in LEADS:
                self.save(f"f{lead:03d}.grib2", gfs_url(issue, lead), b"GRIB", pause=10)
        elif source == "bulletins":
            for back in (1, 6):
                day = issue.date() - back * 24 * HOUR
                self.save(f"{day}.pdf", f"{BULLETINS}AQI_Bulletin_{day:%Y%m%d}.pdf", b"%PDF")
        elif source == "ogd":
            if (self.folder / "ogd.json.json").exists():
                read(self.folder / "ogd.json", issue, OGD)
                return
            if datetime.now(IST).date() < issue.date():
                raise ValueError("Wait for the issue day's station inventory")
            from dotenv import dotenv_values

            key = os.getenv("CPCB_API_KEY") or dotenv_values(ROOT / ".env").get("CPCB_API_KEY")
            if not key:
                raise ValueError("CPCB_API_KEY required only for the optional OGD inventory")
            query = urlencode({"api-key": key, "format": "json", "filters[state]": "Delhi", "limit": 500})
            self.save("ogd.json", OGD + "?" + query, b"{")
        elif source == "stations":
            if datetime.now(UTC) < issue - 3 * HOUR:
                raise ValueError("The 19:00 IST observation window is still open")
            self.save("directory.pdf", DIRECTORY["source_url"], b"%PDF")
            for sid in sorted(NAMES):
                self.save(f"{sid}.xlsx", URL, b"PK", sid=sid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=date.fromisoformat, required=True)
    parser.add_argument("--source", choices=["stations", "weather", "bulletins", "ogd"], required=True)
    args = parser.parse_args()
    Collector(BASE / args.target.isoformat(), schedule_for(HOURLY, args.target).issue).collect(
        args.source
    )
