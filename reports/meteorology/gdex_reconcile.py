"""Reconcile ambiguous GDEX submissions only when provider identity is exact."""
from datetime import datetime,timezone
from pathlib import Path
import json
import time

from narrow_bulk import CACHE,OUT,GROUPS,api,save

REQUIRED={"dsnum","startdate","enddate","parameters","product","level","nlat","slat","wlon","elon","ofmt","dates"}
BENCHMARK={k:1018472+i for i,k in enumerate(GROUPS)}
ACTIVE={"Completed","Error","Queued for Processing","Processing","Running","In Progress"}

def signature(record):
    pairs=[v.split("=",1) for v in record.get("rinfo","").split(";") if v]
    if any(len(p)!=2 for p in pairs):
        return None
    values=dict(pairs)
    if len(values)!=len(pairs) or set(values)!=REQUIRED or record.get("dsid")!="d084001":
        return None
    for key in ("parameters","product","level"):
        values[key]=tuple(sorted(values[key].split(",")))
    for key in ("nlat","slat","wlon","elon"):
        values[key]=float(values[key])
    return values

def matching_requests(group,intent,rows):
    control=dict(intent["control"])
    span=control.pop("date",None)
    benchmark=json.loads((OUT/(group+".json")).read_text())["control"]
    benchmark.pop("date",None)
    token=[signature(row) for row in rows if int(row["request_index"])==BENCHMARK[group]]
    if control!=benchmark or span is None or len(token)!=1 or token[0] is None:
        return None
    expected=dict(token[0])
    expected["startdate"],expected["enddate"]=(datetime.strptime(d,"%Y%m%d%H%M").strftime("%Y-%m-%d %H:%M")
                                                for d in span.split("/to/"))
    submitted=datetime.fromtimestamp(intent["submitted"],timezone.utc).date()
    return [row for row in rows if signature(row)==expected and row.get("date_rqst")
            and datetime.fromisoformat(row["date_rqst"]).date()>=submitted]

def reconcile(folder,rows):
    outcomes={}
    for group in GROUPS:
        path=folder/(group+".submission")
        if not path.is_file():
            continue
        intent=json.loads(path.read_text())
        current=folder/(group+".json")
        matches=matching_requests(group,intent,rows)
        ids=[str(r["request_index"]) for r in matches or []]
        outcomes[group]={"request_ids":ids,"state":"unmatched" if matches==[] else "ambiguous"}
        if matches is None or len(matches)!=1 or matches[0]["status"] not in ACTIVE:
            continue
        existing=json.loads(current.read_text()) if current.exists() else None
        if existing and (str(existing["id"])!=ids[0] or existing["control"]!=intent["control"]):
            continue
        if existing is None:
            save(current,dict(intent,id=ids[0],events=[],provider_reconciled=True))
        archive=path.with_suffix(".submission-adopted.json")
        if not archive.exists():
            save(archive,dict(intent,request_id=ids[0],provider_status=matches[0]["status"],
                              reconciled_at_unix=time.time()))
        # Preserve the initial intent even if the process was interrupted after writing the manifest.
        outcomes[group]["state"]="adopted"
    return outcomes

def account_history():
    rows=api("status")
    if not isinstance(rows,list):
        raise ValueError("Unexpected GDEX history response")
    return rows

if __name__=="__main__":
    import argparse
    from run_historical import runner_lock
    parser=argparse.ArgumentParser()
    parser.add_argument("--audit-only",action="store_true")
    args=parser.parse_args()
    with runner_lock():
        rows=account_history()
        result={}
        for folder in sorted({p.parent for p in CACHE.glob("historical-*/*.submission")}):
            if args.audit_only:
                result[folder.name]={p.stem:[str(r["request_index"]) for r in
                      matching_requests(p.stem,json.loads(p.read_text()),rows) or []]
                      for p in folder.glob("*.submission") if p.stem in GROUPS}
            else:
                result[folder.name]=reconcile(folder,rows)
        print(json.dumps(result,indent=2))
