"""Reconcile the original issue without calling predict or changing any source file."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime
from zipfile import ZIP_DEFLATED, ZipFile

from phase2.common import ROOT, digest
from phase4.design import HOURLY
from phase6a.contracts import IST
from phase6a.final import FinalModels
from phase10.operations import timestamp
from phase13a.collect import BASE, NAMES
from phase13a.trial import DELAY, schemas, verified

from .snapshot import encode, once, project

TARGET = date(2026, 12, 16)
SOURCE = BASE / str(TARGET)
PRIVATE = ROOT / "data/phase14a" / str(TARGET)
BUNDLE = ROOT / "data/serving/phase10/phase10a-v1"
PINS = {
    "forecast.v1.json": "7df63b568d478b3413a1165aa990d984e6469cd0877763aea00dea4c02626156",
    "verified.json": "ec19f220ec796059ebc3f748990b73e8e84a640d4c055479290edb54d56a5d7b",
    "batch-6e3776b10b7f98bca87cf8781db8556d5d8bb495322b770ea7b5e8d850bd4012.db": "9a69764f45374a6b533191785e62c96fd194a403ce4627d74719931cd51e9dc4",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def original():
    raw = (SOURCE / "forecast.v1.json").read_bytes()
    stamp = (SOURCE / "verified.json").read_bytes()
    for name, body in (("forecast.v1.json", raw), ("verified.json", stamp)):
        require(hashlib.sha256(body).hexdigest() == PINS[name], name)
    return project(raw, json.loads(stamp), TARGET)


def inspect():
    doc = original()
    models, sha = schemas()
    FinalModels(BUNDLE, sha, DELAY)
    inputs, key = verified(SOURCE, TARGET, models, sha)
    saved = json.loads((SOURCE / "verified.json").read_bytes())
    done = timestamp(saved.pop("verified_utc"))
    latest = max(inputs.receipts.values())
    require(saved == key and latest <= done < inputs.issue, "Verification mismatch")
    (db,) = SOURCE.glob("batch-*.db")
    require(digest(db) == PINS[db.name], "Batch changed")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        require(conn.execute("PRAGMA integrity_check").fetchone() == ("ok",), "SQLite integrity")
        ((state, report, snapshot),) = conn.execute("SELECT state,report,snapshot FROM issues")
    report = json.loads(report)
    result = report["result"]
    require(
        state == report["status"] == "completed"
        and not any(json.loads(snapshot)["missing"].values())
        and result["inputs_sha256"] == db.stem[6:]
        and result["manifest_sha256"] == sha
        and result["target"] == str(TARGET)
        and timestamp(result["latest_receipt"]) == latest
        and result["issue"] == key["issue"]
        and result["delay"] == DELAY
        and round(result["daily_aqi"], 2) == doc["aqi"]["value"],
        "Batch binding",
    )
    pm = doc["pm25"]["stations"]
    rows = result["hourly_pm25_ug_m3"]
    require(len(rows) == 24 * len(pm) == 600, "Station hours")
    from phase6a.contracts import schedule_for

    grid = schedule_for(HOURLY, TARGET)
    expected = {
        (s, start.isoformat()): x for s in pm for start, x in zip(grid.starts, pm[s], strict=True)
    }
    for row in rows:
        require(expected.pop((row["station"], row["start_ist"])) == round(row["value"], 2), "PM2.5")
    joined, coverage = inputs.project(DELAY, models)
    x = joined[HOURLY][models["hourly_point_3h"]["features"]]
    omitted = {}
    for sid in sorted(NAMES.keys() - pm.keys()):
        frame = x.loc[x.station_id == sid]
        h = inputs.histories[sid]
        omitted[sid] = {
            "station": NAMES[sid],
            "identity_verified": sid in inputs.matched,
            "missing_features": list(frame.columns[frame.isna().any()]),
            "valid_hours_last_24": h.tail(24).count().to_dict(),
            "missing_pm25_offsets_hours": [k for k in (0, 6, 24, 168) if h.pm25.isna().iloc[-1 - k]],
        }
    files = {name: SOURCE / name for name in PINS}
    receipts = {}
    for meta in SOURCE.glob("*.*.json"):
        if meta.name in PINS:
            continue
        r = json.loads(meta.read_bytes())
        name = r["file"]
        require(meta.name == name + ".json" and timestamp(r["received"]) <= done, "Receipt")
        files[name], files[meta.name] = SOURCE / name, meta
        receipts[name] = r["received"]
    require(len(receipts) == 56, "Transfer inventory")
    for file in BUNDLE.iterdir():
        if file.is_file() and file.suffix in (".ubj", ".json"):
            files["models/" + file.name] = file
    manifest = {
        "target": str(TARGET),
        "issue": doc["issue"],
        "verified": done.astimezone(IST).isoformat(),
        "last_receipt": latest.astimezone(IST).isoformat(),
        "original_file_mtime_ist": datetime.fromtimestamp(
            files["forecast.v1.json"].stat().st_mtime, IST
        ).isoformat(),
        "release": sha,
        "receipt_digest": key["receipts"],
        "receipts": receipts,
        "source_files": {
            n: {"sha256": digest(p), "bytes": p.stat().st_size} for n, p in sorted(files.items())
        },
        "stations": sorted(pm),
        "station_hours": len(rows),
        "omitted": omitted,
        "city_pm25_contributors": coverage["city_pm25_count"],
        "aqi": doc["aqi"],
    }
    return doc, manifest, files


def archive():
    doc, manifest, files = inspect()
    path = PRIVATE / "evidence.zip"
    PRIVATE.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temp = path.with_suffix(".part")
        with ZipFile(temp, "w", ZIP_DEFLATED) as z:
            for name, source in files.items():
                z.write(source, name)
            z.writestr("audit.json", encode(manifest))
        temp.replace(path)
    with ZipFile(path) as z:
        require(
            set(z.namelist()) == set(files) | {"audit.json"} and z.read("audit.json") == encode(manifest),
            "Archive inventory",
        )
        for name, spec in manifest["source_files"].items():
            require(hashlib.sha256(z.read(name)).hexdigest() == spec["sha256"], name)
    once(PRIVATE / "evidence.sha256", digest(path).encode())
    once(PRIVATE / "audit.json", encode(manifest))
    once(PRIVATE / "forecast.v2.json", encode(doc))
    print("Verified", len(files), "files,", path.stat().st_size, "archived bytes", digest(path))
    print("City contributors", manifest["city_pm25_contributors"], "omitted", len(manifest["omitted"]))


if __name__ == "__main__":
    archive()
