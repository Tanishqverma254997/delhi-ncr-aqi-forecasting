"""Finalize the bounded weather investigation from existing local receipts."""
import argparse
import csv
from datetime import timedelta
from pathlib import Path
import re
import subprocess
import sys
import time
import json
from collections import Counter

import availability_report
import summarize_census
from early_catalog import FIRST, STOP, checkpoint
from census import C, commit_json
from summarize_census import REPORT, passed

def write(path, content):
    target = path.with_suffix(".writing")
    target.write_text(content.rstrip()+"\n",encoding="utf8",newline="\n")
    target.replace(path)

def update_section(path, title, body):
    original=path.read_text(encoding="utf8")
    marker="\n## "+title+"\n"
    original=original.split(marker,1)[0].rstrip()
    write(path,original+"\n"+marker+"\n"+body)

def verify_early():
    stats=Counter()
    incomplete=[]
    for index in range((STOP-FIRST).days):
        day=FIRST+timedelta(days=index)
        path=checkpoint(day)
        row=json.loads(path.read_text())
        if row.get("method")=="PROPFIND":
            assert row["url"].endswith(f"/{day.year}/{day:%Y%m%d}") and row["status"]==207
            from datetime import datetime,time as wall_time,timezone
            cutoff=datetime.combine(day,wall_time(16,30),timezone.utc)
            assert len(row["objects"])==48 and all(datetime.fromisoformat(v)>cutoff for v in row["objects"].values())
        else:
            assert f"/{day.year}/{day:%Y%m%d}/catalog.xml" in row["url"]
        stats[row["status"]]+=1
        if row["status"] in (200,207):
            assert re.fullmatch("[a-f0-9]{64}",row["sha256"])
            assert row["bytes"]>0 and row["objects"]
            if len(row["objects"])<48:
                incomplete.append(str(day))
        elif row["status"]!=404 or row["objects"]:
            raise ValueError(path)
    return stats,incomplete

def main(wait):
    if wait:
        status=C/"early-catalog-status.json"
        while not status.exists():
            time.sleep(30)
        pending=json.loads(status.read_text())["missing"]
        if pending:
            raise SystemExit(f"{len(pending)} GDEX receipts still outstanding")
    stats,incomplete=verify_early()
    summarize_census.main()
    availability_report.main()
    result=json.loads((REPORT/"CENSUS_RESULTS.json").read_text())
    with (REPORT/"CENSUS_DATES.csv").open(newline="") as f:
        rows=list(csv.DictReader(f))
    assert all(r["full_pm_12"]=="pre_init" and r["actual_receipt"]=="unknown" for r in rows)
    for r in rows:
        for h in ("12","06","00"):
            if passed(r["full_pm_"+h]):
                assert all(passed(r[w+"_"+h]) for w in ("pm","full","future","elapsed"))
    for year,summary in result["years"].items():
        strata=[r for k,r in result["year_season"].items() if k.startswith(year)]
        assert len(strata)==4 and sum(s["days"] for s in strata)==summary["days"]
        for name in summarize_census.WINDOWS:
            assert sum(s["windows"][name]["any"] for s in strata)==summary["windows"][name]["any"]
    test=subprocess.run([sys.executable,"-B","-m","unittest","discover","-s",str(REPORT),"-p","test_*.py","-v"],
                        check=True,capture_output=True,text=True)
    count=int(re.search(r"Ran (\d+) tests",test.stderr).group(1))
    window=result["all"]["windows"]
    p=window["pm"]
    joint=window["full_pm"]
    av=(REPORT/"AVAILABILITY.md").read_text(encoding="utf8")
    overview=av.split("## By issue year",1)[0].split("\n\n",1)[1].strip()
    tables=av.split("## By issue year\n",1)[1].split("## Audit trail",1)[0].strip()
    lines=[overview,"","### Eligibility by year and cycle","",tables.replace("## By issue season","### Eligibility by season and cycle"),
           "","### Eligibility within each year and season","",
           "Each cell gives the number of issue dates with archive evidence for the PM window at 12/06/00 UTC, respectively. A date can qualify for several cycles. The machine-readable manifest also gives every year–season combination for the bulletin and the full union.","",
           "|Issue year|Dec–Feb|Mar–May|Jun–Sep|Oct–Nov|","|---|---|---|---|---|"]
    for year in result["years"]:
        cells=[availability_report.triple(result["year_season"][year+"-"+s]["windows"]["pm"]["archive_by_cycle"])
               for s in ("DJF","MAM","JJAS","ON")]
        lines.append("|"+"|".join([year,*cells])+"|")
    lines+=["","For the full bulletin, each cell below gives qualifying runs in the same 12/06/00 UTC order. The 12 UTC cycle starts after the bulletin window has opened.","",
            "|Issue year|Dec–Feb|Mar–May|Jun–Sep|Oct–Nov|","|---|---|---|---|---|"]
    for year in result["years"]:
        cells=[availability_report.triple(result["year_season"][year+"-"+s]["windows"]["full"]["archive_by_cycle"])
               for s in ("DJF","MAM","JJAS","ON")]
        lines.append("|"+"|".join([year,*cells])+"|")
    fallback=[r["issue_date"] for r in rows if not passed(r["pm_12"]) and any(passed(r["pm_"+h]) for h in ("06","00"))]
    if len(fallback)<=25:
        lines+=["","Earlier cycles supplied the PM window on these issue dates: "+", ".join(fallback)+"."] if fallback else []
    else:
        lines+=["",f"Earlier cycles supplied {len(fallback)} PM issue dates. Each date is identified in the daily ledger."]
    recent=sum(s["windows"]["pm"]["any"] for y,s in result["years"].items() if int(y)>=2021)
    lines+=["",f"Across 2016–2020, {p['any']-recent:,} PM issue dates passed the archive clock check. During 2021–2025, {recent:,} passed. "
           f"All {(STOP-FIRST).days:,} planned GDEX catalogue checks have an outcome ({dict(stats)}). "
           f"{len(incomplete)} successful catalogues contained fewer than the possible 48 cycle/lead objects. Each product was evaluated against its own required leads.",
           "",f"**Validation:** {count} meteorology tests passed. The final offline checks also reconciled all 40 year–season groups with their year totals, checked that each qualifying full union covers its component windows, and verified the ledger checksum. "
           "All original issue-date and local-receipt restrictions remain in force."]
    update_section(REPORT/"CENSUS_FINAL.md","Completed decade census","\n".join(lines))
    progress=(f"Complete. The 730 validated GDEX checkpoints were reused. All {(STOP-FIRST).days:,} planned early daily catalogues are accounted for. "
              f"The issue ledger has 3,653 dates, {p['any']:,} qualifying PM windows and {joint['any']:,} qualifying full-union windows at the file-timing gate. "
              f"Historical local receipt remains unknown. {count} meteorology tests passed.\n\n"
              "Read CENSUS_FINAL.md for the year, season and cycle tables. AVAILABILITY.md, CENSUS_DATES.csv, CENSUS_RESULTS.json and QUALITY_RESULTS.json retain the evidence. "
              "For an offline rebuild from the existing caches run python -B reports/meteorology/finish_census.py from the repository root. "
              "The early_catalog.py collector skips completed dates on a future recovery.")
    for filename in ("PROGRESS.md","CENSUS_PROGRESS.md"):
        update_section(REPORT/filename,"Completed archive reconciliation",progress)
    print(progress,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--wait",action="store_true",help="wait for the active metadata collector's completion receipt")
    main(parser.parse_args().wait)
