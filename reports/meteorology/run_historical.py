"""Resume historical acquisition in bounded batches, stopping on provider or verification failures."""
import argparse
from contextlib import contextmanager
import os
import re
from datetime import date
from pathlib import Path
import subprocess
import json
import sys
from importlib.util import find_spec
from network_recovery import event, TransferExhausted
import time

from collect_historical import collect
from historical_bulk import submit
from narrow_bulk import CACHE, GROUPS, save
from weather_period import cohort, DEFAULT_START, DEFAULT_END, DAY
from release_provider_staging import release
from weather_checkpoints import staged_receipt, window_receipt

REPORT=Path(__file__).resolve().parent
MAX_ATTEMPTS=3
POLL_SECONDS=25*60
RECOVERABLE=(ValueError,RuntimeError,OSError,AssertionError,KeyError)

def staged(day):
    return staged_receipt(CACHE/"operational-staging",day) is not None

def ready(day):
    try:
        return staged(day)
    except RECOVERABLE:
        # The normal validator reports the corruption and refuses to overwrite that partition.
        return False

def run_step(script,*args):
    subprocess.run([sys.executable,"-B",str(REPORT/script),*map(str,args)],check=True)

def batches(selected):
    remaining={day for day in selected if not ready(day)}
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

def process_day(folder,day,offline,*,allow_ncss=False):
    from stage_weather import produce
    from verify_batch import verify
    if staged(day):
        return
    if window_receipt(folder,day) is None:
        verify(folder,str(day),offline=offline,allow_ncss=allow_ncss)
    produce(folder,str(day))
    if not staged(day):
        raise ValueError("No verified staged receipt")

def prepare(folder,first,last,selected,offline):
    whole={first+i*DAY for i in range((last-first).days+1)}
    if offline:
        for group in GROUPS:
            checkpoint=folder/(group+".json")
            if not checkpoint.is_file() or not json.loads(checkpoint.read_text()).get("download_complete"):
                raise RuntimeError(f"Offline staging requires completed local deliveries: {folder.name} {group}")
        return whole
    if whole<=selected.keys():
        submit(str(first),str(last))
    elif not all((folder/(group+".json")).is_file() for group in GROUPS):
        raise ValueError(f"Existing partial request overlaps the period boundary: {folder.name}")
    deadline=time.monotonic()+POLL_SECONDS
    while time.monotonic()<deadline:
        if collect(folder):
            return whole
        time.sleep(45)
    raise TransferExhausted(f"Provider pending beyond this pass for {first} through {last}")

def prepare_ncss(folder,first,last):
    """Reuse real requests if deliverable. Never submit a POST in this mode."""
    folder.mkdir(exist_ok=True)
    try:
        for poll in range(3):
            if collect(folder,available_only=True):
                break
            if poll<2:
                time.sleep(30)
    except RECOVERABLE as exc:
        event("ncss-existing-delivery-unavailable",batch=folder.name,error=type(exc).__name__)
    return {first+i*DAY for i in range((last-first).days+1)}

