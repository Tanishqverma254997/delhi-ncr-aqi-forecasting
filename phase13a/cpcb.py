"""CAAQMS concentrations, independent station checks and original national bulletins."""

import hashlib
import json
from datetime import datetime, time, timedelta
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import pandas as pd

from historical.bulletins import inspect
from phase2.build import aggregate
from phase2.common import SPECIES, ZONE
from phase2.verify import URL, report_rows
from phase6a.contracts import IST

from .collect import BULLETINS, COORDS, DIRECTORY, HOUR, NAMES, OGD, read

# CPCB IT Division CAAQM protocol section 3, pp. 1–2. The XLSX omits units.
UNITS = {k: "mg/m³" if k == "co" else "µg/m³" for k in SPECIES}
LABELS = {
    "PM2.5": "pm25",
    "PM10": "pm10",
    "NO2": "no2",
    "NH3": "nh3",
    "SO2": "so2",
    "CO": "co",
    "OZONE": "ozone",
}


def station_matches(rows):
    """OGD provides a name/agency and coordinates, but no CAAQMS IDs or quarter means."""
    sites = {}
    seen = set()
    for row in rows:
        name = row["station"].strip()
        key = name, row["pollutant_id"]
        xy = float(row["latitude"]), float(row["longitude"])
        if (
            row["state"] != "Delhi"
            or row["city"] != "Delhi"
            or key in seen
            or not np.isfinite(xy).all()
            or sites.setdefault(name, xy) != xy
        ):
            raise ValueError("Ambiguous OGD station inventory")
        seen.add(key)
    matched = {
        sid
        for sid, name in NAMES.items()
        if name in sites and np.allclose(sites[name], COORDS[sid], atol=0.0001, rtol=0)
    }
    return len(sites), matched


def workbook(data, sid, issue):
    return quarter_hours(data, sid, issue - 175 * HOUR, issue - 3 * HOUR)


def quarter_hours(data, sid, start, stop):
    # Reuse the audited PM2.5 parser, then verify the remaining fields by label.
    pm = report_rows(data, NAMES[sid])
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with ZipFile(BytesIO(data)) as book:
        strings = ["".join(x.itertext()) for x in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(ns + "row"):
        parts = {}
        for cell in row.iter(ns + "c"):
            col = cell.get("r").rstrip("0123456789")
            v = cell.findtext(ns + "v", "")
            if col in parts or cell.find(ns + "f") is not None:
                raise ValueError("Ambiguous spreadsheet cell")
            parts[col] = strings[int(v)] if cell.get("t") == "s" else v
        rows.append(parts)
    expected = {
        "State": "Delhi",
        "City": "Delhi",
        "Station": NAMES[sid],
        "AvgPeriod": "15M",
        "From": start.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S"),
        "To": stop.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S"),
    }
    header = {row["A"]: row.get("C") for row in rows[:10]}
    if not expected.items() <= header.items():
        raise ValueError("Station, bounds or averaging interval mismatch")
    fields = {k: v for k, v in rows[10].items() if k not in ("A", "B")}
    if (
        len(fields) != len(LABELS)
        or set(fields.values()) != set(LABELS)
        or len(pm) != len(rows) - 11
        or pm.empty
    ):
        raise ValueError("Invalid concentration schema or dates")
    if (
        not pm.index.is_monotonic_increasing
        or not (pm.index == pm.index.floor("15min")).all()
        or pm.index.min() < start
        or pm.index.max() >= stop
    ):
        raise ValueError("Unexpected quarter grid")
    q = pd.DataFrame({LABELS[v]: [r.get(k, "") for r in rows[11:]] for k, v in fields.items()})
    q = q.mask(q.eq("")).astype(float)
    if not np.array_equal(q.pm25, pm, equal_nan=True):
        raise ValueError("PM2.5 parser disagreement")
    q["start_ist"] = pm.index
    hourly, _ = aggregate(q)
    index = pd.date_range(start, end=stop, inclusive="left", freq="h").tz_convert(ZONE)
    return hourly[SPECIES].reindex(index)


def inventory(folder, issue):
    directory, receipt = read(folder / "directory.pdf", issue, DIRECTORY["source_url"])
    if hashlib.sha256(directory).hexdigest() != DIRECTORY["sha256"]:
        raise ValueError("CPCB directory changed, review station identities")
    times = {"directory": receipt}
    sites, matched = None, set()
    if (folder / "ogd.json.json").exists():
        data, times["ogd"] = read(folder / "ogd.json", issue, OGD)
        rows = json.loads(data)
        if any(
            datetime.strptime(r["last_update"], "%d-%m-%Y %H:%M:%S").date() != issue.date() for r in rows
        ):
            raise ValueError("Stale OGD station inventory")
        sites, matched = station_matches(rows)
    return times, sites, matched


def observations(folder, issue):
    times, sites, matched = inventory(folder, issue)
    histories = {}
    for sid in NAMES:
        data, times[sid] = read(folder / f"{sid}.xlsx", issue, URL)
        if times[sid] < issue - 3 * HOUR:
            raise ValueError("Workbook predates observation end")
        histories[sid] = workbook(data, sid, issue)
    return histories, times, sites, matched


def bulletins(folder, issue):
    values = {}
    receipts = {}
    for lag in (2, 7):
        day = issue.date() - timedelta(days=lag - 1)
        data, t = read(folder / f"{day}.pdf", issue, f"{BULLETINS}AQI_Bulletin_{day:%Y%m%d}.pdf")
        end = datetime.combine(day, time(16), IST)
        evidence = inspect(data, day.isoformat(), None)
        if evidence["status"] != "national_verified" or end + timedelta(days=1) > issue or t < end:
            raise ValueError(f"Unverified bulletin {day}")
        values[end] = evidence["rows"][0][2]
        receipts[str(day)] = t
    return pd.Series(values, dtype="Int16"), receipts
