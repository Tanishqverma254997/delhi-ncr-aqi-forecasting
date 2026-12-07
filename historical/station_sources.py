"""Station-specific fixed sample dates and independent references, one resumable year at a time."""

import json, sys, struct, zlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, pyarrow.parquet as pq
from obtain_history import ROOT, D, P, PIN, get, session

sys.path.insert(0, str(ROOT))
from phase2 import verify
from phase2.common import COLUMNS, ZONE, SPECIES, POLICY, local_start, digest
from phase2.build import aggregate

V = ROOT / "data/experimental/observations_v1"
META = ROOT / "historical"
INV = json.loads(
    (ROOT / "reports/historical-expansion/source-evidence.json").read_text()
)
PILOT = json.loads((ROOT / "reports/phase2b/pilot-evidence.json").read_text())
OLD = json.loads((ROOT / "phase2/manifests/verification.json").read_text())
SCHEMA = PILOT["early_reference_archive"]["annual_prefixes"][0][2].split(",")
BASE = "https://raw.githubusercontent.com/pradushan/cpcb/" + PIN + "/"
verify.EVIDENCE = D / "workbooks"


def source(y):
    n = f"cpcb-air-quality-{y}.parquet"
    return P / n if y <= 2018 else D / n if y <= 2021 else ROOT / "data" / n


def read(y):
    cols = ["Station ID", "Station Name", "Timestamp", "City", *COLUMNS]
    return (
        pq.read_table(source(y), columns=cols, filters=[("State", "=", "Delhi")])
        .to_pandas()
        .rename(columns=COLUMNS)
    )


def days(q):
    counts = q.dropna().index.tz_localize(None).normalize().value_counts().sort_index()
    dates = counts[counts >= 80].index
    return (
        [
            str(dates[int(np.ceil(f * (len(dates) - 1) - 0.5))].date())
            for f in (0.25, 0.75)
        ]
        if len(dates) >= 2
        else []
    )


def norm(s):
    return " ".join(s.casefold().split())


def archived(name, path):
    f = P / ("pradushan-" + path.replace("/", "-"))
    if not f.exists():
        f = D / "archive" / path
        m = get(BASE + path, f)
        if not m.get("sha256"):
            raise ValueError("archive file unavailable")
    cols = []
    for line in f.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        fields = line.split(",")
        nchem = len(SCHEMA) - 7
        site = ",".join(fields[6:-nchem])
        chem = fields[-nchem:]
        if (
            norm(site) != norm(name)
            or norm(fields[4]) != "delhi"
            or norm(fields[5]) != "delhi"
        ):
            raise ValueError("archive identity or schema mismatch")
        cols.append([fields[0] + " " + fields[1], fields[2] + " " + fields[3], *chem])
    df = pd.DataFrame(cols, columns=["from", "to", *SCHEMA[7:]])
    ti = pd.DatetimeIndex(
        pd.to_datetime(df["from"], format="%d-%b-%Y %H:%M")
    ).tz_localize(ZONE)
    te = pd.DatetimeIndex(
        pd.to_datetime(df["to"], format="%d-%b-%Y %H:%M")
    ).tz_localize(ZONE)
    if not ti.is_unique or not (te - ti == pd.Timedelta(minutes=15)).all():
        raise ValueError("invalid reference interval")
    df.index = ti
    return df, digest(f)


def evidence(g, day, role, raw, lookup):
    y = g["year"]
    sid = g["id"]
    prior = next(
        (r for r in PILOT["phase2_workbooks"] if r["id"] == sid and r["date"] == day),
        None,
    )
    path = lookup.get((day[:4], day[5:7], norm(g["name"])))
    if path:
        monthly, h = archived(g["name"], path)
        s = monthly.loc[day, "PM2_5"]
        ref = pd.to_numeric(s, errors="raise")
        origin = path
    elif prior:
        return {**prior, "role": role, "origin": "pilot workbook"}
    else:
        official = {"station_id": sid, "station": g["name"]}
        verify.fetch((official, day))
        p = verify.report_path(official, day)
        if not p.exists():
            return dict(role=role, date=day, passed=False, reason="unavailable export")
        ref = verify.report_rows(p.read_bytes(), g["name"])
        h = digest(p)
        origin = p.name
    if not all(ref.index.strftime("%Y-%m-%d") == day):
        raise ValueError("wrong reference day")
    return dict(
        role=role, date=day, origin=origin, sha256=h, **verify.compare(raw, ref)
    )


