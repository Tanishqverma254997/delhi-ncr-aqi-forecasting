"""Publish an immutable release only after the exact approved cohort is present."""
from collections import Counter
import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil

from staged_coverage import report
from weather_checkpoints import staged_receipt
from weather_period import cohort, DEFAULT_START, DEFAULT_END, DAY

ROOT=Path("data/experimental")
CACHE=ROOT/"weather_census_v1"
REPORT=Path("reports/meteorology")

def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle,"sha256").hexdigest()

def weather_only_coverage(staging, selected):
    targets = {}
    rows = 0
    for day, evidence in selected.items():
        receipt = staged_receipt(staging, day)
        if receipt is None:
            continue
        if receipt["archive"] != evidence["full_pm_06"]:
            raise ValueError(f"Archive evidence mismatch on {day}")
        targets[str(day + DAY)] = dict(issue=str(day), archive=receipt["archive"],
                                       evidence_sha256=evidence["metadata_sha256"])
        rows += receipt["rows"]
    return dict(scope="weather_only", station_window_rows=rows, targets=targets)


def publish(start,end,*,audit=None,weather_only=False):
    weather_only = weather_only or end >= date(2025, 1, 1)
    selected=cohort(start,end)
    ledger={str(day):row for day,row in selected.items()}
    eligible=set(ledger)
    coverage=(weather_only_coverage(CACHE/"operational-staging",selected)
              if weather_only else report(eligible,write=False))
    actual={item["issue"] for item in coverage["targets"].values()}
    if actual!=eligible:
        raise ValueError(f"Selected period requires {len(eligible)} eligible issue dates; {len(actual)} verified, {len(eligible-actual)} missing.")
    dest=ROOT/f"operational_weather_v1_target_{start:%Y%m%d}_{end:%Y%m%d}"
    coverage_bytes=(json.dumps(coverage,sort_keys=True,indent=2)+"\n").encode()
    manifest={"version":dest.name,"target_start_ist":str(start),"target_end_ist":str(end),
              "target_calendar_days":(end-start).days+1,"archive_ineligible_target_days":(end-start).days+1-len(eligible),
              "target_years":dict(Counter(str((day+DAY).year) for day in sorted(selected))),"issue_dates":len(actual),"cycle_utc":6,
              "years":dict(Counter(d[:4] for d in sorted(actual))),
              "seasons":dict(Counter(ledger[d]["season"] for d in sorted(actual))),
              "archive_evidence":dict(Counter(ledger[d]["full_pm_06"] for d in sorted(actual))),
              "forecast_initialization_hour_utc":6,"issue_cutoff_hour_ist":"22:00","files":{}}
    hashes=manifest["files"]
    for day in sorted(actual):
        for name in ("native.npz","hourly.parquet","receipt.json"):
            rel=f"{day}/{name}"
            hashes[rel]=digest(CACHE/"operational-staging"/rel)
    hashes["coverage.json"]=hashlib.sha256(coverage_bytes).hexdigest()
    manifest["payload_bytes"]=sum((CACHE/"operational-staging"/name).stat().st_size
                                  for name in hashes if name!="coverage.json")+len(coverage_bytes)
    manifest["validation_inputs"]={name:digest(REPORT/name) for name in ("CENSUS_DATES.csv","STATION_GRID_POINTS.json")}
    if dest.exists():
        if json.loads((dest/"manifest.json").read_text())!=manifest or any(digest(dest/name)!=h for name,h in hashes.items()):
            raise ValueError("Existing immutable release differs")
        return audit(dest,start,end) if audit else None
    staging=dest.with_suffix(".building")
    staging.mkdir(exist_ok=True)
    for name,h in hashes.items():
        output=staging/name
        if output.is_file() and digest(output)==h:continue
        output.parent.mkdir(parents=True,exist_ok=True)
        part=output.with_suffix(".part")
        if name=="coverage.json":
            part.write_bytes(coverage_bytes)
        else:
            shutil.copyfile(CACHE/"operational-staging"/name,part)
        if digest(part)!=h:raise ValueError("Copy checksum mismatch")
        part.replace(output)
    (staging/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2),encoding="utf-8")
    result=audit(staging,start,end) if audit else None
    staging.rename(dest)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--target-start",type=date.fromisoformat,default=DEFAULT_START)
    parser.add_argument("--target-end",type=date.fromisoformat,default=DEFAULT_END)
    parser.add_argument("--weather-only", action="store_true")
    args=parser.parse_args()
    from audit_weather_release import audit
    dest=ROOT/f"operational_weather_v1_target_{args.target_start:%Y%m%d}_{args.target_end:%Y%m%d}"
    result=publish(args.target_start,args.target_end,audit=audit,weather_only=args.weather_only)
    audit_path=CACHE/(dest.name+"-audit.json")
    temporary=audit_path.with_suffix(".writing")
    temporary.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    temporary.replace(audit_path)
    print(json.dumps(result,indent=2))
