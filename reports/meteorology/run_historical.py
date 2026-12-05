"""Resume historical acquisition in bounded batches, stopping on provider or verification failures."""
import argparse
from contextlib import contextmanager
import os
import re
from datetime import date
from pathlib import Path
import subprocess
import json
import hashlib
from network_recovery import event, TransferExhausted
import time

from collect_historical import collect
from historical_bulk import submit
from narrow_bulk import CACHE, GROUPS, save
from weather_period import cohort, DEFAULT_START, DEFAULT_END, DAY
from release_provider_staging import release

def staged(day):
    directory=CACHE/"operational-staging"/str(day)
    receipt=directory/"receipt.json"
    if not receipt.is_file():
        return False
    record=json.loads(receipt.read_text())
    files=record["files"]
    if record["issue_date"]!=str(day) or set(files)!={"native.npz","hourly.parquet"}:
        raise ValueError(f"Invalid staged receipt for {day}")
    if not all((directory/name).is_file() and hashlib.sha256((directory/name).read_bytes()).hexdigest()==digest
               for name,digest in files.items()):
        raise ValueError(f"Staged checksum mismatch for {day}")
    return True

def batches(selected):
    remaining={day for day in selected if not staged(day)}
    planned=[]
    for folder in sorted(CACHE.glob("historical-*")):
        match=re.fullmatch(r"historical-(\d{4}-\d{2}-\d{2})-(\d{4}-\d{2}-\d{2})",folder.name)
        if not folder.is_dir() or not match:
            continue
        first,last=map(date.fromisoformat,match.groups())
        dates={d for d in remaining if first<=d<=last}
        if not dates:
            continue
        planned.append((first,last,sorted(dates)))
        remaining.difference_update(dates)
    current=[]
    for day in sorted(remaining):
        if current and (day!=current[-1]+DAY or day.month!=current[-1].month):
            planned.append((current[0],current[-1],current))
            current=[]
        current.append(day)
    if current:
        planned.append((current[0],current[-1],current))
    return sorted(planned,key=lambda batch:batch[2][-1],reverse=True)

@contextmanager
def runner_lock():
    """An OS-held lock releases automatically if the process crashes."""
    lock=CACHE/"historical-runner.lock"
    with lock.open("a+b") as handle:
        if handle.tell()==0:
            handle.write(b"1")
            handle.flush()
        handle.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Another historical acquisition runner holds the lock") from None
        yield

def main(selected,release_completed=False,dry_run=False):
    for first,last,dates in batches(selected):
        folder=CACHE/f"historical-{first}-{last}"
        print(f"{first} through {last}: {len(dates)} selected unstaged dates",flush=True)
        if dry_run:
            continue
        whole={first+i*DAY for i in range((last-first).days+1)}
        if whole<=selected.keys():
            submit(str(first),str(last))
        elif not all((folder/(group+".json")).exists() for group in GROUPS):
            raise ValueError(f"Existing partial request overlaps the period boundary: {folder.name}")
        deadline=time.monotonic()+12*3600
        while time.monotonic()<deadline:
            if collect(folder):break
            time.sleep(60)
        else:
            raise TransferExhausted(f"GDEX still pending for {first} through {last} after 12 hours")
        pending=[str(d) for d in dates if not (folder/(str(d)+"-windows.json")).exists()]
        if pending:
            subprocess.run(["python","-B","reports/meteorology/verify_batch.py",str(folder),*pending],check=True)
        missing=[str(day) for day in dates if not staged(day)]
        if missing:
            subprocess.run(["python","-B","reports/meteorology/stage_weather.py",str(folder),*missing],check=True)
        if not all(staged(day) for day in dates):
            raise ValueError("Incomplete staged batch")
        if all(staged(day) for day in whole):
            save(folder/"validated.json",dict(issue_dates=[str(d) for d in sorted(whole)],cycle_utc=6))
            print("validated batch",first,last,flush=True)
            if release_completed:
                release(folder)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--target-start",type=date.fromisoformat,default=DEFAULT_START)
    parser.add_argument("--target-end",type=date.fromisoformat,default=DEFAULT_END)
    parser.add_argument("--release-completed-staging",action="store_true")
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    try:
        selected=cohort(args.target_start,args.target_end)
        if args.dry_run:
            main(selected,dry_run=True)
        else:
            with runner_lock():
                main(selected,args.release_completed_staging)
    except Exception as exc:
        event("runner-stopped",error=type(exc).__name__)
        raise
