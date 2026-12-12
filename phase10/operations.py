"""Issue-level checkpointing for normalized, externally verified provider responses."""
import argparse
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import logging
import math
from pathlib import Path
import sqlite3
import time
from typing import Protocol

from phase6a.contracts import schedule_for
from phase4.design import HOURLY

LOG = logging.getLogger("aqi.issues")
HOUR = timedelta(hours=1)


class Provider(Protocol):
    def __call__(self, issue: datetime, *, timeout: float) -> list[dict]:
        """Return normalized records with event and receipt timestamps."""
        ...


def fetch(provider: Provider, issue):
    for attempt in range(3):
        try:
            return provider(issue, timeout=15)
        except (TimeoutError, ConnectionError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Timestamp must include UTC offset")
    return parsed.astimezone(timezone.utc)


def normalize(records, source, issue, delay, stations):
    """Only accept records known by issue and applicable to the requested snapshot."""
    data = {}
    for record in records:
        station = record["station"]
        if station not in stations:
            raise ValueError("Unknown station")
        valid = timestamp(record["valid"])
        received = timestamp(record["received"])
        values = record["values"]
        if not values or not isinstance(values, dict) or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
            raise ValueError("Expected finite measurements")
        if received > issue or (valid - issue) % HOUR:
            raise ValueError("Late receipt or misaligned hour")
        if source == "pollution":
            if valid > received or valid > issue - delay * HOUR or values["pm25"] < 0:
                raise ValueError("Invalid observation or cutoff")
        elif source == "weather":
            init = timestamp(record["init"])
            if (init != issue.replace(hour=6, minute=0) or received < init
                    or not issue - 6 * HOUR <= valid <= issue + 25 * HOUR):
                raise ValueError("Unexpected weather cycle or horizon")
        else:
            raise ValueError("Unknown source")
        key = (station, valid)
        payload = dict(values=values, received=received.isoformat())
        if key in data and data[key] != payload:
            raise ValueError("Conflicting duplicate record")
        data[key] = payload
    return data


def run_issue(db, target, delay, stations, pollution: Provider, weather: Provider, *, forecast=None):
    """A forecast callback must be pure. Only a committed transaction publishes its result."""
    if delay not in (3, 6) or not stations or len(stations) != len(set(stations)):
        raise ValueError("Expected a unique station inventory and a 3h or 6h delay")
    schedule = schedule_for(HOURLY, target)
    issue = schedule.issue
    if issue > datetime.now(timezone.utc):
        raise ValueError("Issue time has not arrived")
    key = json.dumps([issue.isoformat(), delay, sorted(stations)])
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db, timeout=30)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS issues (id TEXT PRIMARY KEY, state TEXT, snapshot TEXT, report TEXT)")
        try:
            conn.execute("BEGIN IMMEDIATE")
            saved = conn.execute("SELECT state,snapshot,report FROM issues WHERE id=?", (key,)).fetchone()
            if saved and (saved[0] == "completed" or forecast is None):
                return json.loads(saved[2])
            if saved:
                snapshot = json.loads(saved[1])
            else:
                snapshot = {}
                missing = {}
                for source, provider in (("pollution", pollution), ("weather", weather)):
                    rows = normalize(fetch(provider, issue), source, issue, delay, stations)
                    expected = ([issue - delay * HOUR] if source == "pollution" else schedule.starts)
                    missing[source] = sum((sid, hour) not in rows for sid in stations for hour in expected)
                    snapshot[source] = [dict(station=sid, valid=hour.isoformat(), **values)
                                        for (sid, hour), values in sorted(rows.items())]
                if any(missing.values()):
                    raise ValueError(f"Incomplete station coverage: {missing}")
                snapshot.update(issue=issue.isoformat(), delay=delay, missing=missing,
                                weather_init=issue.replace(hour=6, minute=0).isoformat())
                report = dict(issue=issue.isoformat(), status="staged", missing=missing)
                conn.execute("INSERT INTO issues VALUES (?,?,?,?)",
                             (key, "staged", json.dumps(snapshot), json.dumps(report)))
                conn.commit()
                LOG.info(json.dumps(report))
                if forecast is None:
                    return report
                # Reacquire ownership after the durable staging checkpoint.
                conn.execute("BEGIN IMMEDIATE")
                state, receipt = conn.execute("SELECT state,report FROM issues WHERE id=?", (key,)).fetchone()
                if state == "completed":
                    return json.loads(receipt)
            result = forecast(snapshot)
            if not result:
                raise ValueError("Empty forecast")
            report = dict(issue=issue.isoformat(), status="completed", result=result)
            conn.execute("UPDATE issues SET state='completed', report=? WHERE id=?",
                         (json.dumps(report, allow_nan=False), key))
            conn.commit()
            LOG.info(json.dumps(dict(issue=issue.isoformat(), status="completed")))
            return report
        except Exception as exc:
            conn.rollback()
            LOG.error(json.dumps(dict(issue=issue.isoformat(), status="failed", error=type(exc).__name__)))
            raise


def local_source(path):
    def read(issue, *, timeout):
        batch = json.loads(path.read_bytes())
        if timestamp(batch["issue"]) != issue:
            raise ValueError("Batch issue mismatch")
        return batch["records"]
    return read


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=date.fromisoformat, required=True)
    parser.add_argument("--delay", type=int, choices=[3, 6], default=3)
    parser.add_argument("--station", action="append", required=True)
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--database", type=Path, default=Path("data/operations/issues.db"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(json.dumps(run_issue(args.database, args.target, args.delay, args.station,
                               local_source(args.inbox / "pollution.json"),
                               local_source(args.inbox / "weather.json"))))
