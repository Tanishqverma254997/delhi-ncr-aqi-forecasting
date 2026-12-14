"""Audit the released hourly files, comparing like-for-like hours against the legacy SQLite copy."""

import json
import sqlite3
from collections import Counter
from contextlib import closing

from phase2.common import EVIDENCE, RELEASE, ROOT, SPECIES, ZONE, digest, pd, save_json
from phase2.verify import report_path, report_rows

MANIFESTS = ROOT / "phase2/manifests"


def main():
    manifest = json.loads((RELEASE / "manifest.json").read_text())
    verified = json.loads((EVIDENCE / "verification.json").read_text())
    protected = json.loads(
        (MANIFESTS / "protected-before.json").read_text(encoding="utf-8-sig")
    )
    if verified != json.loads((MANIFESTS / "verification.json").read_text()):
        raise ValueError("Evidence manifest mismatch")
    for group in verified["groups"]:
        for sample in group["samples"]:
            if digest(report_path(group, sample["day"])) != sample["sha256"]:
                raise ValueError("Independent CPCB workbook snapshot changed")
    for item in protected:
        if digest(ROOT / item["file"].replace("\\", "/")) != item["sha256"]:
            raise ValueError(f"Protected input changed: {item['file']}")
    if manifest["verification"] != digest(EVIDENCE / "verification.json"):
        raise ValueError("Release is linked to different verification data")
    if set(manifest["files"]) != {
        p.relative_to(RELEASE).as_posix() for p in RELEASE.rglob("*.parquet")
    }:
        raise ValueError("Release file set changed")
    for path, expected in manifest["files"].items():
        if digest(RELEASE / path) != expected:
            raise ValueError(f"Output differs from manifest: {path}")

    totals = Counter()
    station_results = []
    uri = (ROOT / "data/aqi_history.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        totals["legacy_rows"] = db.execute(
            "SELECT COUNT(*) FROM aqi_hourly"
        ).fetchone()[0]
        for path in sorted((RELEASE / "hourly").glob("*.parquet")):
            station = path.stem
            hourly = pd.read_parquet(path).set_index("start_ist")
            if not hourly.index.is_unique or not hourly.index.equals(
                pd.date_range(hourly.index.min(), hourly.index.max(), freq="h")
            ):
                raise ValueError(f"Invalid station hour grid: {station}")
            if (
                set(hourly.station_id) != {station}
                or hourly.available_at_utc.notna().any()
            ):
                raise ValueError(f"Invalid identity or availability: {station}")
            if not (hourly.start_utc.array == hourly.index.tz_convert("UTC")).all():
                raise ValueError(f"UTC timestamps disagree: {station}")
            for k in SPECIES:
                count = hourly[k + "_n"]
                if not count.between(0, 4).all() or not hourly[k].notna().equals(
                    count.ge(3)
                ):
                    raise ValueError(f"Coverage rule violated: {station} {k}")
            daily = hourly.pm25.resample("D").count()
            totals["station_days_24_pm25"] += int(daily.eq(24).sum())
            totals["grid_station_days"] += len(daily)
            totals["missing_quarter_slots_inside_grid"] += int(
                (4 - hourly.observed_quarters).sum()
            )
            totals["present_quarter_slots_inside_grid"] += int(
                hourly.observed_quarters.sum()
            )
            old = pd.read_sql_query(
                "SELECT timestamp, pm25 FROM aqi_hourly WHERE station_id=? ORDER BY rowid",
                db,
                params=(station,),
                parse_dates=["timestamp"],
            ).drop_duplicates("timestamp", keep="last")
            old = old.set_index("timestamp").pm25.tz_localize(ZONE)
            totals["legacy_distinct_station_hours"] += len(old)
            totals["legacy_pm25_nonnull"] += int(old.notna().sum())
            paired = []
            for group in verified["groups"]:
                if group["station_id"] != station or not group["mapping"]:
                    continue
                sample = group["samples"][1]
                ref = report_rows(
                    report_path(group, sample["day"]).read_bytes(), group["station"]
                )
                by_hour = ref.where(ref.ge(0)).resample("h")
                expected = by_hour.mean().where(by_hour.count().eq(4)).dropna()
                paired.append(
                    pd.DataFrame(
                        {
                            "old": old.reindex(expected.index),
                            "rebuilt": hourly.pm25.where(hourly.pm25_n.eq(4)).reindex(
                                expected.index
                            ),
                            "reference": expected,
                        }
                    ).dropna()
                )
            comparison = pd.concat(paired)
            error = (
                comparison[["old", "rebuilt"]].sub(comparison.reference, axis=0).abs()
            )
            station_results.append(
                {
                    "station": station,
                    "first": str(hourly.index.min()),
                    "last": str(hourly.index.max()),
                    "pairs": len(error),
                    "error_sum": error.sum().to_dict(),
                    "within_tolerance": error.le(0.11).sum().to_dict(),
                }
            )
    save_json(
        EVIDENCE / "release-check.json",
        {
            "protected_files": len(protected),
            "totals": dict(totals),
            "paired_hour_checks": station_results,
        },
    )


if __name__ == "__main__":
    main()
