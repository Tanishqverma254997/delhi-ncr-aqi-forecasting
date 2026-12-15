"""One private 22:00 IST issue, with restart-safe preflight and local JSON output."""

import argparse
import hashlib
import json
import math
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta

from phase2.common import ROOT
from phase3a.features import MIN_CITY_STATIONS
from phase4.design import DAILY, HOURLY
from phase6a.contracts import IST, schedule_for
from phase10.operations import normalize, timestamp

from .batch import Inputs
from .collect import BASE, NAMES, Collector
from .cpcb import bulletins, inventory
from .features import calendar, schemas

SOURCES = ("bulletins", "weather", "ogd", "stations")
DELAY = 3
START_BEFORE = timedelta(minutes=45)


def now():
    return datetime.now(UTC)


def wait_until(when):
    while (seconds := (when - now()).total_seconds()) > 0:
        time.sleep(min(seconds, 60))


@contextmanager
def exclusive(folder):
    # OS releases the SQLite lock on crash. Phase 10 uses its own durable database.
    with closing(sqlite3.connect(folder / "trial.lock.db", timeout=0)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def atomic(path, obj, deadline):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False), encoding="utf-8"
    )
    if now() >= deadline:
        raise ValueError("Missed write deadline")
    temp.replace(path)


def check(folder, target, sha):
    from phase6a.final import FinalModels

    calendar(target)
    FinalModels(ROOT / "data/serving/phase10/phase10a-v1", sha, DELAY)
    issue = schedule_for(DAILY, target).issue
    if not (folder / "ogd.json.json").exists():
        from dotenv import dotenv_values

        if not (os.getenv("CPCB_API_KEY") or dotenv_values(ROOT / ".env").get("CPCB_API_KEY")):
            raise ValueError("Missing OGD inventory key")
    elif (folder / "directory.pdf.json").exists():
        times, sites, matched = inventory(folder, issue)
        if max(times.values()) >= issue or len(matched) < MIN_CITY_STATIONS:
            raise ValueError("No timely verified station inventory")
        print(f"{len(matched)}/{len(NAMES)} model stations matched across {sites} OGD sites", flush=True)
    if (folder / f"{target - timedelta(days=2)}.pdf.json").exists() and (
        folder / f"{target - timedelta(days=7)}.pdf.json"
    ).exists():
        _, times = bulletins(folder, issue)
        if max(times.values()) >= issue:
            raise ValueError("Late bulletin receipt")
        print("Both national bulletin lags verified", flush=True)
    print("Calendar and frozen model release checked", flush=True)


def binding(folder, data, sha, stations):
    # Inputs.load rechecks every payload against these sidecars. Pin the sidecars
    # as well, so a later replacement cannot silently create a second batch.
    digest = hashlib.sha256()
    for path in sorted(folder.glob("*.*.json")):
        if path.name.endswith((".pdf.json", ".xlsx.json", ".grib2.json", ".json.json")):
            digest.update(path.read_bytes())
    return {
        "issue": data.issue.isoformat(),
        "target": str(data.target),
        "release": sha,
        "delay": DELAY,
        "receipts": digest.hexdigest(),
        "stations": stations,
    }


def verified(folder, target, models, sha):
    data = Inputs.load(folder, target)
    if data.inventory is None or max(data.receipts.values()) >= data.issue:
        raise ValueError("Missing inventory or late source")
    _, coverage = data.project(DELAY, models)
    stations = coverage["matched_and_complete"]
    if not stations or coverage["daily_missing"]:
        raise ValueError("Incomplete point inputs")
    for source, provider in zip(("pollution", "weather"), data.providers(DELAY, stations), strict=True):
        records = normalize(provider(data.issue, timeout=15), source, data.issue, DELAY, stations)
        times = (
            (data.issue - timedelta(hours=DELAY),)
            if source == "pollution"
            else schedule_for(HOURLY, target).starts
        )
        if any((sid, t) not in records for sid in stations for t in times):
            raise ValueError("Incomplete station coverage")
    return data, binding(folder, data, sha, stations)


def prepare(folder, target, models, sha, *, checkpoint=None, stage=None):
    issue = schedule_for(DAILY, target).issue
    path = folder / "verified.json"
    if path.exists():
        saved = json.loads(path.read_bytes())
        data, key = verified(folder, target, models, sha)
        stamp = timestamp(saved.pop("verified_utc"))
        if saved != key or not max(data.receipts.values()) <= stamp < issue or stamp > now():
            raise ValueError("Checkpoint does not match verified inputs")
        return data, key

    if now() >= issue:
        raise ValueError("No pre-issue verification checkpoint")
    collector = Collector(folder, issue, deadline=issue, checkpoint=checkpoint)
    for source in SOURCES:
        if stage:
            stage(source)
        for attempt in range(2):
            try:
                collector.collect(source)
                break
            except (ConnectionError, TimeoutError):
                if attempt or now() + timedelta(minutes=2) >= issue:
                    raise
                time.sleep(120)
    if stage:
        stage("verification")
    data, key = verified(folder, target, models, sha)
    atomic(path, {**key, "verified_utc": now().isoformat()}, issue)
    if checkpoint:
        checkpoint(folder)
    print("Verified inputs for", len(key["stations"]), "stations", flush=True)
    return data, key


