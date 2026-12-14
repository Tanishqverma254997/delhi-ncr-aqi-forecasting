"""Render the archive census by issuance date and season; no network calls."""
import csv
import json
from collections import Counter
from hashlib import sha256
from datetime import date,timedelta
from summarize_census import C, D, REPORT, passed, counts
from census import commit_json

def triple(values):
    return "/".join(str(values[str(h)]) for h in (12,6,0))

def main():
    result=json.loads((REPORT/"CENSUS_RESULTS.json").read_text())
    ledger=REPORT/"CENSUS_DATES.csv"
    assert sha256(ledger.read_bytes()).hexdigest()==result["csv_sha256"]
    with ledger.open(newline="") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==len({r["issue_date"] for r in rows})==3653
    first=date(2016,1,1)
    early_days=[first+timedelta(days=i) for i in range((date(2021,3,23)-first).days)]
    paths=[C/f"catalog-{d.year}"/f"{d}.json" for d in early_days]
    missing=[p.name for p in paths if not p.exists()]
    if missing:
        raise ValueError(f"{len(missing)} early daily catalogue checkpoints pending")
    archive=Counter()
    for path in paths:
        rec=json.loads(path.read_text())
        archive[rec["status"]]+=1
    directory_dates=set()
    for year in range(2016,2026):
        data=json.loads((C/f"gdex-year-{year}.json").read_text())["data"]
        directory_dates.update(d for d in data if d.startswith(str(year)))
    assert directory_dates=={r["issue_date"].replace("-","") for r in rows}
    whole=result["all"]["windows"]
    pm=whole["pm"]
    joint=whole["full_pm"]
    n=pm["any"]
    selected=[r for r in rows if any(passed(r[f"pm_{h}"]) for h in ("12","06","00"))]
    assert len(selected)==n and all(r["actual_receipt"]=="unknown" for r in rows)
    markup=["# Historical forecast availability at 22:00 IST","",
        f"**{n:,} of 3,653 issue dates ({n/3653:.1%}) have archive-timed PM-window objects. "
        f"{joint['any']:,} have archive-timed objects for a single run spanning both full windows.** "
        f"The six-hour assumed-delay sensitivity has {pm['assumed_6h_complete']:,} PM candidates with complete archived files. "
        "Historical project receipts are unknown on all 3,653 dates. The seasonal pilot independently validated required fields and decoded the full PM window on 19 dates.",
        "",f"The first and last qualifying PM issue dates are {selected[0]['issue_date']} and {selected[-1]['issue_date']}. "
        "Dates refer to the preceding evening. The 31 December 2025 issue forecasts 1 January 2026. The 1 January 2016 target would require the 31 December 2015 issue, outside this census.","",
        "## By issue year","",
        "The three cycle counts are in 12/06/00 UTC order. A day can qualify at multiple cycles. Selected counts use the freshest qualifying whole run. "
        "Full bulletin uses a single run covering both the six elapsed and eighteen future hours. The last column assumes exactly six hours of dissemination delay and requires the listed files to exist.","",
        "|Year|Issue days|PM archive by cycle|PM selected by cycle|Any PM|Future bulletin by cycle|Full bulletin by cycle|Full union, any|Assumed PM, any|",
        "|---|---:|---|---|---:|---|---|---:|---:|"]
    def append(label,item):
        w=item["windows"]
        p=w["pm"]
        markup.append(f"|{label}|{item['days']}|{triple(p['archive_by_cycle'])}|{triple(p['selected'])}|{p['any']}|{triple(w['future']['archive_by_cycle'])}|{triple(w['full']['archive_by_cycle'])}|{w['full_pm']['any']}|{p['assumed_6h_complete']}|")
    for year,item in result["years"].items():
        append(year,item)
    append("Total",result["all"])
    markup += ["","## By issue season","",
        "DJF is December–February, MAM March–May, JJAS June–September, ON October–November. Year is always the calendar year of the issue date. "
        "For every year × season × cycle, including separate counts for the elapsed, future, PM, full bulletin and shared-run windows, see the grouped JSON.","",
        "|Season|Issue days|PM archive by cycle|PM selected by cycle|Any PM|Future bulletin by cycle|Full bulletin by cycle|Full union, any|Assumed PM, any|",
        "|---|---:|---|---|---:|---|---|---:|---:|"]
    for s in ("DJF","MAM","JJAS","ON"):
        append(s,counts([r for r in rows if r["season"]==s]))
    nco=sum(json.loads(p.read_text())["data"].count("NOUS42") for p in C.glob("nco-*.json"))

    mark=f"Inspected {len(directory_dates):,} GDEX date directories in annual listings and {len(paths):,} daily listings through 22 March 2021 (HTTP status counts {dict(archive)}). "
    markup += ["","## Audit trail","",mark+f"The supplemental NOAA duty-meteorologist sample contained {nco} NOUS42 headers across twenty date windows. "
        "The thirteen-knot union reuses the same lead wherever both products require it. Timely file identity still needs a separate field and value gate.","",
        "In the date CSV, S means modern NOAA AWS, L legacy NOAA AWS, G Google Cloud generation and N NCAR/GDEX. Multiple letters indicate overlapping evidence. "
        "The value late denotes a complete retained bundle outside the admissible timestamp interval. Unknown means incomplete evidence. Pre_init marks a window that starts before that run's initialization. "
        "The metadata hash fingerprints the input digests used for each date. The grouped manifest records the CSV checksum. An early archive gap must never be interpreted as a historical NOAA outage.","",
        "The six-hour scenario admits 06 or 00 UTC when a complete retained bundle exists. The assumption by itself proves neither original publication nor project receipt. "
        "The cycle-selection policy and operational input masks can therefore be compared on common dates without treating an assumed delay as evidence.","",
        f"For {joint['any']:,} full-union candidate issue dates, 13 regional files at 270,112 bytes each project to {joint['any']*13*270112/1e9:.2f} GB of transfer. "
        f"Losslessly packed required levels project to {joint['any']*1.3*3033920/19/1e9:.2f} GB, before metadata and additional fields.","",
        "[Daily decisions](CENSUS_DATES.csv) · [All year × season counts](CENSUS_RESULTS.json) · [Investigation report](CENSUS_FINAL.md)"]
    (REPORT/"AVAILABILITY.md").write_text("\n".join(markup)+"\n",encoding="utf-8",newline="\n")

if __name__=="__main__":
    main()
