"""Update the acquisition checkpoint from durable per-date receipts."""
import json
from pathlib import Path

ROOT=Path("data/experimental/weather_census_v1")
PROGRESS=Path("reports/meteorology/PROGRESS.md")
HEADING="## Phase 2C.4 verified acquisition totals"

def update():
    files=sorted((ROOT/"operational-staging").glob("*/receipt.json"))
    records=[json.loads(p.read_text()) for p in files]
    if not records:return
    days=[r["issue_date"] for r in records]
    current=PROGRESS.read_text(encoding="utf-8-sig")
    prefix,_,old_section=current.partition(HEADING)
    _,boundary,suffix=old_section.partition("\n## ")
    selected=sum("2022-12-31"<=day<="2025-12-30" for day in days)
    section=f"""
{HEADING}

{len(days):,} issue dates from the full census have staged regional and hourly data. The hourly tables contain {sum(r['rows'] for r in records):,} point-window rows. Each date uses the same 06 UTC initialization for both products. Staged dates span {min(days)} to {max(days)} with gaps. Membership is defined by individual receipts under `data/experimental/weather_census_v1/operational-staging/YYYY-MM-DD/`.

The mandatory 2023–2025 IST target period has {selected:,} of 1,096 dates staged. Use `python -B reports/meteorology/run_historical.py --dry-run` to inspect the plan without starting acquisition. Check existing request IDs before any resume. Staging is provisional until all release checks and target-overlap checks finish. A date's archive timing evidence describes availability on a distributor. Original publication and local historical receipt remain unknown.
"""
    temp=PROGRESS.with_suffix(".updating")
    temp.write_text(prefix.rstrip()+"\n\n"+section.lstrip()+("\n"+boundary+suffix if boundary else ""),encoding="utf-8")
    temp.replace(PROGRESS)
if __name__=="__main__":update()
