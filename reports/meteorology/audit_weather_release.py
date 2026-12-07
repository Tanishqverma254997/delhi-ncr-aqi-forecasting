"""Verify the published forecast cohort, payload checksums and both forecast clocks."""
import argparse
from collections import Counter
from datetime import date,datetime,time,timezone,timedelta
import json
from pathlib import Path

import numpy as np
import pandas as pd

from weather_period import cohort,DAY,DEFAULT_START,DEFAULT_END,REPORT
from publish_weather import digest
from weather_checkpoints import staged_receipt

ROOT=Path("data/experimental")
REQUIRED=("TMP_L103_2","R_H_L103_2","U_GRD_L103_10","V_GRD_L103_10","HPBL_L1","PRES_L1",
          "TMP_L100_925","TMP_L100_850","HGT_L100_925","HGT_L100_850","precip_mm")
NATIVE_RAIN="A_PCP_L1_Accum_1"

def audit_native(path,receipt,day):
    leads=np.arange(3,40,3)
    with np.load(path,allow_pickle=False) as native:
        np.testing.assert_array_equal(native["lead_hours"],leads,err_msg=str(day))
        np.testing.assert_array_equal(np.sort(native["lat"]),np.arange(27,33.01,.25),err_msg=str(day))
        np.testing.assert_array_equal(np.sort(native["lon"]),np.arange(73,79.01,.25),err_msg=str(day))
        units=receipt["units"]
        if not set(REQUIRED[:-1])<=units.keys() or units.get(NATIVE_RAIN)!="kg m-2":
            raise ValueError(f"Incomplete native field or precipitation units on {day}")
        for field in units:
            values,mask=native[field],native[field+"_mask"]
            if values.shape!=(13,25,25) or mask.shape!=values.shape or mask.dtype!=bool:
                raise ValueError(f"Invalid native grid or mask for {field} on {day}")
            if not np.isfinite(values[~mask]).all():
                raise ValueError(f"Unmasked non-finite native {field} on {day}")
        rain=np.where(native[NATIVE_RAIN+"_mask"],np.nan,native[NATIVE_RAIN]).astype(float)
        increments=rain[1::2]-rain[:-1:2]
        if np.any(increments<-.001) or np.any(rain[::2]<-.001):
            raise ValueError(f"Invalid native precipitation accumulation on {day}")

def audit_partitions(root,ledger,manifest_files=None):
    """Check weather payloads without reading AQI, PM2.5 targets, or model results."""
    stations=json.loads((REPORT/"STATION_GRID_POINTS.json").read_bytes())["stations"]
    point_ids={r["id"] for r in stations} | {"Delhi_reference"}
    rows=0
    months=Counter()
    missing=[]
    for day,evidence in ledger.items():
        folder=root/str(day)
        if manifest_files is None:
            receipt=staged_receipt(root,day)
            if receipt is None:
                missing.append(str(day+DAY))
                continue
        else:
            receipt=json.loads((folder/"receipt.json").read_text())
            expected={name:manifest_files[f"{day}/{name}"] for name in ("native.npz","hourly.parquet")}
            if receipt["files"]!=expected:
                raise ValueError(f"Receipt hashes differ from manifest on {day}")
        if (receipt["issue_date"]!=str(day) or receipt["archive"]!=evidence["full_pm_06"] or
            receipt["actual_receipt"] is not None or receipt["original_publication"] is not None):
            raise ValueError(f"Invalid timing provenance on {day}")
        audit_native(folder/"native.npz",receipt,day)
        frame=pd.read_parquet(folder/"hourly.parquet")
        if len(frame)!=receipt["rows"] or frame.duplicated(["point","window","start_utc"]).any():
            raise ValueError(f"Invalid hourly row count or duplicate key on {day}")
        init=datetime.combine(day,time(6),timezone.utc)
        if datetime.fromisoformat(receipt["init_utc"])!=init:
            raise ValueError(f"Wrong cycle on {day}")
        reference=frame[frame.point.eq("Delhi_reference")]
        if not np.isfinite(reference[list(REQUIRED)]).all().all():
            raise ValueError(f"Missing required Delhi field on {day}")
        points=receipt["sites"]+receipt["reference_points"]
        if set(frame.point)!=point_ids or len(point_ids)!=points:
            raise ValueError(f"Unexpected point membership on {day}")
        if set(frame.window.unique())!={"bulletin_elapsed","bulletin_future","pm"}:
            raise ValueError(f"Unexpected forecast window on {day}")
        for name,offset,count in (("bulletin_elapsed",4.5,6),("bulletin_future",10.5,18),("pm",12.5,24)):
            expected_times=pd.date_range(init+timedelta(hours=offset),periods=count,freq="h")
            totals=frame.loc[frame.window.eq(name),"start_utc"].value_counts().sort_index()
            if list(totals.index)!=list(expected_times) or not totals.eq(points).all():
                raise ValueError(f"Invalid {name} UTC intervals on {day}")
        if frame.precip_mm.lt(0).any():
            raise ValueError(f"Negative hourly rain on {day}")
        rows+=len(frame)
        months[str(day+DAY)[:7]]+=1
    return dict(rows=rows,eligible_dates=len(ledger),verified_dates=len(ledger)-len(missing),
                verified_target_months=dict(sorted(months.items())),missing_target_dates=sorted(missing))

