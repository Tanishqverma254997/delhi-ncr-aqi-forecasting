"""Read-only operator check of a private issue or downloaded Azure issue directory."""

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from phase4.design import DAILY
from phase6a.contracts import schedule_for
from phase10.operations import timestamp
from phase13a.collect import BASE

from .snapshot import displayable, encode, project


def status(target, folder, now):
    issue = schedule_for(DAILY, target).issue
    local = BASE.parent / "phase14a" / str(target)
    inputs = BASE / str(target) if folder.resolve() == local.resolve() else folder / "inputs"
    meta = inputs / "verified.json"
    if not meta.exists():
        if now >= issue - timedelta(minutes=10):
            raise ValueError("Missing pre-issue checkpoint")
        return "pending"
    key = json.loads(meta.read_bytes())
    verified = timestamp(key["verified_utc"])
    if (
        timestamp(key["issue"]) != issue
        or key["target"] != str(target)
        or verified >= issue
        or verified > now
        or not key["stations"]
    ):
        raise ValueError("Invalid verification")
    path = folder / "forecast.v2.json"
    if not path.exists():
        if now >= issue + timedelta(minutes=5):
            raise ValueError("Missing private forecast")
        return "verified"
    doc = project((inputs / "forecast.v1.json").read_bytes(), key, target)
    if path.read_bytes() != encode(doc) or not displayable(doc, now):
        raise ValueError("Early, expired or changed forecast")
    return f"ready {len(key['stations'])} stations"


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("target", type=date.fromisoformat)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    print(status(args.target, args.directory, datetime.now(UTC)))
