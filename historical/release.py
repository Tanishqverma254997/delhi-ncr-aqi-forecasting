"""Build deterministic per-station partitions, verify final hours and publish by directory rename."""

import calendar
import shutil
import sys
from datetime import date
from unittest.mock import patch
import pandas as pd
from audit_cache import commit_json, read_json
from station_sources import D, P, ROOT, V, INV, PILOT, OLD, archived, source
from phase2 import common, verify
from phase2.build import aggregate, valid_stamps, parquet
from phase2.common import SPECIES, ZONE, digest, local_start, POLICY_PATH

BASE = D.parent
VERSION = "observations_v2"
RULE = common.POLICY["verification"]
V1 = read_json(ROOT / "phase2/manifests/release.json")
SEASONS = {
    12: "winter",
    1: "winter",
    2: "winter",
    3: "pre_monsoon",
    4: "pre_monsoon",
    5: "pre_monsoon",
    6: "monsoon",
    7: "monsoon",
    8: "monsoon",
    9: "monsoon",
    10: "post_monsoon",
    11: "post_monsoon",
}


def checked(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Checksum mismatch {path}")
    return path


def publish(stage, final, manifest):
    if final.exists():
        if read_json(final / "manifest.json") != manifest:
            raise ValueError("Immutable release differs")
        for f, h in manifest["files"].items():
            checked(final / f, h)
        return
    for f, h in manifest["files"].items():
        checked(stage / f, h)
    commit_json(stage / "manifest.json", manifest)
    stage.rename(final)


def quarters(grp, g):
    q = grp.sort_values("source_row").copy()
    if set(q.station) != {g["name"]} or set(q.City) != {"Delhi"}:
        raise ValueError("identity changed")
    q["source_file"] = source(g["year"]).name
    q["timestamp_valid"] = valid_stamps(q.source_timestamp)
    q["duplicate_key"] = q.duplicated(["station_id", "source_timestamp"], keep=False)
    q["mapping"] = g["mapping"]
    q["start_ist"] = local_start(q.source_timestamp, g["mapping"]).where(
        q.timestamp_valid
    )
    q["start_utc"] = q.start_ist.dt.tz_convert("UTC")
    q["end_ist"] = q.start_ist + pd.Timedelta(minutes=15)
    q["end_utc"] = q.end_ist.dt.tz_convert("UTC")
    q["available_at_utc"] = pd.Series(
        pd.NaT, index=q.index, dtype="datetime64[ns, UTC]"
    )
    return q


def confirmation(g, out):
    sid, year = g["id"], g["year"]
    if g["decision_source"] == "phase2a":
        return next(
            c for c in V1["confirmation"] if (c["id"], c["year"]) == (sid, year)
        )
    r = next(r for r in g["samples"] if r.get("role") == "confirmation")
    origin = r.get("origin", r.get("file"))
    if origin.startswith("pradushan-") or origin.endswith(".csv"):
        path = origin.removeprefix("pradushan-")
        if "/" not in path:
            path = path[:4] + "/" + path[5:]
        ref, h = archived(g["name"], path)
        if h != r["sha256"]:
            raise ValueError("changed confirmation archive")
        s = pd.to_numeric(ref.loc[r["date"], "PM2_5"], errors="raise")
    else:
        f = checked(D / "workbooks" / origin, r["sha256"])
        s = verify.report_rows(f.read_bytes(), g["name"])
    h = s.where(s >= 0).resample("h")
    compare = (
        (out.pm25.where(out.pm25_n == 4) - h.mean().where(h.count() == 4))
        .abs()
        .dropna()
    )
    n = len(compare)
    hits = int(compare.le(RULE["hour_absolute_tolerance_ug_m3"]).sum())
    if (
        n < RULE["minimum_complete_confirmation_hours"]
        or hits / n < RULE["minimum_hour_agreement_fraction"]
    ):
        raise ValueError(f"Built hours failed {sid} {year}: {hits}/{n}")
    return dict(
        id=sid, year=year, n=n, matches=hits, absolute_delta_sum=float(compare.sum())
    )


def pm_mask(q, review):
    mask = q.start_ist.isin(
        [pd.Timestamp(x["start_ist"]) for m in review["months"] for x in m["conflicts"]]
    )
    if int(mask.sum()) != sum(len(m["conflicts"]) for m in review["months"]):
        raise ValueError("unmatched review keys")
    q["pm25_source_disagreement"] = mask
    clean = q.dropna(subset=["start_ist"]).copy()
    clean.loc[clean.pm25_source_disagreement, "pm25"] = float("nan")
    return clean


def summarize(out, year):
    if (
        out.index.has_duplicates
        or not out.index.is_monotonic_increasing
        or set(out.index.year) != {year}
    ):
        raise ValueError("unexpected local clock grid")
    if not out.available_at_utc.isna().all() or not out.index.equals(
        pd.DatetimeIndex(out.start_utc).tz_convert(ZONE)
    ):
        raise ValueError("invalid interval clock")
    if (
        not (out.index.minute == 0).all()
        or not (out.end_ist - out.index == pd.Timedelta(hours=1)).all()
    ):
        raise ValueError("invalid hour boundary")
    a = {}
    for k in SPECIES:
        n = out[k + "_n"]
        if n.max() > 4 or not out[k].notna().equals(n >= 3):
            raise ValueError("invalid completeness")
        a[k] = [int((n >= i).sum()) for i in (1, 3, 4)]
    grid = pd.date_range(
        f"{year}-01-01", f"{year + 1}-01-01", freq="h", inclusive="left", tz=ZONE
    )
    seasons = {}
    for s in dict.fromkeys(SEASONS.values()):
        part = out.loc[out.index.month.map(SEASONS) == s]
        seasons[s] = dict(
            expected=int((grid.month.map(SEASONS) == s).sum()),
            usable={k: int(part[k].count()) for k in SPECIES},
        )
    return dict(
        grid=len(out),
        expected=len(grid),
        quarter_thresholds=a,
        seasons=seasons,
        complete_pm25_days=int((out.pm25.resample("D").count() == 24).sum()),
    )


def main(years):
    checked(POLICY_PATH, PILOT["policy_sha256"])
    base = BASE / VERSION
    if base.exists():
        manifest = read_json(base / "manifest.json")
        publish(None, base, manifest)
        print("Previously published release hashes validated")
        return
    stage = BASE / ("." + VERSION + ".staging")
    for name in ("quarters", "hourly", "receipts"):
        (stage / name).mkdir(exist_ok=True, parents=True)
    review = read_json(D / "mandir-review.json")
    for y in years:
        entry = next(x for x in INV["vonter"] if x["year"] == y)
        checked(source(y), entry["github_digest"].split(":")[-1])
        keys = {r["station_id"] for r in entry["stations"]}
        decisions = {}
        for sid in sorted(keys):
            path = D / "stations" / f"{y}-{sid}.json"
            g = read_json(path)
            if (g["year"], g["id"], g["source_sha256"]) != (
                y,
                sid,
                entry["github_digest"].split(":")[-1],
            ):
                raise ValueError("checkpoint identity mismatch")
            if g["mapping"]:
                decisions[sid] = g
        frame = None
        for sid, g in decisions.items():
            key = f"{sid}_{y}"
            qp = stage / "quarters" / (key + ".parquet")
            hp = stage / "hourly" / (key + ".parquet")
            rec = stage / "receipts" / (key + ".json")
            decision_sha = digest(D / "stations" / f"{y}-{sid}.json")
            if rec.exists():
                r = read_json(rec)
                if r["decision_sha256"] != decision_sha:
                    raise ValueError("changed station decision")
                checked(qp, r["quarters"])
                checked(hp, r["hourly"])
                continue
            if g["decision_source"] == "phase2a":
                rel = "quarters/" + qp.name
                shutil.copyfile(checked(V / rel, V1["files"][rel]), qp)
                rel = f"hourly/{sid}.parquet"
                all_hours = pd.read_parquet(
                    checked(V / rel, V1["files"][rel])
                ).set_index("start_ist")
                out = all_hours.loc[all_hours.index.year == y].copy()
            else:
                if frame is None:
                    with patch.object(common, "source", source):
                        frame = common.raw_year(y)
                q = quarters(frame.loc[frame.station_id == sid], g)
                if (sid, y) == ("site_122", 2018):
                    clean = pm_mask(q, review)
                else:
                    clean = q.dropna(subset=["start_ist"])
                parquet(q, qp)
                out, _ = aggregate(clean)
                if (sid, y) == ("site_122", 2018):
                    bad = q.loc[q.pm25_source_disagreement, "start_ist"].dt.floor("h")
                    out["pm25_conflict"] |= out.index.isin(bad)
                    out["pm25_review"] |= out.index.isin(bad)
                out["station_id"] = sid
                out["no_quarters"] = out.observed_quarters.eq(0)
            sample = confirmation(g, out)
            stats = summarize(out, y)
            parquet(out.rename_axis("start_ist").reset_index(), hp)
            commit_json(
                rec,
                dict(
                    id=sid,
                    year=y,
                    name=g["name"],
                    mapping=g["mapping"],
                    origin=g["decision_source"],
                    quarters=digest(qp),
                    hourly=digest(hp),
                    decision_sha256=decision_sha,
                    confirmation=sample,
                    **stats,
                ),
            )
        print(y, "built", len(decisions), flush=True)
    if len(set(years)) != 10:
        return
    rows = [read_json(f) for f in sorted((stage / "receipts").glob("*.json"))]
    all_groups = [read_json(f) for f in sorted((D / "stations").glob("*.json"))]
    expected = {
        (v["year"], r["station_id"]) for v in INV["vonter"] for r in v["stations"]
    }
    if {(g["year"], g["id"]) for g in all_groups} != expected:
        raise ValueError("incomplete decision inventory")
    if {(r["year"], r["id"]) for r in rows} != {
        (g["year"], g["id"]) for g in all_groups if g["mapping"]
    }:
        raise ValueError("partition set differs from accepted decisions")
    files = {
        p.relative_to(stage).as_posix(): digest(p)
        for p in sorted(stage.rglob("*"))
        if p.is_file() and p.name != "manifest.json"
    }
    m = dict(
        version=VERSION,
        policy_sha256=digest(POLICY_PATH),
        units=V1["units"],
        inputs={str(x["year"]): x["github_digest"] for x in INV["vonter"]},
        decisions={p.name: digest(p) for p in sorted((D / "stations").glob("*.json"))},
        mandir_review_sha256=digest(D / "mandir-review.json"),
        files=files,
    )
    publish(stage, base, m)
    print("Published", len(rows), "accepted station-years", flush=True)


if __name__ == "__main__":
    main(list(map(int, sys.argv[1:])) or list(range(2016, 2026)))
