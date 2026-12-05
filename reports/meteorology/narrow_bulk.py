"""Time and checkpoint the four level-specific GDEX benchmark requests."""
from pathlib import Path
import hashlib
import json
import time
import tarfile
import requests
from gdex_auth import load_gdex_token
from network_recovery import check_status, retry, RetryableTransfer, IO_ERRORS, RangeProtocolError, event, download, object_length

CACHE = Path("data/experimental/weather_census_v1")
OUT = CACHE / "narrow-2024101506"
GROUPS = {"surface": ("SFC:0","HPBL/PRES/A PCP"), "screen": ("HTGL:2","TMP/DPT/R H/SPF H"),
          "wind": ("HTGL:10","U GRD/V GRD"), "pressure": ("ISBL:925/850","TMP/HGT")}

def save(path, value):
    tmp = path.with_suffix(".writing")
    tmp.write_text(json.dumps(value,indent=2))
    tmp.replace(path)

def api(endpoint, control=None):
    def request():
        with requests.request("POST" if control is not None else "GET","https://gdex.ucar.edu/api/"+endpoint+"/",
                              params={"token":load_gdex_token()},json=control,allow_redirects=False,timeout=(15,60)) as response:
            check_status(response)
            try:
                payload=response.json()
            except ValueError:
                raise RetryableTransfer("invalid JSON response") from None
        if payload.get("status")!="ok":
            raise RuntimeError("GDEX returned a rejected API response")
        return payload["data"]

    if control is None:
        return retry("gdex:"+endpoint,request)
    # The provider may have accepted the POST before a response was lost.
    try:
        return request()
    except (*IO_ERRORS,RetryableTransfer,RangeProtocolError):
        event("submit-outcome-unknown")
        raise RuntimeError("GDEX submission outcome unknown; reconcile the saved intent before retry") from None

def submit_once(path,control):
    if path.exists():
        return
    intent=path.with_suffix(".submission")
    try:
        with intent.open("x") as pending:
            json.dump(dict(control=control,submitted=time.time()),pending,indent=2)
    except FileExistsError:
        raise RuntimeError(f"Unresolved submission intent: {intent}; reconcile with GDEX status") from None
    began=json.loads(intent.read_text())["submitted"]
    result=api("submit",control)
    save(path,dict(control=control,id=result["request_id"],submitted=began,events=[]))
    intent.unlink()
    print(path.stem,result["request_id"],flush=True)

def main():
    OUT.mkdir(exist_ok=True)
    for name,(level,params) in GROUPS.items():
        p=OUT/(name+".json")
        if p.exists():continue
        c=json.loads((CACHE/"bulk-2024101506-control.json").read_text())
        c.update(level=level,param=params)
        if name!="surface":
            c["product"]="/".join(x for x in c["product"].split("/") if "Forecast" in x)
        submit_once(p,c)
    while True:
        done=True
        for name in GROUPS:
            p=OUT/(name+".json");j=json.loads(p.read_text())
            dest=OUT/(name+".tar")
            if "sha256" in j and dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest()==j["sha256"]:continue
            state=api("status/"+str(j["id"]))["status"]
            if not j["events"] or j["events"][-1][0]!=state:
                j["events"].append([state,time.time()]);save(p,j);print(name,state,flush=True)
            if state!="Completed":
                if any(s in state.lower() for s in ("error","fail","purge","cancel")):raise RuntimeError(state)
                done=False;continue
            inv=api("get_req_files/"+str(j["id"]))
            urls={x["web_path"] for x in inv["web_files"]}
            if len(urls)!=1 or int(inv["total_size"])>3506472:raise RuntimeError("Unexpected size or partitioning: "+name)
            url=urls.pop()
            assert url.startswith("https://request.gdex.ucar.edu/") and url.endswith(".tar")
            begin=time.time()
            wire=dest.with_suffix(".wire")
            with requests.Session() as session:
                length=object_length(session,url,3506472)
                download(session,url,wire,start=0,stop=length,limit=3506472)
            expected={entry["wfile"]:int(entry["size"]) for entry in inv["web_files"]}
            with tarfile.open(wire,"r:") as archive:
                members=archive.getmembers()
                if len(members)!=len(expected) or {m.name:m.size for m in members if m.isfile()}!=expected:
                    raise ValueError("Benchmark archive differs from provider inventory")
            wire.replace(dest)
            j.update(download_start=begin,download_end=time.time(),bytes=dest.stat().st_size,
                     sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),members=inv["web_files"])
            save(p,j)
        if done:return
        time.sleep(15)

if __name__=="__main__":main()
