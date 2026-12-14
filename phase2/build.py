"""Create an immutable experimental release, or reproduce it in staging and compare hashes."""

import json
import platform
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import pyarrow

from phase2.common import (
    COLUMNS,
    EVIDENCE,
    POLICY,
    POLICY_PATH,
    RELEASE,
    ROOT,
    SPECIES,
    ZONE,
    digest,
    local_start,
    np,
    pd,
    raw_year,
    save_json,
    source,
)
from phase2.verify import report_path, report_rows

MIN_COUNT = POLICY["minimum_valid_quarters"]


def valid_stamps(stamps):
    return stamps.notna() & stamps.eq(stamps.dt.floor("15min"))


def collapse(frame):
    """Per interval/species, retain one agreed observed value; mask contradictory versions."""
    raw = frame.set_index("start_ist")[SPECIES].sort_index()
    invalid = raw.lt(0) | (raw.notna() & ~np.isfinite(raw))
    if raw.index.has_duplicates:
        grouped = raw.groupby(level=0, sort=True)
        conflict = grouped.nunique(dropna=True).gt(1)
        clean = grouped.first().mask(conflict | invalid.groupby(level=0).any())
    else:
        clean = raw.mask(invalid)
        conflict = pd.DataFrame(False, index=raw.index, columns=SPECIES)
    return clean, conflict


def aggregate(frame):
    clean, conflict = collapse(frame)
    # Resample in civil IST. UTC boundaries for IST hours fall on UTC half-hours.
    hourly = clean.resample("h").mean()
    counts = clean.resample("h").count().astype("uint8")
    grid = hourly.index
    flags = POLICY["review_flags_only"]
    out = pd.DataFrame(index=grid)
    quality = {}
    for k in SPECIES:
        s = clean[k]
        jump = s.diff().abs().gt(
            flags["pm25_jump_ug_m3"]
        ) & s.index.to_series().diff().eq(pd.Timedelta(minutes=15))
        changed = s.ne(s.shift()) | s.index.to_series().diff().ne(
            pd.Timedelta(minutes=15)
        )
        flat = s.notna() & s.groupby(changed.cumsum()).transform("size").ge(
            flags["flatline_quarters"]
        )
        high = s.gt(flags["high_concentration"][k])
        concern = high | flat
        if k == "pm25":
            concern = concern | jump
        out[k] = hourly[k].where(counts[k] >= MIN_COUNT)
        out[k + "_n"] = counts[k]
        out[k + "_review"] = (
            concern.resample("h").max().reindex(grid).fillna(False).astype(bool)
        )
        out[k + "_conflict"] = (
            conflict[k].resample("h").max().reindex(grid).fillna(False).astype(bool)
        )
        quality[k] = {
            "high": int(high.sum()),
            "flat": int(flat.sum()),
            "jump": int(jump.sum()) if k == "pm25" else None,
            "conflicts": int(conflict[k].sum()),
            "q1": int((counts[k] >= 1).sum()),
            "q3": int((counts[k] >= 3).sum()),
            "q4": int((counts[k] >= 4).sum()),
        }
    out["observed_quarters"] = (
        clean.index.to_series().resample("h").count().astype("uint8")
    )
    out["source_rows"] = (
        frame.set_index("start_ist").resample("h").size().astype("int32")
    )
    out["start_utc"] = grid.tz_convert("UTC")
    out["end_ist"] = grid + pd.Timedelta(hours=1)
    out["end_utc"] = out.end_ist.dt.tz_convert("UTC")
    out["available_at_utc"] = pd.Series(pd.NaT, index=grid, dtype="datetime64[ns, UTC]")
    return out, quality


def parquet(frame, path):
    frame.to_parquet(
        path, index=False, engine="pyarrow", compression="zstd", row_group_size=65536
    )


def stat(series):
    s = series.dropna()
    if s.empty:
        return {"n": 0}
    return {
        "n": len(s),
        "mean": float(s.mean()),
        "median": float(s.median()),
        "p95": float(s.quantile(0.95)),
        "maximum": float(s.max()),
    }