def audit(root,start,end):
    ledger=cohort(start,end)
    manifest=json.loads((root/"manifest.json").read_text())
    coverage=json.loads((root/"coverage.json").read_text())
    if (manifest["version"]!=f"operational_weather_v1_target_{start:%Y%m%d}_{end:%Y%m%d}" or
        manifest["target_start_ist"]!=str(start) or manifest["target_end_ist"]!=str(end) or
        manifest["forecast_initialization_hour_utc"]!=6 or manifest["issue_cutoff_hour_ist"]!="22:00"):
        raise ValueError("Release period or forecast clock differs from the selected cohort")
    if end>=date(2025,1,1) and coverage.get("scope")!="weather_only":
        raise ValueError("Holdout release must use weather-only coverage")
    if manifest["validation_inputs"]!={name:digest(REPORT/name) for name in ("CENSUS_DATES.csv","STATION_GRID_POINTS.json")}:
        raise ValueError("Release validation input checksum mismatch")
    expected={"coverage.json"}|{f"{day}/{name}" for day in ledger for name in ("native.npz","hourly.parquet","receipt.json")}
    actual={path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    if manifest["issue_dates"]!=len(ledger) or set(manifest["files"])!=expected or actual!=expected|{"manifest.json"}:
        raise ValueError("Release membership differs from the selected issue cohort")
    if set(coverage["targets"])!={str(d+DAY) for d in ledger}:
        raise ValueError("Release target coverage differs from the selected cohort")
    for name,sha in manifest["files"].items():
        if digest(root/name)!=sha:
            raise ValueError(f"Published checksum differs for {name}")
    summary=audit_partitions(root,ledger,manifest["files"])
    rows=summary["rows"]
    if rows!=coverage["station_window_rows"]:
        raise ValueError("Coverage row total differs from verified payload")
    result=dict(version=manifest["version"],manifest_sha256=digest(root/"manifest.json"),
                files=len(expected),issue_dates=len(ledger),rows=rows,payload_bytes=manifest["payload_bytes"])
    if coverage.get("scope")=="weather_only":
        if set(coverage)!={"scope","station_window_rows","targets"}:
            raise ValueError("Unexpected fields in weather-only coverage")
        for day,evidence in ledger.items():
            if coverage["targets"][str(day+DAY)]!=dict(issue=str(day),archive=evidence["full_pm_06"],
                                                       evidence_sha256=evidence["metadata_sha256"]):
                raise ValueError(f"Weather-only target provenance mismatch on {day}")
        result.update(scope="weather_only",target_months=summary["verified_target_months"])
    else:
        result.update(cpcb_bulletin_matches=coverage["national_overlap"],hourly_pm_matches=coverage["hourly_overlap"])
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--target-start",type=date.fromisoformat,default=DEFAULT_START)
    parser.add_argument("--target-end",type=date.fromisoformat,default=DEFAULT_END)
    parser.add_argument("--staging-only",action="store_true",help="Audit weather only, without loading pollution targets")
    args=parser.parse_args()
    path=ROOT/f"operational_weather_v1_target_{args.target_start:%Y%m%d}_{args.target_end:%Y%m%d}"
    if args.staging_only:
        staging=ROOT/"weather_census_v1"/"operational-staging"
        result=audit_partitions(staging,cohort(args.target_start,args.target_end))
    else:
        result=audit(path,args.target_start,args.target_end)
    print(json.dumps(result,indent=2))
