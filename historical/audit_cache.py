"""Check local inputs without downloading or changing a completed verification."""

import hashlib
import json
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import pyarrow.parquet as pq

from station_sources import D, INV, P, PILOT, ROOT, V, source
from phase2.common import POLICY_PATH, digest


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def commit_json(path, data):
    text = json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"
    tmp = path.with_suffix(".writing")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def candidates():
    assert digest(P / "labels.parquet") == INV["bulletin_parquet_sha256"]
    df = pq.read_table(
        P / "labels.parquet",
        columns=["date", "aqi"],
        filters=[
            ("city", "=", "Delhi"),
            ("date", ">=", pd.Timestamp("2016-01-01")),
            ("date", "<", pd.Timestamp("2026-01-01")),
        ],
    ).to_pandas()
    assert df.date.is_unique and df.aqi.between(0, 500).all()
    result = dict(zip(df.date.dt.strftime("%Y-%m-%d"), df.aqi.astype(int)))
    f = D / "candidates.json"
    if f.exists():
        assert read_json(f) == result
    else:
        commit_json(f, result)
    return result


def git_blob(path):
    b = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\x00" + b).hexdigest()


def main():
    labels = candidates()
    assert digest(POLICY_PATH) == PILOT["policy_sha256"]
    v1 = read_json(ROOT / "phase2/manifests/release.json")
    assert v1 == read_json(V / "manifest.json")
    checks = {V / p: h for p, h in v1["files"].items()}
    for p, h in PILOT["cache_sha256"].items():
        checks[P / p] = h
    for entry in INV["vonter"]:
        path = source(entry["year"])
        if path.exists():
            checks[path] = entry["github_digest"].split(":")[-1]
    for folder in [D / "pdf", D / "archive"]:
        for p in folder.rglob("*.json"):
            m = read_json(p)
            if m.get("sha256"):
                path = p.with_suffix("")
                assert path.stat().st_size == m["bytes"], str(path)
                checks[path] = m["sha256"]
    tree = read_json(D / "tree.json")
    assert (
        tree["sha"] == PILOT["early_reference_archive"].get("commit", tree["sha"])
        and not tree["truncated"]
    )
    blobs = {
        item["path"]: item["sha"] for item in tree["tree"] if item["type"] == "blob"
    }

    def verify(item):
        path, h = item
        assert digest(path) == h, f"Hash mismatch: {path}"
        if path.suffix == ".csv" and (D / "archive") in path.parents:
            assert git_blob(path) == blobs[path.relative_to(D / "archive").as_posix()]

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(verify, checks.items()))
    for f in (D / "pdf_checks").glob("*.json"):
        m = read_json(f)
        assert m["sha256"] == checks[ROOT / m["source_file"]] and m[
            "candidate"
        ] == labels.get(m["date"]), str(f)
    print(
        "Validated",
        len(checks),
        "files, including",
        len(v1["files"]),
        "v1 partitions,",
        len(labels),
        "candidates",
        flush=True,
    )
    commit_json(
        D / "integrity.json",
        {
            "sha256": {p.relative_to(ROOT).as_posix(): h for p, h in checks.items()},
            "frozen_policy_sha256": digest(POLICY_PATH),
            "candidate_days": len(labels),
        },
    )


if __name__ == "__main__":
    main()
