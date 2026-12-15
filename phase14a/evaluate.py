"""One-issue prospective evaluation. Offline unless explicitly asked to fetch outcomes."""

import argparse
import hashlib
import json
import math
import time
from datetime import UTC, datetime, timedelta

from historical.bulletins import inspect
from phase2.verify import URL
from phase10.operations import fetch, timestamp
from phase13a.collect import BULLETINS, HOUR, download, export_window
from phase13a.cpcb import quarter_hours

from .audit import PINS, PRIVATE, TARGET, original, require
from .snapshot import encode, once


def evidence(folder, name, url, body, end, parse, collect):
    path = folder / name
    meta = folder / (name + ".json")
    if datetime.now(UTC) < end:
        return None
    if not meta.exists():
        if not collect:
            return None
        require(not path.exists(), "Unreceipted outcome requires review")

        def request(_, *, timeout):
            time.sleep(2)
            return download(url, body, timeout), datetime.now(UTC)

        raw, received = fetch(request, end)
        parse(raw)
        once(path, raw)
        once(
            meta,
            encode(
                {
                    "file": name,
                    "url": url,
                    "request": body,
                    "received": received.isoformat(),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "bytes": len(raw),
                }
            ),
        )
    raw, r = path.read_bytes(), json.loads(meta.read_bytes())
    require(
        r["file"] == name
        and r["url"] == url
        and end <= timestamp(r["received"]) <= datetime.now(UTC)
        and r["sha256"] == hashlib.sha256(raw).hexdigest()
        and r["bytes"] == len(raw),
        "Invalid outcome evidence",
    )
    if body:
        require(
            all(r["request"][k] == v for k, v in body.items() if k not in ("reportDate", "reportTime")),
            "Wrong station or time window",
        )
    return parse(raw)


def metrics(errors):
    n = len(errors)
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "mae": sum(map(abs, errors)) / n,
        "bias": sum(errors) / n,
        "rmse": math.sqrt(sum(e * e for e in errors) / n),
    }


def score(doc, aqi, observations):
    pm = doc["pm25"]
    start = datetime.fromisoformat(pm["start"])
    errors, stations, pairs = [], {}, []
    require(observations.keys() <= pm["stations"].keys(), "Unexpected site")
    for sid, values in pm["stations"].items():
        local = []
        for i, value in enumerate(values):
            hour = start + i * HOUR
            observed = observations.get(sid, {}).get(hour)
            if observed is None:
                continue
            require(math.isfinite(observed) and observed >= 0, "Invalid observed concentration")
            err = value - observed
            local.append(err)
            pairs.append([sid, hour.isoformat(), value, observed, err])
        errors.extend(local)
        stations[sid] = metrics(local)
    city = None
    if aqi is not None:
        err = doc["aqi"]["value"] - aqi
        city = {"observed": aqi, "error": err, "absolute_error": abs(err)}
    return {
        "source_sha256": doc["source_sha256"],
        "target": doc["target"],
        "aqi": city,
        "expected": 24 * len(stations),
        "pm25": metrics(errors),
        "by_station": stations,
        "columns": ["station", "start_ist", "forecast", "observed", "error"],
        "pairs": pairs,
    }


def evaluate(collect=False):
    doc = original()
    folder = PRIVATE / "outcomes"

    def bulletin(raw):
        parsed = inspect(raw, str(TARGET), None)
        require(parsed["status"] == "national_verified", "Bulletin requires review")
        return parsed["rows"][0][2]

    name = f"AQI_Bulletin_{TARGET:%Y%m%d}.pdf"
    aqi = evidence(folder, name, BULLETINS + name, None, timestamp(doc["aqi"]["end"]), bulletin, collect)
    start = datetime.fromisoformat(doc["pm25"]["start"])
    end = start + timedelta(days=1)
    observations = {}
    if datetime.now(UTC) >= end:
        for sid in doc["pm25"]["stations"]:
            body = export_window(sid, start, end)

            def read_day(raw, station=sid):
                return quarter_hours(raw, station, start, end).pm25.dropna().to_dict()

            hours = evidence(folder, sid + ".xlsx", URL, body, end, read_day, collect)
            if hours is not None:
                observations[sid] = hours
    result = score(doc, aqi, observations)
    require(result["source_sha256"] == PINS["forecast.v1.json"], "Wrong issue")
    if aqi is not None or observations:
        result["outcome_receipts"] = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.json"))
        }
        body = encode(result)
        once(PRIVATE / "scores" / (hashlib.sha256(body).hexdigest() + ".json"), body)
    print(json.dumps({k: result[k] for k in ("target", "aqi", "expected", "pm25")}))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fetch", action="store_true", help="One approved CPCB retrieval of closed windows only"
    )
    evaluate(parser.parse_args().fetch)
