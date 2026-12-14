"""Select archive-qualified GFS issues by inclusive next-day IST target dates."""
import csv
from datetime import date,timedelta
import hashlib
import json
from pathlib import Path

REPORT=Path("reports/meteorology")
DEFAULT_START=date(2023,1,1)
DEFAULT_END=date(2025,12,31)
DAY=timedelta(days=1)

def cohort(start,end):
    if not date(2016,1,2)<=start<=end<=date(2026,1,1):
        raise ValueError("Target dates must fall inside the frozen historical census")
    ledger=REPORT/"CENSUS_DATES.csv"
    frozen=json.loads((REPORT/"CENSUS_RESULTS.json").read_text())["csv_sha256"]
    if hashlib.sha256(ledger.read_bytes()).hexdigest()!=frozen:
        raise ValueError("Frozen census hash mismatch")
    with ledger.open() as source:
        issues={date.fromisoformat(row["issue_date"]):row for row in csv.DictReader(source)
                if row["full_pm_06"] in {"L","S","N","G"}}
    if len(issues)!=1770:
        raise ValueError("Frozen census eligibility changed")
    selected={day:row for day,row in issues.items() if start<=day+DAY<=end}
    if not selected:
        raise ValueError("Selected target period has no archive-qualified issue dates")
    return selected
