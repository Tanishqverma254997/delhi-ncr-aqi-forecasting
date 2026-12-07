"""Audit December pilot windows, archive eligibility, checksums and measured throughput."""
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
import hashlib
import json
import re

import numpy as np
import pandas as pd

from december_pilot_reference import CACHE,FOLDER,verify
from staged_coverage import report
from summarize_census import day_ledger
from weather_period import cohort

def audit():
    selected=cohort(date(2025,12,1),date(2025,12,7))
    comparison=verify()
    max_delta={}
    staged_bytes=0
    field_cells=0
    max_archive_offset=0
    matched_count=0
    for issue,evidence in selected.items():
        day=str(issue)
        assert day_ledger(issue)["metadata_sha256"]==evidence["metadata_sha256"]
        stamps=json.loads((CACHE/f"{issue:%Y%m%d}-6.json").read_text())["objects"]
        cutoff=datetime(issue.year,issue.month,issue.day,16,30,tzinfo=timezone.utc)
        init=cutoff.replace(hour=6,minute=0)
        for lead in range(3,40,3):
            stamp=datetime.fromisoformat(stamps[f"gfs.t06z.pgrb2.0p25.f{lead:03}"])
            assert init<=stamp<=cutoff
            max_archive_offset=max(max_archive_offset,(stamp-init).total_seconds())
            matched_count+=1
        source=json.loads((FOLDER/(day+"-windows.json")).read_text())
        p=CACHE/"operational-staging"/day
        receipt=json.loads((p/"receipt.json").read_text())
        assert receipt["actual_receipt"] is receipt["original_publication"] is None
        assert len(receipt["source_sha256"])==4
        for name,sha in receipt["source_sha256"].items():
            assert hashlib.sha256((FOLDER/name).read_bytes()).hexdigest()==sha
        for name,sha in receipt["files"].items():
            f=p/name
            assert hashlib.sha256(f.read_bytes()).hexdigest()==sha
            staged_bytes+=f.stat().st_size
        staged_bytes+=(p/"receipt.json").stat().st_size
        with np.load(p/"native.npz") as grid:
            masks=[n for n in grid.files if n.endswith("_mask")]
            assert set(masks)>={"DPT_L103_2_mask","SPF_H_L103_2_mask"}
            field_cells+=sum(grid[n].size for n in masks)
        data=pd.read_parquet(p/"hourly.parquet")
        assert len(data)==1920 and data.point.nunique()==40
        assert not data.duplicated(["point","window","start_utc"]).any()
        assert np.isfinite(data.select_dtypes("number")).all().all()
        for name,offset,n in (("bulletin_elapsed",4.5,6),("bulletin_future",10.5,18),("pm",12.5,24)):
            when=list(pd.date_range(init+timedelta(hours=offset),periods=n,freq="h"))
            sub=data[data.window==name]
            for _,g in sub.groupby("point"):
                assert sorted(g.start_utc)==when
            for loc,point in (("Delhi","Delhi_reference"),("Shadipur","site_113")):
                actual=sub[sub.point==point].sort_values("start_utc")
                scalar=pd.DataFrame(source["points"][loc][name])
                for key in scalar.columns.difference(["start_utc"]):
                    suffix=re.search(r"(L100|L103)(\d+)$",key)
                    target=key if suffix is None else key[:suffix.start(2)]+"_"+suffix[2]
                    np.testing.assert_allclose(actual[target],scalar[key],rtol=1e-10,atol=1e-8)
                    max_delta[target]=max(max_delta.get(target,0),float(np.abs(actual[target].to_numpy()-scalar[key].to_numpy()).max()))
    jobs=[json.loads((FOLDER/f"{group}.json").read_text()) for group in ("surface","screen","wind","pressure")]
    names={Path(e["web_path"]).name for job in jobs for e in job["inventory"] if e["web_path"].endswith(".tar")}
    start=min(job["submitted"] for job in jobs)
    events=[json.loads(line) for line in (CACHE/"network-errors.jsonl").read_text().splitlines()]
    transfers=[e for e in events if e["operation"]=="transfer-complete" and e["archive"] in names and datetime.fromisoformat(e["at"]).timestamp()>=start]
    finish=(FOLDER/"validated.json").stat().st_mtime
    final_payload=sum(e["payload_bytes"] for e in transfers)
    end_transfer=max(datetime.fromisoformat(e["at"]).timestamp() for e in transfers)
    info=report({str(d) for d in selected},write=False)
    output=dict(requests=[j["id"] for j in jobs],native_cells=field_cells,archive_objects_verified=matched_count,
                latest_copy_seconds_since_init=max_archive_offset,staged_bytes=staged_bytes,ncss_max_diff=comparison,
                max_delta=max_delta,coverage=info,transfer_events=len(transfers),
                transfer_payload_bytes=final_payload,wire_body_bytes=sum(e["wire_body_bytes"] for e in transfers),
                transfer_sum_seconds=sum(e["seconds"] for e in transfers),
                transfer_elapsed_seconds=end_transfer-min(datetime.fromisoformat(e["at"]).timestamp()-e["seconds"] for e in transfers),
                submit_to_stage_seconds=finish-start,last_transfer_to_stage_seconds=finish-end_transfer,
                retained_source_bytes=sum(f.stat().st_size for f in FOLDER.glob("*.tar")))
    temp=FOLDER/"pilot-results.part"
    temp.write_text(json.dumps(output,indent=2))
    temp.replace(FOLDER/"pilot-results.json")
    print(json.dumps({k:v for k,v in output.items() if k!="coverage"},indent=2))
    print({k:v for k,v in info.items() if k!="targets"})

if __name__=="__main__":
    audit()
