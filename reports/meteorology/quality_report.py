"""Publish bounded quality evidence and receipts without committing forecast payloads."""
from pathlib import Path
from collections import Counter
import json
from statistics import mean, median
from census import C,D,commit_json,hashlib
from summarize_census import REPORT

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def main():
    terrain=read(C/"grid-diagnostics.json")
    thermo=read(C/"thermo.json")
    airport=read(C/"airport.json")
    pairs=airport.pop("pairs")
    airport["possible_pairs"]=190
    airport["diurnal"]={}
    for name,is_day in [("06-18 IST",True),("18-06 IST",False)]:
        selected=[r for r in pairs if (6 <= (int(r["valid"][11:13])+5.5)%24 <18)==is_day]
        airport["diurnal"][name]=dict(n=len(selected),t=mean(r["t"] for r in selected),rh=mean(r["rh"] for r in selected))
    bounded={}
    for p in sorted(C.glob("*-moisture.json")):
        bounded[p.name[:10]]=read(p)
    nc=[read(p) for p in D.glob("*.nc.json")]
    storage=read(C/"storage.json")
    def timing(rows):
        seconds=sum(r["seconds"] for r in rows)
        size=sum(r["bytes"] for r in rows)
        return dict(requests=len(rows),bytes=size,request_seconds=seconds,
                    median_seconds=median(r["seconds"] for r in rows),mean_seconds=seconds/len(rows),
                    median_bytes=median(r["bytes"] for r in rows),bytes_per_s=size/seconds)
    raw=[read(p) for p in C.glob("*.grb.json")]
    sampled=[p for pattern in ("*.grb.json","*-airport-input.json","*-dew.json","point-batch-response.json",
                               "*.nc.json","*.idx.json","pilot-terrain-receipt.json","gdex-bulk-template.json",
                               "nco-*.json","google-year-*.json","gdex-year-*.json") for p in C.glob(pattern)]
    receipts={p.name:{k:v for k,v in read(p).items() if k in {"url","bytes","sha256","offset","inventory","seconds"}}
              for p in sampled}
    output=dict(thermodynamics=thermo,airport=airport,native_grib=terrain,cross_check=bounded,
                dual_window=read(C/"dual-window.json"),point_batch=read(C/"point-batch.json"),
                point_snapshot=read(C/"point-batch-response.json")["data"]["results"][0]["snapshotId"],
                benchmark=dict(pilot_ncss=timing(nc),new_ncss=timing([read(p) for p in C.glob("*.nc.json")]),
                               six_grib_fields=timing(raw),packing={k:sum(r[k] for r in storage) for k in
                               ("source_bytes","packed_bytes","seconds","cpu_seconds")}),receipts=receipts)
    commit_json(REPORT/"QUALITY_RESULTS.json",output)
if __name__=="__main__":
    main()
