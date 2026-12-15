"""Private, versioned projection for a date-addressed static dashboard."""

import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path

from phase4.design import DAILY, HOURLY
from phase6a.contracts import IST, schedule_for
from phase10.operations import timestamp
from phase13a.collect import NAMES
from phase13a.features import schemas


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def once(path, content):
    """Never refresh the timestamp of an existing immutable artifact."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"Refusing to replace {path.name}")
        return
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_bytes(content)
    temp.replace(path)


def project(raw, key, target):
    """v1 expiry was a tomorrow-only display cutoff. Never change that issue's bytes."""
    v = json.loads(raw)
    day = schedule_for(DAILY, target)
    grid = schedule_for(HOURLY, target)
    midnight = grid.starts[0]
    _, sha = schemas()
    issued = day.issue.astimezone(IST).isoformat()
    aqi, pm = v["aqi"], v["pm25"]
    sites = pm["stations"]

    def valid(x):
        return type(x) in (float, int) and math.isfinite(x) and x >= 0

    if not (
        v["schema"] == "delhi-forecast/1"
        and v["experimental"] is True
        and v["target"] == key["target"] == str(target)
        and v["issue"] == issued
        and key["issue"] == day.issue.isoformat()
        and v["model_sha256"] == key["release"] == sha
        and v["delay_hours"] == key["delay"] == 3
        and v["timezone"] == "Asia/Kolkata"
        and aqi["start"] == day.starts[0].isoformat()
        and aqi["end"] == day.ends[0].isoformat()
        and valid(aqi["value"])
        and aqi["value"] <= 500
        and v["expires"] == pm["start"] == midnight.isoformat()
        and pm["unit"] == "µg/m³"
        and pm["step_hours"] == 1
        and sites
        and sorted(sites) == key["stations"]
        and sites.keys() <= NAMES.keys()
        and all(
            isinstance(row, list) and len(row) == 24 and all(map(valid, row)) for row in sites.values()
        )
    ):
        raise ValueError("Invalid issued point snapshot")
    # Preserve exact legacy projections. No clock can be inferred from file times.
    timing = {}
    if "generated_at" in v:
        generated = timestamp(v["generated_at"])
        if not day.issue <= generated < midnight:
            raise ValueError("Generation outside issue window")
        timing = {
            "scheduled_issue_at": issued,
            "generated_at": generated.astimezone(IST).isoformat(),
            "published_at": None,
        }
    return {
        "schema": "delhi-forecast/2",
        "experimental": True,
        "target": str(target),
        "issue": issued,
        **timing,
        "expires": (midnight + timedelta(days=1)).isoformat(),
        "timezone": "Asia/Kolkata",
        "model_sha256": sha,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "delay_hours": 3,
        "trained_stations": len(NAMES),
        "aqi": {k: aqi[k] for k in ("start", "end", "value")},
        "pm25": {
            "unit": pm["unit"],
            "start": pm["start"],
            "step_hours": 1,
            "stations": sites,
            "names": {s: NAMES[s] for s in sites},
        },
    }


def displayable(snapshot, now):
    if now.utcoffset() is None:
        raise ValueError("Missing time zone")
    return (
        timestamp(snapshot["issue"])
        <= timestamp(snapshot.get("generated_at", snapshot["issue"]))
        <= now
        < timestamp(snapshot["expires"])
    )
