"""Build immutable joined development tables. Run from the repository root."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from phase3a.sources import EXPERIMENTAL, HOUR, checked, digest, read_json
from phase4.design import DAILY, HOURLY, RELEASES, TARGET, development_data, release
from .features import columns, integrate, partition

WEATHER = EXPERIMENTAL / "operational_weather_v1_target_20230101_20241231"
WEATHER_SHA = "39c009eb03d055e8c3c12c8fa66896a4cb77b2e6f5606bcc2f9f06b1a7247843"
OUTPUT = EXPERIMENTAL / "phase3b_development_v1"


def reconciliation(daily, coverage):
    _, manifest = release(3)
    key = "data/experimental/bulletin_aqi_v1/delhi_daily.parquet"
    path = EXPERIMENTAL / "bulletin_aqi_v1/delhi_daily.parquet"
    checked(path, manifest["source_sha256"][key])
    labels = pq.read_table(path, columns=["date_ist", "verification_status", "national_aqi"],
                           filters=[("date_ist", ">=", "2023-01-01"), ("date_ist", "<", "2025-01-01")]
                           ).to_pandas().set_index("date_ist", verify_integrity=True)
    targets = daily.set_index("bulletin_date_ist", verify_integrity=True)[TARGET[DAILY]]
    historic = pd.DataFrame.from_dict(coverage["targets"], orient="index").national_verified
    if set(targets.index) != set(labels.index) or set(labels.index) != set(historic.index):
        raise ValueError("Development weather and bulletin dates differ")
    np.testing.assert_array_equal(targets, labels.loc[targets.index, "national_aqi"])
    status = labels.verification_status
    strict = status.eq("national_verified") & labels.national_aqi.notna()
    accepted = status.isin(["national_verified", "national_verified_visual"]) & labels.national_aqi.notna()
    if (not strict.equals(historic.reindex(strict.index)) or not accepted.all()
            or int(strict.sum()) != coverage["national_overlap"]):
        raise ValueError("Historical overlap discrepancy has an unexplained date")
    return dict(released_overlap=int(strict.sum()), verified_overlap=int(accepted.sum()),
                visual_dates=status.index[accepted & ~strict].tolist())


def build(stage):
    checked(WEATHER / "manifest.json", WEATHER_SHA)
    weather = read_json(WEATHER / "manifest.json")
    files = weather["files"]
    checked(WEATHER / "coverage.json", files["coverage.json"])
    coverage = read_json(WEATHER / "coverage.json")
    directory = Path("reports/meteorology/STATION_GRID_POINTS.json")
    checked(directory, weather["validation_inputs"][directory.name])
    sites = {r["id"] for r in read_json(directory)["stations"]}
    daily, hourly, receipts = [], [], []
    for day in pd.date_range("2022-12-31", "2024-12-30", tz="UTC"):
        date = day.date().isoformat()
        target = (day + pd.Timedelta(days=1)).date().isoformat()
        item = coverage["targets"][target]
        folder = WEATHER / date
        for filename in ("receipt.json", "hourly.parquet"):
            checked(folder / filename, files[f"{date}/{filename}"])
        rec = read_json(folder / "receipt.json")
        init = day + 6 * HOUR
        issue = day + 16.5 * HOUR
        if (rec["issue_date"] != item["issue"] or item["issue"] != date
                or pd.Timestamp(rec["init_utc"]) != init or rec["archive"] != item["archive"]
                or rec["archive"] not in ("L", "S", "G", "N")
                or rec["original_publication"] is not None or rec["actual_receipt"] is not None):
            raise ValueError(f"Unexpected cycle or archive provenance for {date}")
        bulletin, stations = partition(pd.read_parquet(folder / "hourly.parquet"), issue, sites)
        daily.append(bulletin)
        hourly.append(stations)
        receipts.append(dict(issue_time_utc=issue, init_utc=init, archive=rec["archive"],
                             evidence_sha256=item["evidence_sha256"], receipt_sha256=files[f"{date}/receipt.json"],
                             original_publication=rec["original_publication"], actual_receipt=rec["actual_receipt"]))
    pd.DataFrame(receipts).to_parquet(stage / "issue_provenance.parquet", index=False)
    manifest = dict(version=OUTPUT.name, weather_release=WEATHER.name, weather_manifest_sha256=WEATHER_SHA,
                    phase3a_manifest_sha256=RELEASES[3][1], delay_hours=3,
                    files={}, products={})
    for name, wx in ((DAILY, pd.DataFrame(daily)), (HOURLY, pd.concat(hourly, ignore_index=True))):
        frame, entry = development_data(name, 3)
        result = integrate(frame, wx, name)
        if name == DAILY:
            manifest["bulletin_reconciliation"] = reconciliation(result, coverage)
        elif result.loc[~result.weather_point_missing, TARGET[name]].count() != coverage["hourly_overlap"]["three_quarters"]:
            raise ValueError("PM label overlap differs from audited release")
        result.to_parquet(stage / f"{name}.parquet", index=False, compression="zstd")
        manifest["products"][name] = dict(
            rows=len(result), labels=int(result[TARGET[name]].count()), missing_points=int(result.weather_point_missing.sum()),
            weather_nulls=result[columns(name)].isna().sum().to_dict(),
            base_features=entry["feature_columns"], weather_features=columns(name))
    manifest["files"] = {p.name: digest(p) for p in sorted(stage.glob("*.parquet"))}
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main():
    with TemporaryDirectory(dir=EXPERIMENTAL) as temp:
        stage = Path(temp) / "release"
        stage.mkdir()
        manifest = build(stage)
        if OUTPUT.exists():
            if read_json(OUTPUT / "manifest.json") != manifest:
                raise ValueError("Existing Phase 3B release differs")
            for filename, expected in manifest["files"].items():
                checked(OUTPUT / filename, expected)
        else:
            stage.rename(OUTPUT)
    print(json.dumps(manifest["bulletin_reconciliation"], indent=2))


if __name__ == "__main__":
    main()