def compact(report, key):
    """Only complete, in-range point predictions can enter the website file."""
    target = date.fromisoformat(key["target"])
    day = schedule_for(DAILY, target)
    grid = schedule_for(HOURLY, target)
    result = report["result"]
    if (
        report["status"] != "completed"
        or result["status"] != "private_experiment"
        or not report["issue"] == result["issue"] == key["issue"] == day.issue.isoformat()
        or result["target"] != key["target"]
        or result["delay"] != DELAY
        or result["manifest_sha256"] != key["release"]
        or timestamp(result["latest_receipt"]) >= day.issue
        or not day.issue <= now() < grid.starts[0]
    ):
        raise ValueError("Invalid or expired issue")

    def number(v):
        if type(v) not in (float, int) or not math.isfinite(v) or v < 0:
            raise ValueError("Invalid prediction")
        return v

    aqi = number(result["daily_aqi"])
    sites = key["stations"]
    if aqi > 500 or not sites or len(set(sites)) != len(sites) or not set(sites) <= NAMES.keys():
        raise ValueError("Invalid AQI or station inventory")
    groups = {s: [] for s in sites}
    for row in result["hourly_pm25_ug_m3"]:
        group = groups[row["station"]]
        if len(group) >= 24 or timestamp(row["start_ist"]) != grid.starts[len(group)]:
            raise ValueError("Duplicate or misaligned station hour")
        group.append(round(number(row["value"]), 2))
    if any(len(values) != 24 for values in groups.values()):
        raise ValueError("Incomplete PM2.5 day")
    timing = {}
    if "generated_at" in result:
        if not day.issue <= timestamp(result["generated_at"]) <= now() < grid.starts[0]:
            raise ValueError("Invalid generation time")
        timing["generated_at"] = result["generated_at"]
    return {
        "schema": "delhi-forecast/1",
        "experimental": True,
        "target": str(target),
        "issue": day.issue.astimezone(IST).isoformat(),
        **timing,
        "expires": grid.starts[0].isoformat(),
        "model_sha256": key["release"],
        "delay_hours": DELAY,
        "timezone": "Asia/Kolkata",
        "aqi": {
            "value": round(aqi, 2),
            "start": day.starts[0].isoformat(),
            "end": day.ends[0].isoformat(),
        },
        "pm25": {
            "unit": "µg/m³",
            "start": grid.starts[0].isoformat(),
            "step_hours": 1,
            "stations": groups,
        },
    }


def run(target, *, check_only=False, checkpoint=None, stage=None, base=None):
    folder = (base or BASE) / str(target)
    folder.mkdir(parents=True, exist_ok=True)
    issue = schedule_for(DAILY, target).issue
    expiry = schedule_for(HOURLY, target).starts[0]
    models, sha = schemas()
    if now() >= expiry or now().astimezone(IST).date() != issue.astimezone(IST).date():
        raise ValueError("Run on the issue date for tomorrow only")
    with exclusive(folder):
        check(folder, target, sha)
        if check_only:
            return
        print("Collection starts at", (issue - START_BEFORE).astimezone(IST), flush=True)
        wait_until(issue - START_BEFORE)
        if stage:
            stage("verification")
        data, key = prepare(folder, target, models, sha, checkpoint=checkpoint, stage=stage)
        if stage:
            stage("wait")
        wait_until(issue)
        if now() >= expiry:
            raise ValueError("Target already started")
        if stage:
            stage("inference")
        report = data.batch(folder, DELAY, models, sha)
        if stage:
            stage("batch_checkpoint")
        if checkpoint:
            checkpoint(folder)
        output = compact(report, key)
        dest = folder / "forecast.v1.json"
        if dest.exists():
            if json.loads(dest.read_bytes()) != output:
                raise ValueError("Existing forecast differs, refusing replacement")
        else:
            atomic(dest, output, expiry)
        print("Private snapshot verified", dest, flush=True)
        return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=date.fromisoformat)
    parser.add_argument("--check", action="store_true", help="Local preflight only, no waits or requests")
    args = parser.parse_args()
    run(args.target, check_only=args.check)