def main(selected,release_completed=False,dry_run=False,offline=False,*,ncss_missing=False):
    plan=batches(selected)
    queue_path=CACHE/"unresolved-weather-dates.json"
    queue=json.loads(queue_path.read_text()) if queue_path.is_file() else {}
    if dry_run:
        for first,last,days in plan:
            print(f"{first} through {last}: {len(days)} selected unstaged dates")
        return
    if not offline:
        from gdex_reconcile import reconcile,account_history
        relevant={CACHE/f"historical-{first}-{last}" for first,last,_ in plan}
        with_intents={folder for folder in relevant if any(folder.glob("*.submission"))}
        if with_intents:
            try:
                rows=account_history()
                for folder in sorted(with_intents):
                    outcomes=reconcile(folder,rows)
                    if not ncss_missing and any(entry["state"]=="adopted" for entry in outcomes.values()):
                        for day,entry in queue.items():
                            if entry.get("batch")==folder.name and entry.get("error")=="RuntimeError" and "submission intent" in entry.get("detail","") and entry.get("strategy") is None:
                                entry.setdefault("previous",[]).append(dict(attempts=entry["attempts"],detail=entry["detail"]))
                                entry.update(attempts=0,state="pending",strategy="adopted")
                save(queue_path,queue)
            except RECOVERABLE as exc:
                if not ncss_missing:
                    raise
                print(f"GDEX reconciliation unavailable ({type(exc).__name__}); preserve saved intents",flush=True)
    if ncss_missing:
        for day in selected:
            entry=queue.get(str(day))
            if entry and entry.get("strategy")!="ncss-v1":
                entry.setdefault("previous",[]).append(dict(attempts=entry["attempts"],detail=entry.get("detail")))
                entry.update(attempts=0,state="pending",strategy="ncss-v1")
        save(queue_path,queue)
    previously_resolved=[str(day) for day in selected if str(day) in queue and ready(day)]
    for day in previously_resolved:
        del queue[day]
    if previously_resolved:
        save(queue_path,queue)

    def attempt(dates,folder):
        for day in dates:
            entry=queue.setdefault(str(day),{"attempts":0})
            entry.update(batch=folder.name,attempts=entry["attempts"]+1,
                         state="running",last_attempt_unix=time.time())
            if ncss_missing:
                entry["strategy"]="ncss-v1"
        save(queue_path,queue)

    def defer(dates,exc):
        for day in dates:
            entry=queue[str(day)]
            entry.update(state="exhausted" if entry["attempts"]>=MAX_ATTEMPTS else "pending",
                         error=type(exc).__name__,detail=str(exc)[:500])
            print(f"Deferred {day}: {type(exc).__name__}: {exc}",flush=True)
        save(queue_path,queue)

    for _ in range(MAX_ATTEMPTS):
        worked=False
        for first,last,original in plan:
            dates=[day for day in original if not ready(day) and queue.get(str(day),{}).get("attempts",0)<MAX_ATTEMPTS]
            if not dates:
                continue
            worked=True
            folder=CACHE/f"historical-{first}-{last}"
            print(f"{first} through {last}: {len(dates)} selected unstaged dates",flush=True)
            attempt(dates,folder)
            try:
                whole=prepare_ncss(folder,first,last) if ncss_missing else prepare(folder,first,last,selected,offline)
            except RECOVERABLE as exc:
                # A failed or uncertain group submission must not erase earlier accepted groups.
                defer(dates,exc)
                continue
            for day in dates:
                try:
                    if ncss_missing:
                        process_day(folder,day,offline,allow_ncss=True)
                    else:
                        process_day(folder,day,offline)
                except RECOVERABLE as exc:
                    defer([day],exc)
                else:
                    queue.pop(str(day),None)
                    save(queue_path,queue)
            if all(ready(day) for day in whole):
                save(folder/"validated.json",dict(issue_dates=[str(d) for d in sorted(whole)],cycle_utc=6))
                print("validated batch",first,last,flush=True)
                if release_completed:
                    try:
                        release(folder)
                    except RECOVERABLE as exc:
                        event("staging-release-deferred",batch=folder.name,error=type(exc).__name__)
                        print(f"Temporary release deferred for {folder.name}: {exc}",flush=True)
        if not worked:
            break
    unresolved=[str(day) for day in selected if not ready(day)]
    if unresolved:
        raise RuntimeError(f"{len(unresolved)} selected dates remain unresolved; see {queue_path}. No release published.")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--target-start",type=date.fromisoformat,default=DEFAULT_START)
    parser.add_argument("--target-end",type=date.fromisoformat,default=DEFAULT_END)
    parser.add_argument("--release-completed-staging",action="store_true")
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--offline",action="store_true",help="Use only completed local downloads")
    parser.add_argument("--ncss-missing",action="store_true",help="Use existing GDEX deliveries and fill gaps via NCSS without sending new bulk requests")
    parser.add_argument("--publish",action="store_true",help="Publish and audit after every selected day passes")
    args=parser.parse_args()
    if args.offline and args.ncss_missing:
        parser.error("--offline and --ncss-missing cannot be combined")
    if args.offline and args.release_completed_staging:
        parser.error("--offline cannot release remote staging")
    if not args.dry_run:
        modules=("numpy","pandas","scipy","pyarrow")+(("dotenv",) if not args.offline and not args.ncss_missing and not os.environ.get("GDEX_API_TOKEN") else ())
        missing=[module for module in modules if find_spec(module) is None]
        if missing:
            parser.error(f"{sys.executable} is missing {', '.join(missing)}; install the dependencies in this environment")
    try:
        selected=cohort(args.target_start,args.target_end)
        if args.dry_run:
            main(selected,dry_run=True)
        else:
            with runner_lock():
                main(selected,args.release_completed_staging,offline=args.offline,ncss_missing=args.ncss_missing)
                if args.publish:
                    run_step("publish_weather.py","--target-start",args.target_start,"--target-end",args.target_end)
    except Exception as exc:
        event("runner-stopped",error=type(exc).__name__)
        raise