def reconstruct(stage, record):
    quarters = stage / "quarters"
    hourly = stage / "hourly"
    quarters.mkdir()
    hourly.mkdir()
    audit = []
    for year in POLICY["years"]:
        if digest(source(year)) != record["raw"][str(year)]:
            raise ValueError("Verification belongs to a different source")
        df = raw_year(year)
        decisions = {g["station_id"]: g for g in record["groups"] if g["year"] == year}
        if df.station_id.isna().any() or set(df.station_id) != set(decisions):
            raise ValueError("Missing or unverified station identity")
        for sid, grp in df.groupby("station_id", sort=True):
            g = decisions[sid]
            if set(grp.station) != {g["station"]} or set(grp.City) != {"Delhi"}:
                raise ValueError(f"Conflicting identity for {sid}")
            q = grp.sort_values("source_row").copy()
            q["source_file"] = source(year).name
            q["timestamp_valid"] = valid_stamps(q.source_timestamp)
            q["duplicate_key"] = q.duplicated(
                ["station_id", "source_timestamp"], keep=False
            )
            q["mapping"] = g["mapping"] or "unresolved"
            q["start_ist"] = pd.Series(
                pd.NaT, index=q.index, dtype=f"datetime64[ns, {ZONE}]"
            )
            if g["mapping"]:
                q["start_ist"] = local_start(q.source_timestamp, g["mapping"]).where(
                    q.timestamp_valid
                )
            q["start_utc"] = q.start_ist.dt.tz_convert("UTC")
            q["end_ist"] = q.start_ist + pd.Timedelta(minutes=15)
            q["end_utc"] = q.end_ist.dt.tz_convert("UTC")
            q["available_at_utc"] = pd.Series(
                pd.NaT, index=q.index, dtype="datetime64[ns, UTC]"
            )
            parquet(q, quarters / f"{sid}_{year}.parquet")
    samples = []
    with closing(
        sqlite3.connect((ROOT / "data/aqi_history.db").as_uri() + "?mode=ro", uri=True)
    ) as db:
        for sid in sorted({g["station_id"] for g in record["groups"]}):
            q = pd.concat(
                [pd.read_parquet(p) for p in sorted(quarters.glob(f"{sid}_*.parquet"))],
                ignore_index=True,
            )
            valid = q.dropna(subset=["start_ist"])
            entry = {
                "id": sid,
                "name": q.station.iloc[0],
                "source_rows": len(q),
                "invalid_time": int((~q.timestamp_valid).sum()),
                "duplicate_excess": int(
                    q.duplicated(["station_id", "source_timestamp"]).sum()
                ),
                "negative": {k: int(q[k].lt(0).sum()) for k in SPECIES},
                "nonfinite": {
                    k: int((q[k].notna() & ~np.isfinite(q[k])).sum()) for k in SPECIES
                },
                "missing_raw": {k: int(q[k].isna().sum()) for k in SPECIES},
                "unmapped": int(q.mapping.eq("unresolved").sum()),
            }
            audit.append(entry)
            if valid.empty:
                continue
            out, entry["quality"] = aggregate(valid)
            out["station_id"] = sid
            # Explicit null hours between verified spans; unresolved source rows have no corrected timestamp.
            out["no_quarters"] = out.observed_quarters.eq(0)
            parquet(
                out.rename_axis("start_ist").reset_index(), hourly / f"{sid}.parquet"
            )
            entry.update(
                grid_hours=len(out),
                absent_hours=int(out.no_quarters.sum()),
                partial_hours=int(out.observed_quarters.between(1, 3).sum()),
            )
            old = (
                pd.read_sql_query(
                    "SELECT timestamp,pm25,pm10,no2,so2,co,ozone FROM aqi_hourly WHERE station_id=? ORDER BY rowid",
                    db,
                    params=(sid,),
                    parse_dates=["timestamp"],
                )
                .drop_duplicates("timestamp", keep="last")
                .set_index("timestamp")
            )
            old.index = old.index.tz_localize(ZONE)
            entry["distributions"] = {
                k: {
                    "legacy": stat(old[k]) if k in old else None,
                    "corrected": stat(out[k]),
                }
                for k in SPECIES
            }
            # One-quarter threshold on both sides isolates re-binning on shared clock labels.
            clean, _ = collapse(valid)
            corrected = clean.pm25.resample("h").mean()
            diff = (corrected - old.pm25).abs().dropna()
            entry["same_clock_pm25"] = {
                "n": len(diff),
                "absolute_delta_sum": float(diff.sum()),
                "changed": int((diff > 0.011).sum()),
            }
            for g in [
                x for x in record["groups"] if x["station_id"] == sid and x["mapping"]
            ]:
                sample = g["samples"][1]
                path = report_path(g, sample["day"])
                if digest(path) != sample["sha256"]:
                    raise ValueError("CPCB confirmation snapshot changed")
                ref = (
                    report_rows(path.read_bytes(), g["station"])
                    .where(lambda x: x.ge(0))
                    .resample("h")
                )
                expected = ref.mean().where(ref.count() == 4)
                delta = (out.pm25.where(out.pm25_n == 4) - expected).dropna().abs()
                v = POLICY["verification"]
                n = len(delta)
                hits = int(delta.le(v["hour_absolute_tolerance_ug_m3"]).sum())
                if (
                    n < v["minimum_complete_confirmation_hours"]
                    or hits / n < v["minimum_hour_agreement_fraction"]
                ):
                    raise ValueError(
                        f"Reconstructed output failed confirmation: {sid}, {g['year']}"
                    )
                samples.append(
                    {
                        "id": sid,
                        "year": g["year"],
                        "n": n,
                        "matches": hits,
                        "absolute_delta_sum": float(delta.sum()),
                    }
                )
    files = {
        p.relative_to(stage).as_posix(): digest(p)
        for p in sorted(stage.rglob("*.parquet"))
    }
    return {
        "version": POLICY["version"],
        "policy": digest(POLICY_PATH),
        "verification": digest(EVIDENCE / "verification.json"),
        "inputs": record["raw"],
        "units": {v: k.split(" (")[1].rstrip(")") for k, v in COLUMNS.items()},
        "environment": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "pyarrow": pyarrow.__version__,
        },
        "stations": audit,
        "confirmation": samples,
        "files": files,
    }