def run(y):
    exp = next(
        a["github_digest"].split(":")[1] for a in INV["vonter"] if a["year"] == y
    )
    if digest(source(y)) != exp:
        raise ValueError("annual input hash mismatch")
    look = {}
    if y <= 2019:
        tree = D / "tree.json"
        if not tree.exists():
            get(
                "https://api.github.com/repos/pradushan/cpcb/git/trees/"
                + PIN
                + "?recursive=1",
                tree,
            )
        tr = json.loads(tree.read_text())
        if tr["sha"] != PIN or tr["truncated"]:
            raise ValueError("unexpected archive tree")
        for obj in tr["tree"]:
            p = obj["path"]
            if p.startswith(str(y) + "/") and "-Delhi-" in p and p.endswith(".csv"):
                k = (
                    str(y),
                    p.split("/")[1].split("-")[0].zfill(2),
                    norm(p.split("-Delhi-", 1)[1][:-4]),
                )
                if k in look:
                    raise ValueError("multiple archive keys for " + str(k))
                look[k] = p
        if y == 2019:
            url = BASE + "2019-complete.csv.zip"
            with session().get(
                url, headers={"Range": "bytes=0-65535"}, stream=True, timeout=40
            ) as r:
                r.raise_for_status()
                b = next(r.iter_content(65536))
                i = struct.unpack("<IHHHHHIIIHH", b[:30])
                data = b[30 + i[-2] + i[-1] :]
                header = (
                    zlib.decompressobj(-15)
                    .decompress(data, 8192)
                    .splitlines()[0]
                    .decode("utf-8-sig")
                    .split(",")
                )
                if header != SCHEMA:
                    raise ValueError(("2019 schema requires review", header))
    df = read(y)
    verify.EVIDENCE.mkdir(exist_ok=True, parents=True)
    dest = D / "stations"
    dest.mkdir(exist_ok=True)

    def station(item):
        sid, grp = item
        out = dest / f"{y}-{sid}.json"
        previous = json.loads(out.read_text()) if out.exists() else {}
        cached = {r.get("date"): r for r in previous.get("samples", [])}

        def upgraded(day):
            path = look.get((str(y), day[5:7], norm(previous.get("name", ""))))
            return path and cached[day].get("origin") != path

        if previous and (
            previous["decision_source"] != "fixed-date verification"
            or not any(upgraded(day) for day in cached if day)
        ):
            return
        names = grp["Station Name"].unique()
        if len(names) != 1 or set(grp.City) != {"Delhi"}:
            raise ValueError("station identity conflict")
        name = names[0]
        q = grp.set_index("Timestamp").sort_index().pm25
        raw = q.loc[~q.index.duplicated(keep=False)].where(lambda s: s.ge(0))
        g = dict(
            id=sid,
            year=y,
            name=name,
            source_sha256=exp,
            days=days(raw),
            samples=[],
            mapping=None,
        )
        old = next(
            (x for x in OLD["groups"] if x["station_id"] == sid and x["year"] == y),
            None,
        )
        pilot = next(
            (
                x
                for x in PILOT["early"]["decisions"]
                if x["id"] == sid and x["year"] == y
            ),
            None,
        )
        if old:
            if old["days"] != g["days"]:
                raise ValueError("changed sample dates")
            g.update(mapping=old["mapping"], decision_source="phase2a")
        elif pilot:
            g.update(
                mapping=pilot["decision"],
                decision_source="pilot",
                samples=[
                    r
                    for r in PILOT["early"]["dates"]
                    if r["id"] == sid and r["year"] == y
                ],
            )
        else:
            for role, day in zip(("selection", "confirmation"), g["days"]):
                try:
                    r = (
                        cached[day]
                        if day in cached and not upgraded(day)
                        else evidence(g, day, role, raw, look)
                    )
                except (ValueError, KeyError, UnicodeError) as exc:
                    r = dict(role=role, date=day, passed=False, reason=str(exc))
                g["samples"].append(r)
            s = g["samples"]
            if (
                len(s) == 2
                and all(r.get("passed") for r in s)
                and s[0]["winner"] == s[1]["winner"]
                and s[1]["reference_hours"] >= 10
                and s[1]["hourly_matches"] / s[1]["reference_hours"] >= 0.9
            ):
                g["mapping"] = s[0]["winner"]
            g["decision_source"] = "fixed-date verification"
        if not pilot and y != 2022 and (g["mapping"] or (y <= 2019 and g["days"])):
            winter = f"{y}-01-15"
            try:
                r = (
                    cached[winter]
                    if winter in cached and not upgraded(winter)
                    else evidence(g, winter, "winter", raw, look)
                )
            except (ValueError, KeyError, UnicodeError) as exc:
                r = dict(role="winter", passed=False, reason=str(exc))
            g["samples"].append(r)
            if g["mapping"] and r.get("passed") and r["winner"] != g["mapping"]:
                g.update(mapping=None, winter_conflict=True)
        tmp = out.with_suffix(".new")
        tmp.write_text(json.dumps(g, sort_keys=True, allow_nan=False))
        tmp.replace(out)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(station, df.groupby("Station ID")))
    print(y, "complete", flush=True)


if __name__ == "__main__":
    for y in map(int, sys.argv[1:]):
        run(y)
