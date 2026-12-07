"""Create the release evidence index and compute coverage from the published files."""

from collections import Counter, defaultdict
from functools import lru_cache
import pandas as pd
from audit_cache import commit_json, read_json
from labels import VISUAL
from release import checked, BASE, V1, SEASONS
from station_sources import D, P, V, ROOT, INV, PILOT, OLD
from phase2.common import digest, POLICY_PATH, SPECIES
from phase2.verify import RULE

M = ROOT / "historical/manifests"


@lru_cache(maxsize=None)
def sha(path):
    return digest(path)


def evidence_path(g, r):
    if r.get("file"):
        return P / r["file"]
    day = r.get("date", r.get("day"))
    origin = r.get("origin")
    if origin == "pilot workbook":
        return P / f"{g['id']}_{day}.xlsx"
    if not origin:
        return ROOT / "data/experimental/phase2_evidence_v1" / f"{g['id']}_{day}.xlsx"
    if origin.endswith(".csv"):
        pilot = P / ("pradushan-" + origin.replace("/", "-"))
        return pilot if pilot.exists() else D / "archive" / origin
    return D / "workbooks" / origin


def storage(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def build():
    M.mkdir(parents=True, exist_ok=True)
    obs = BASE / "observations_v2"
    bul = BASE / "bulletin_aqi_v1"
    old = {(g["year"], g["station_id"]): g for g in OLD["groups"]}
    groups = [read_json(p) for p in sorted((D / "stations").glob("*.json"))]
    all_keys = {
        (v["year"], s["station_id"]) for v in INV["vonter"] for s in v["stations"]
    }
    assert (
        len(groups) == len(all_keys) == 362
        and {(g["year"], g["id"]) for g in groups} == all_keys
    )
    verified = []
    references = {}
    quarantine = []
    evidence = []
    for g in groups:
        year, sid = g["year"], g["id"]
        samples = list(g["samples"])
        if g["decision_source"] == "phase2a":
            samples = [
                dict(s, role=role)
                for role, s in zip(
                    ("selection", "confirmation"), old[year, sid]["samples"]
                )
            ] + samples
        for r in samples:
            if not r.get("sha256"):
                continue
            path = evidence_path(g, r)
            assert sha(path) == r["sha256"], path
            references[path.relative_to(ROOT).as_posix()] = r["sha256"]
        if g["mapping"]:
            core = [
                r for r in samples if r.get("role") in ("selection", "confirmation")
            ]
            assert len(core) == 2 and len(set(g["days"])) == 2
            assert [r.get("date", r.get("day")) for r in core] == g["days"]
            assert all(r["passed"] and r["winner"] == g["mapping"] for r in core)
            for r in core:
                best = r["metrics"][r["winner"]]
                runner = max(
                    m["agree"] for key, m in r["metrics"].items() if key != r["winner"]
                )
                assert (
                    best["n"] >= RULE["minimum_common_quarters"]
                    and best["agree"] >= RULE["minimum_agreement_fraction"]
                )
                assert (
                    best["agree"] - runner >= RULE["minimum_advantage_over_runner_up"]
                    and best["mae"] <= RULE["maximum_mae_ug_m3"]
                )
            assert (
                core[1]["reference_hours"]
                >= RULE["minimum_complete_confirmation_hours"]
            )
            assert (
                core[1]["hourly_matches"] / core[1]["reference_hours"]
                >= RULE["minimum_hour_agreement_fraction"]
            )
            verified.append(read_json(obs / "receipts" / f"{sid}_{year}.json"))
        else:
            raw = next(v["github_digest"] for v in INV["vonter"] if v["year"] == year)
            q = dict(
                id=sid,
                name=g["name"],
                year=year,
                annual_source_sha256=raw,
                days=g["days"],
            )
            if (year, sid) in old:
                rel = "quarters/" + f"{sid}_{year}.parquet"
                q.update(
                    unmapped_quarters=(V / rel).relative_to(ROOT).as_posix(),
                    sha256=V1["files"][rel],
                )
            quarantine.append(q)
        evidence.append(
            dict(**{k: v for k, v in g.items() if k != "samples"}, samples=samples)
        )
    commit_json(
        M / "station-verification.json",
        {
            "policy_sha256": sha(POLICY_PATH),
            "groups": evidence,
            "reference_hashes": references,
        },
    )
    commit_json(M / "quarantine.json", quarantine)
    for folder in (obs, bul):
        m = read_json(folder / "manifest.json")
        dst = M / (folder.name + ".json")
        # Preserve the exact published manifest bytes on disk and in the repo.
        if dst.exists() and dst.read_bytes() != (folder / "manifest.json").read_bytes():
            raise ValueError("published manifest changed")
        dst.write_bytes((folder / "manifest.json").read_bytes())
    docs = pd.read_parquet(bul / "delhi_daily.parquet")
    assert (
        len(docs) == 3653
        and docs.date_ist.is_unique
        and docs.available_at_utc.isna().all()
    )
    assert set(docs[docs.national_aqi.notna()].verification_status) == {
        "national_verified_visual",
        "national_verified",
    }
    assert docs.loc[docs.regional_aqi.notna(), "national_aqi"].isna().all()
    years = {}
    pm_days = defaultdict(set)
    complete = defaultdict(set)
    for v in verified:
        sid, y = v["id"], v["year"]
        df = pd.read_parquet(
            obs / "hourly" / f"{sid}_{y}.parquet", columns=["start_ist", "pm25"]
        ).set_index("start_ist")
        cnt = df.pm25.resample("D").count()
        pm_days[y].update(map(str, cnt[cnt > 0].index.date))
        complete[y].update(map(str, cnt[cnt == 24].index.date))
    for y in range(2016, 2026):
        selected = [v for v in verified if v["year"] == y]
        season = [x for x in evidence if x["year"] == y and x["mapping"]]
        year_doc = docs[docs.date_ist.str.startswith(str(y))]
        usable_dates = set(year_doc.loc[year_doc.national_aqi.notna(), "date_ist"])
        years[str(y)] = dict(
            candidates=sum(g["year"] == y for g in groups),
            accepted=len(selected),
            accepted_stations=[f"{v['id']} {v['name']}" for v in selected],
            pm25=sum(v["quarter_thresholds"]["pm25"][1] for v in selected),
            pm25_days=len(pm_days[y]),
            full_station_pm25_days=len(complete[y]),
            days_with_label_and_any_pm25=len(usable_dates & pm_days[y]),
            labels=int(year_doc.national_aqi.count()),
            calendar=len(year_doc),
            winter_pass=sum(
                any(r.get("role") == "winter" and r.get("passed") for r in x["samples"])
                for x in season
            ),
        )
    before = {
        k: sum(v["quality"][k]["q3"] for v in V1["stations"] if "quality" in v)
        for k in SPECIES
    }
    thresholds = {
        k: [sum(v["quarter_thresholds"][k][i] for v in verified) for i in range(3)]
        for k in SPECIES
    }
    seasons = {
        s: {k: sum(v["seasons"][s]["usable"][k] for v in verified) for k in SPECIES}
        for s in set(SEASONS.values())
    }
    for s in seasons:
        seasons[s]["expected"] = sum(v["seasons"][s]["expected"] for v in verified)
    review = read_json(D / "mandir-review.json")
    q = pd.read_parquet(obs / "quarters/site_122_2018.parquet").set_index("start_ist")
    conflicts = q.loc[q.pm25_source_disagreement].index.floor("h").unique()
    from phase2.build import collapse

    pre = collapse(q.reset_index())[0].pm25.resample("h").count()
    h = pd.read_parquet(obs / "hourly/site_122_2018.parquet").set_index("start_ist")
    mandir = dict(
        paired=sum(m["paired"] for m in review["months"]),
        conflicts=int(q.pm25_source_disagreement.sum()),
        affected_hours=len(conflicts),
        hours_newly_null=int(((pre >= 3) & h.pm25.isna()).sum()),
        jan15_conflicts=int(q.loc["2018-01-15"].pm25_source_disagreement.sum()),
    )
    for version in (obs, bul):
        assert sha(M / (version.name + ".json")) == sha(version / "manifest.json")
    stats = dict(
        years=years,
        before=before,
        thresholds=thresholds,
        expected=sum(v["expected"] for v in verified),
        seasons=seasons,
        label_status=dict(Counter(docs.verification_status)),
        mandir=mandir,
        confirmation=[
            sum(v["confirmation"][key] for v in verified) for key in ("matches", "n")
        ],
        evidence_files=len(references),
        station_count=len({g["id"] for g in groups}),
        accepted_stations=len({v["id"] for v in verified}),
        station_complete_pm25_days=sum(v["complete_pm25_days"] for v in verified),
        storage={
            p.name: storage(p) for p in [obs, bul, V, P, BASE / "phase2_evidence_v1"]
        },
        evidence_bytes=sum(
            p.stat().st_size
            for p in D.rglob("*")
            if p.is_file()
            and not any(n.startswith("phase2b-replay-") for n in p.relative_to(D).parts)
        ),
        partial_rejected_bytes=sum(
            p.stat().st_size
            for p in D.glob("*.parquet.*")
            if p.suffix in (".part", ".rejected")
        ),
    )
    commit_json(M / "coverage.json", stats)
    print(
        "Years", [(y, v["accepted"], v["pm25"], v["labels"]) for y, v in years.items()]
    )
    print(
        "Seasons",
        seasons,
        "coverage",
        thresholds,
        "review",
        mandir,
        "storage",
        stats["storage"],
    )


if __name__ == "__main__":
    build()