def main():
    record = json.loads((EVIDENCE / "verification.json").read_text())
    frozen = POLICY_PATH.parent / "manifests/verification.json"
    if frozen.exists() and json.loads(frozen.read_text()) != record:
        raise ValueError("Verification differs from the frozen release evidence")
    if digest(POLICY_PATH) != record["policy"]:
        raise ValueError("Policy changed after verification")
    if not any(g["mapping"] for g in record["groups"]):
        raise ValueError("No verified station-years to release")
    stage = Path(tempfile.mkdtemp(prefix=".phase2-", dir=RELEASE.parent))
    try:
        result = reconstruct(stage, record)
        save_json(stage / "manifest.json", result)
        pinned_manifest = POLICY_PATH.parent / "manifests/release.json"
        if (
            pinned_manifest.exists()
            and (stage / "manifest.json").read_bytes() != pinned_manifest.read_bytes()
        ):
            raise ValueError("Reconstruction differs from versioned v1 manifest")
        if RELEASE.exists():
            if (stage / "manifest.json").read_bytes() != (
                RELEASE / "manifest.json"
            ).read_bytes():
                raise ValueError("Release differs: preserve existing version")
            actual = {
                p.relative_to(RELEASE).as_posix(): digest(p)
                for p in RELEASE.rglob("*.parquet")
            }
            if actual != result["files"]:
                raise ValueError("Existing data differs from release manifest")
            print("Reproduction verified:", len(actual), "matching Parquet hashes.")
        else:
            stage.rename(RELEASE)
            print("Published", RELEASE)
    finally:
        if stage.exists():
            if (
                stage.resolve().parent != RELEASE.parent.resolve()
                or not stage.name.startswith(".phase2-")
            ):
                raise ValueError("Unexpected staging path")
            shutil.rmtree(stage)


if __name__ == "__main__":
    main()
