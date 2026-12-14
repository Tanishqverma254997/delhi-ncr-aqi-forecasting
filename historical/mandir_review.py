"""Compare all archived Mandir Marg PM2.5 intervals for 2018, preserving both versions."""

from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from audit_cache import commit_json, git_blob, read_json
from station_sources import D, P, read, archived, local_start, ZONE, PIN


def main():
    name = "Mandir Marg, Delhi - DPCC"
    tree = read_json(D / "tree.json")
    if tree["sha"] != PIN or tree["truncated"]:
        raise ValueError("unexpected archive version")
    items = sorted(
        (
            x
            for x in tree["tree"]
            if x["path"].startswith("2018/")
            and x["path"].endswith("-Delhi-" + name + ".csv")
        ),
        key=lambda x: x["path"],
    )
    raw = (
        read(2018)
        .loc[lambda x: x["Station ID"] == "site_122"]
        .set_index("Timestamp")
        .pm25
    )
    raw.index = local_start(raw.index, "local_start")
    if not raw.index.is_unique:
        raise ValueError("ambiguous source keys")

    def check(item):
        path = item["path"]
        frame, h = archived(name, path)
        f = P / ("pradushan-" + path.replace("/", "-"))
        if not f.exists():
            f = D / "archive" / path
        if git_blob(f) != item["sha"]:
            raise ValueError("archive blob mismatch")
        ref = pd.to_numeric(frame.PM2_5, errors="raise")
        same = pd.concat({"annual": raw, "archive": ref}, axis=1).reindex(ref.index)
        common = same.where(same >= 0).dropna()
        conflict = common[(common.annual - common.archive).abs() > 0.11]
        return dict(
            file=path,
            sha256=h,
            paired=len(common),
            missing_annual=int(same.annual.isna().sum()),
            missing_archive=int(same.archive.isna().sum()),
            conflicts=[
                dict(
                    start_ist=t.isoformat(),
                    annual=float(r.annual),
                    archive=float(r.archive),
                )
                for t, r in conflict.iterrows()
            ],
        )

    with ThreadPoolExecutor(4) as pool:
        months = list(pool.map(check, items))
    if len(months) != 12:
        raise ValueError("incomplete archive year")
    data = dict(
        id="site_122", year=2018, pollutant="pm25", tolerance=0.11, months=months
    )
    commit_json(D / "mandir-review.json", data)
    print(
        "Paired",
        sum(m["paired"] for m in months),
        "disagree",
        sum(len(m["conflicts"]) for m in months),
    )


if __name__ == "__main__":
    main()
