"""Probe mirror creation timestamps where NOAA S3 lacks a timely preferred run."""
from census import C, session, commit_json, cf, json, hashlib, time

def check(task):
    date, hour = task
    out = C / f"{date}-{hour}-gcp.json"
    if out.exists():
        return
    objects = {}
    receipts = []
    layouts = ["","atmos/"] if date <= "20210322" else ["atmos/"]
    for layout in layouts:
        prefix = f"gfs.{date}/{hour:02}/{layout}gfs.t{hour:02}z.pgrb2.0p25.f"
        params = dict(prefix=prefix,maxResults=100,fields="items(name,timeCreated,updated),nextPageToken")
        for attempt in range(3):
            r = session().get("https://storage.googleapis.com/storage/v1/b/global-forecast-system/o",
                              params=params,timeout=30)
            if r.ok:
                break
            time.sleep(2**attempt)
        r.raise_for_status()
        receipts.append(dict(url=r.url,bytes=len(r.content),sha256=hashlib.sha256(r.content).hexdigest()))
        for item in r.json().get("items",[]):
            name = item["name"].split("/")[-1]
            # Use the current generation's creation timestamp. An old generation may have existed.
            objects[name] = min(objects.get(name,item["timeCreated"]),item["timeCreated"])
    commit_json(out,dict(objects=objects,receipts=receipts))

if __name__ == "__main__":
    work = []
    for p in C.glob("*-decision.json"):
        states = json.loads(p.read_text())
        for h in (0,6,12):
            wanted = ["pm","future"] if h==12 else ["pm","full","future"]
            if any(not states[str(h)][k]["timely"] for k in wanted):
                work.append((p.name[:8],h))
    with cf.ThreadPoolExecutor(8) as pool:
        list(pool.map(check,work))
