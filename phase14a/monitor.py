"""One independent, read-only pilot check. No scheduler or notification service."""

import argparse
import json
import logging
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import UUID

import requests

from phase4.design import DAILY
from phase6a.contracts import schedule_for
from phase10.operations import timestamp
from phase13a.trial import START_BEFORE

from .check import status
from .job import diagnostic

FILES = ("inputs/verified.json", "inputs/forecast.v1.json", "forecast.v2.json")


def assess(target, now, runs, folder, lock_time=None):
    issue = schedule_for(DAILY, target).issue
    start = issue - START_BEFORE
    starts = sorted((timestamp(r["startTime"]), r["status"]) for r in runs if r.get("startTime"))
    attempts = [
        (t, state) for t, state in starts if start <= t <= now and t < issue + timedelta(hours=2)
    ]
    alerts = []
    if now >= start + timedelta(minutes=5) and not attempts:
        alerts.append("missing_execution")
    if attempts and attempts[0][0] > start + timedelta(minutes=5):
        alerts.append("late_execution")
    if attempts and attempts[-1][1] not in ("Running", "Succeeded", "Processing", "Pending"):
        alerts.append("execution_failed_or_unknown")
    if lock_time is not None and (
        now - lock_time >= timedelta(hours=1)
        or (attempts and attempts[-1][1] in ("Failed", "Succeeded", "Stopped"))
    ):
        alerts.append("inspect_lock")
    if now >= issue - timedelta(minutes=10) and not (folder / FILES[0]).exists():
        alerts.append("missing_verification")
    if now >= issue + timedelta(minutes=5):
        for path, code in zip(FILES[1:], ("missing_original", "missing_forecast"), strict=True):
            if not (folder / path).exists():
                alerts.append(code)
    try:
        state = status(target, folder, now)
        if state.startswith("ready") and not json.loads((folder / FILES[2]).read_bytes()).get(
            "generated_at"
        ):
            alerts.append("unknown_generation")
    except (ValueError, KeyError, TypeError, FileNotFoundError, AttributeError, OverflowError):
        state = "unavailable"
        if not any(
            a in alerts for a in ("missing_verification", "missing_forecast", "missing_original")
        ):
            alerts.append("invalid_or_expired_output")
    return dict(target=str(target), attempts=len(attempts), state=state, alerts=alerts)


def executions(credential, subscription, group):
    prefix = (
        f"https://management.azure.com/subscriptions/{subscription}/resourceGroups/"
        f"{quote(group, safe='')}/providers/Microsoft.App/jobs/delhi-forecast/executions"
    )
    url = prefix + "?api-version=2025-01-01"
    token = credential.get_token("https://management.azure.com/.default").token
    while url:
        if not url.startswith("https://management.azure.com/"):
            raise ValueError("Unexpected ARM endpoint")
        response = requests.get(
            url, headers={"Authorization": "Bearer " + token}, timeout=20, allow_redirects=False
        )
        response.raise_for_status()
        page = response.json()
        for item in page["value"]:
            yield item["properties"]
        url = page.get("nextLink")


def inspect(store, target, runs):
    prefix = f"{target}/"
    blobs = {b.name.removeprefix(prefix): b for b in store.list_blobs(name_starts_with=prefix)}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "inputs").mkdir()
        for name in FILES:
            if name in blobs:
                if blobs[name].size > 65536:
                    raise ValueError("Unexpected output size")
                (folder / name).write_bytes(store.download_blob(prefix + name).readall())
        lock = blobs.get("run.lock")
        result = assess(target, datetime.now(UTC), runs, folder, lock.last_modified if lock else None)
    failures = [b for name, b in blobs.items() if re.fullmatch(r"failures/[0-9a-f]{32}\.json", name)]
    if failures:
        last = max(failures, key=lambda b: b.last_modified)
        event = json.loads(store.download_blob(last.name, length=2048).readall())
        # Treat remote diagnostics as untrusted. Only surface known stages and HTTP codes.
        if event.get("stage") in {
            "identity",
            "release",
            "lock",
            "unlock",
            "restore",
            "secret",
            "preflight",
            "bulletins",
            "weather",
            "stations",
            "ogd",
            "verification",
            "wait",
            "inference",
            "batch_checkpoint",
            "output_checkpoint",
            "projection",
        }:
            result["last_failure_stage"] = event["stage"]
        if type(event.get("http")) is int and 400 <= event["http"] < 600:
            result["last_http_status"] = event["http"]
        result["last_failure_at"] = last.last_modified.isoformat()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=date.fromisoformat)
    parser.add_argument("subscription", type=UUID)
    parser.add_argument("group")
    parser.add_argument("account")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    stage = "authentication"
    try:
        from azure.identity import AzureCliCredential
        from azure.storage.blob import ContainerClient

        if not re.fullmatch("[a-z0-9]{3,24}", args.account):
            raise ValueError("Invalid private account")
        credential = AzureCliCredential(subscription=str(args.subscription))
        stage = "execution_history"
        runs = list(executions(credential, args.subscription, args.group))
        stage = "private_outputs"
        with ContainerClient(
            f"https://{args.account}.blob.core.windows.net", "issues", credential=credential
        ) as store:
            result = inspect(store, args.target, runs)
    except Exception as exc:
        print(json.dumps(diagnostic(args.target, stage, exc)))
        return 2
    print(json.dumps(result))
    return int(bool(result["alerts"]))


if __name__ == "__main__":
    sys.exit(main())
