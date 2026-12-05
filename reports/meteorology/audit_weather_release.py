"""Verify the published forecast cohort, payload checksums and both forecast clocks."""
import argparse
from datetime import date,datetime,time,timezone,timedelta
import json
from pathlib import Path

import numpy as np
import pandas as pd

from weather_period import cohort,DAY,DEFAULT_START,DEFAULT_END
from publish_weather import digest

ROOT=Path("data/experimental")
REQUIRED=("TMP_L103_2","R_H_L103_2","U_GRD_L103_10","V_GRD_L103_10","HPBL_L1","PRES_L1",
          "TMP_L100_925","TMP_L100_850","HGT_L100_925","HGT_L100_850","precip_mm")

def audit(root,start,end):
    ledger=cohort(start,end)
    manifest=json.loads((root/"manifest.json").read_text())
    coverage=json.loads((root/"coverage.json").read_text())
    expected={"coverage.json"}|{f"{day}/{name}" for day in ledger for name in ("native.npz","hourly.parquet","receipt.json")}
    if manifest["issue_dates"]!=len(ledger) or set(manifest["files"])!=expected:
        raise ValueError("Release membership differs from the selected issue cohort")
    if set(coverage["targets"])!={str(d+DAY) for d in ledger}:
        raise ValueError("Release target coverage differs from the selected cohort")
    for name,sha in manifest["files"].items():
        if digest(root/name)!=sha:
            raise ValueError(f"Published checksum differs for {name}")
    rows=0
    for day,evidence in ledger.items():
        folder=root/str(day)
        receipt=json.loads((folder/"receipt.json").read_text())
        if (receipt["issue_date"]!=str(day) or receipt["archive"]!=evidence["full_pm_06"] or
            receipt["actual_receipt"] is not None or receipt["original_publication"] is not None):
            raise ValueError(f"Invalid timing provenance on {day}")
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
        if set(frame.window.unique())!={"bulletin_elapsed","bulletin_future","pm"}:
            raise ValueError(f"Unexpected forecast window on {day}")
        for name,offset,count in (("bulletin_elapsed",4.5,6),("bulletin_future",10.5,18),("pm",12.5,24)):
            expected_times=pd.date_range(init+timedelta(hours=offset),periods=count,freq="h")
            totals=frame.loc[frame.window.eq(name),"start_utc"].value_counts().sort_index()
            if not totals.index.equals(expected_times) or not totals.eq(points).all():
                raise ValueError(f"Invalid {name} UTC intervals on {day}")
        if frame.precip_mm.lt(0).any():
            raise ValueError(f"Negative hourly rain on {day}")
        rows+=len(frame)
    if rows!=coverage["station_window_rows"]:
        raise ValueError("Coverage row total differs from verified payload")
    return dict(version=manifest["version"],manifest_sha256=digest(root/"manifest.json"),
                files=len(expected),issue_dates=len(ledger),rows=rows,cpcb_bulletin_matches=coverage["national_overlap"],
                hourly_pm_matches=coverage["hourly_overlap"],payload_bytes=manifest["payload_bytes"])

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--target-start",type=date.fromisoformat,default=DEFAULT_START)
    parser.add_argument("--target-end",type=date.fromisoformat,default=DEFAULT_END)
    args=parser.parse_args()
    path=ROOT/f"operational_weather_v1_target_{args.target_start:%Y%m%d}_{args.target_end:%Y%m%d}"
    print(json.dumps(audit(path,args.target_start,args.target_end),indent=2))
