"""Rebuild date and stratified timing ledgers offline from cached metadata."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET

from census import C, D, commit_json

REPORT = Path(__file__).resolve().parent
WINDOWS = {"pm":(18,45),"future":(15,36),"full":(9,36),"elapsed":(9,18),
           "future_pm":(15,45),"full_pm":(9,45)}
HOURS = (12,6,0)

def season(month):
    if month in (12,1,2):
        return "DJF"
    if month <= 5:
        return "MAM"
    return "JJAS" if month <= 9 else "ON"

def leads(window,cycle):
    low,high = WINDOWS[window]
    return range(low-cycle,high-cycle+1,3)

def evaluate(objects, required, init, cutoff):
    if not all(f in objects for f in required):
        return False, False
    return True, all(init <= objects[f] <= cutoff for f in required)

def times(objects):
    result = {}
    for key, stamp in objects.items():
        end = key.rsplit(".f",1)[-1]
        if end.isdigit() and stamp:
            result[int(end)] = datetime.fromisoformat(stamp)
    return result

def day_ledger(day):
    key = day.strftime("%Y%m%d")
    cutoff = datetime.combine(day,time(16,30),timezone.utc)
    hashes = {}
    def read(p):
        raw = p.read_bytes()
        hashes[p.name] = hashlib.sha256(raw).hexdigest()
        return raw
    gdex = C / f"catalog-{day.year}" / f"{day}.json"
    early = json.loads(read(gdex))["objects"] if gdex.exists() else {}
    row = dict(issue_date=str(day),season=season(day.month),actual_receipt="unknown")
    for cycle in HOURS:
        init = cutoff.replace(hour=cycle,minute=0)
        aws = C / f"{key}-{cycle}.json"
        pilot = D / f"{key}-{cycle}-objects.xml"
        mirrors = {}
        if pilot.exists():
            root = ET.fromstring(read(pilot))
            mirrors["S"] = times({n.findtext("{*}Key"):n.findtext("{*}LastModified") for n in root.findall("{*}Contents")})
        elif aws.exists():
            mirrors["S"] = times(json.loads(read(aws))["objects"])
        for suffix,symbol in [("legacy","L"),("gcp","G")]:
            other = C/f"{key}-{cycle}-{suffix}.json"
            if other.exists():
                mirrors[symbol] = times(json.loads(read(other))["objects"])
        if early:
            mirrors["N"] = {int(k.split("-")[1]):datetime.fromisoformat(v) for k,v in early.items()
                            if v and k.startswith(str(cycle)+"-")}
        for window in WINDOWS:
            checks = {src:evaluate(data,leads(window,cycle),init,cutoff) for src,data in mirrors.items()}
            timely = "".join(src for src,(_,passed) in checks.items() if passed)
            complete = any(exists for exists,_ in checks.values())
            row[f"{window}_{cycle:02}"] = "pre_init" if leads(window,cycle)[0] < 0 else timely or ("late" if complete else "unknown")
    row["metadata_sha256"] = hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    return row

def passed(value):
    return value not in ("late","unknown","pre_init")

def counts(rows):
    result={}
    for window in WINDOWS:
        cycle_counts = Counter()
        choices = Counter()
        for r in rows:
            eligible = [h for h in HOURS if passed(r[f"{window}_{h:02}"])]
            for h in eligible:
                cycle_counts[str(h)] += 1
            if eligible:
                choices[str(eligible[0])] += 1
        assumed = sum(any(r[f"{window}_{h:02}"]!="unknown" for h in (6,0)) for r in rows)
        result[window] = dict(archive_by_cycle={str(h):cycle_counts[str(h)] for h in HOURS},
                              selected={str(h):choices[str(h)] for h in HOURS},any=sum(choices.values()),
                              assumed_6h_complete=assumed)
    return dict(days=len(rows),windows=result)

def main():
    first=date(2016,1,1)
    days=[first+timedelta(days=i) for i in range((date(2026,1,1)-first).days)]
    months={p.stem:json.loads(p.read_text()) for p in C.glob("??????.json") if p.stem.isdigit()}
    assert len(months)==120 and all(m["truncated"]=="false" for m in months.values())
    aws_days={prefix[4:-1] for m in months.values() for prefix in m["prefixes"]}
    assert all((C/(d+"-decision.json")).exists() for d in aws_days)
    with ThreadPoolExecutor(10) as pool:
        rows=list(pool.map(day_ledger,days))
    dest=REPORT/"CENSUS_DATES.csv"
    tmp=dest.with_suffix(".writing")
    with tmp.open("w",encoding="utf8",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(dest)
    years=defaultdict(list)
    strata=defaultdict(list)
    for r in rows:
        year=r["issue_date"][:4]
        years[year].append(r)
        strata[year+"-"+r["season"]].append(r)
    commit_json(REPORT/"CENSUS_RESULTS.json",dict(all=counts(rows),years={y:counts(g) for y,g in years.items()},
                year_season={k:counts(g) for k,g in strata.items()},csv_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
                early_daily_catalogues=sum(1 for _ in C.glob("catalog-*/*.json"))))
if __name__=="__main__":
    main()
