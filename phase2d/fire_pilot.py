"""Sample one UTC day per selected FIRMS archive using capped byte ranges."""

import csv
import hashlib
import io
import json
import math
import time
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent / "samples" / "fire_pilot"
BASE = "https://firms.modaps.eosdis.nasa.gov/data/country"
SAMPLES = ((2023, "modis"), (2024, "viirs-snpp"), (2025, "modis"), (2025, "viirs-snpp"))
PROBE = 8192
MAX_RANGE = 256 * 1024
MAX_REQUESTS = 32
REGIONS = {
    "punjab_corridor": (73.5, 30.0, 76.9, 33.0),
    "haryana_ncr_corridor": (74.5, 27.5, 78.0, 30.0),
    "western_rajasthan_corridor": (71.0, 27.0, 74.5, 30.0),
}


def wind_weight(lat, lon, east, north):
    """Positive directional agreement with wind travelling towards Delhi."""
    dx = (77.2 - lon) * math.cos(math.radians((28.6 + lat) / 2))
    dy = 28.6 - lat
    denominator = math.hypot(dx, dy) * math.hypot(east, north)
    return max(0, (dx * east + dy * north) / denominator) if denominator else None


def summarize(rows):
    regions = {}
    for name, (west, south, east, north) in REGIONS.items():
        hits = [
            row for row in rows
            if west <= float(row["longitude"]) < east and south <= float(row["latitude"]) < north
        ]
        radiating = [(row, float(row["frp"])) for row in hits if row["frp"] and float(row["frp"]) >= 0]
        regions[name] = {
            "detections": len(hits),
            "valid_frp_rows": len(radiating),
            "sampled_frp_sum_mw": round(sum(frp for _, frp in radiating), 2) if radiating else None,
            "synthetic_nw_wind_weighted_count": round(sum(
                wind_weight(float(row["latitude"]), float(row["longitude"]), 1, -1) or 0
                for row in hits
            ), 2),
            "synthetic_nw_wind_weighted_frp_mw": round(sum(
                frp * (wind_weight(float(row["latitude"]), float(row["longitude"]), 1, -1) or 0)
                for row, frp in radiating
            ), 2) if radiating else None,
        }
    return regions


def sample(year, sensor):
    url = f"{BASE}/{sensor}/{year}/{sensor}_{year}_India.csv"
    target = f"{year}-11-01"
    next_date = f"{year}-11-02"
    evidence = {"url": url, "utc_date": target, "requests": [], "historical_release_verified": False}
    tick = time.perf_counter()
    etag = None

    def fetch(start, count):
        nonlocal etag
        if not 0 < count <= MAX_RANGE or len(evidence["requests"]) >= MAX_REQUESTS:
            raise ValueError("FIRMS sample budget exceeded")
        headers = {"Range": f"bytes={start}-{start + count - 1}", "Accept-Encoding": "identity"}
        if etag:
            headers["If-Match"] = etag
        with urlopen(Request(url, headers=headers), timeout=15) as response:
            if response.status != 206:
                raise ValueError("FIRMS did not return a partial response")
            content_range = response.headers["Content-Range"]
            span, total = content_range.removeprefix("bytes ").split("/")
            first, last = map(int, span.split("-"))
            if first != start or last != min(start + count, int(total)) - 1:
                raise ValueError(f"Unexpected range {content_range}")
            observed_etag = response.headers["ETag"]
            if not observed_etag or (etag and observed_etag != etag):
                raise ValueError("Archive changed during sampling")
            etag = observed_etag
            data = response.read(count + 1)
            if len(data) != last - first + 1:
                raise ValueError("Incorrect range body length")
            evidence["requests"].append({"range": content_range, "body_bytes": len(data)})
            evidence.update({"etag": etag, "last_modified": response.headers["Last-Modified"], "file_bytes": int(total)})
            return data

    header = fetch(0, PROBE).splitlines()[0].decode()
    date_column = header.split(",").index("acq_date")

    def bracket(day):
        low, high = 0, evidence["file_bytes"] - PROBE
        while high - low > PROBE:
            middle = (low + high) // 2
            probe = fetch(middle, PROBE)
            position = middle + probe.index(b"\n") + 1
            observed = probe.splitlines()[1].decode().split(",")[date_column]
            if observed < day:
                low = position
            else:
                high = position
        return low, high

    first, _ = bracket(target)
    _, last = bracket(next_date)
    start = max(0, first - PROBE)
    body = fetch(start, last + PROBE - start)
    complete = body[body.index(b"\n") + 1:body.rindex(b"\n") + 1].decode()
    rows = list(csv.DictReader(io.StringIO(header + "\n" + complete)))
    dates = [row["acq_date"] for row in rows]
    if dates != sorted(dates) or not dates[0] < target < dates[-1]:
        raise ValueError("Sample window is not bracketed by ordered records")
    rows = [row for row in rows if row["acq_date"] == target]
    # A three-hour latency assumption is illustrative. The archive has no
    # publication timestamp, and this UTC-day sample is not a full 24h lookback.
    before_buffer = [row for row in rows if row["acq_time"].zfill(4) <= "1330"]
    path = ROOT / f"{year}-{sensor}.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=header.split(","), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    evidence.update({
        "archive_versions": dict(Counter(row["version"] for row in rows)),
        "india_rows": len(rows),
        "retrospective_regions_observed_by_1330_utc": summarize(before_buffer),
        "body_bytes": sum(request["body_bytes"] for request in evidence["requests"]),
        "elapsed_seconds": round(time.perf_counter() - tick, 2),
        "sample_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    })
    return evidence


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    results = []
    for year, sensor in SAMPLES:
        results.append(sample(year, sensor))
        (ROOT / "manifest.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
