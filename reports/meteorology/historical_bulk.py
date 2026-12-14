"""Submit level-specific historical batches and retain provider request IDs for recovery."""
import argparse
import csv
from datetime import date
from pathlib import Path
import json
import hashlib

from narrow_bulk import CACHE, OUT, GROUPS, submit_once

def submit(start, end):
    ledger=Path("reports/meteorology/CENSUS_DATES.csv")
    frozen=json.loads(ledger.with_name("CENSUS_RESULTS.json").read_text())["csv_sha256"]
    if hashlib.sha256(ledger.read_bytes()).hexdigest()!=frozen:
        raise ValueError("Census ledger differs from its frozen manifest")
    with ledger.open() as source:
        eligible = {row["issue_date"] for row in csv.DictReader(source)
                    if row["full_pm_06"] in {"S", "L", "N", "G"}}
    if start > end or start not in eligible or end not in eligible:
        raise ValueError("Range endpoints must be eligible issue dates")
    batch = CACHE / ("historical-" + start + "-" + end)
    batch.mkdir(exist_ok=True)
    pending=[batch/(group+".json") for group in GROUPS if not (batch/(group+".json")).exists()]
    unresolved=[path.with_suffix(".submission") for path in pending if path.with_suffix(".submission").exists()]
    if unresolved:
        raise RuntimeError(f"Unresolved submission intent: {unresolved[0]}; preserve it and use exact reconciliation or --ncss-missing")
    if pending:
        from gdex_reconcile import account_history
        occupied=sum(row["status"]!="Set for Purge" for row in account_history())
        # Conservative stop using the observed account ceiling; the provider still decides capacity.
        if occupied+len(pending)>20:
            raise RuntimeError(f"GDEX capacity preflight deferred {len(pending)} writes with {occupied} retained requests")
    for group in GROUPS:
        path = batch / (group + ".json")
        if path.exists():
            continue
        control = json.loads((OUT / (group + ".json")).read_text())["control"]
        control["date"] = "/to/".join(date.fromisoformat(d).strftime("%Y%m%d0600") for d in (start,end))
        submit_once(path,control)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("start")
    parser.add_argument("end")
    args = parser.parse_args()
    submit(args.start, args.end)
