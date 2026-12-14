"""Validate stored acquisition checkpoints before resuming work."""
import hashlib
import json
from pathlib import Path

def validate_files(folder,files):
    for name,expected in files.items():
        path=(folder/name).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise ValueError(f"Missing checkpoint file {name}")
        with path.open("rb") as source:
            if hashlib.file_digest(source,"sha256").hexdigest()!=expected:
                raise ValueError(f"Checkpoint checksum mismatch for {name}")

def validate_recovery_sources(folder,sources):
    for source in sources:
        validate_files(folder,{source["path"]:source["sha256"]})
        if source.get("method")=="original_noaa_grib2_ranges":
            raw=source.get("messages",[])
            if len(raw)!=13:
                raise ValueError("Original NOAA recovery requires 13 GRIB messages per lead")
            validate_files(folder,{r["path"]:r["sha256"] for r in raw})
            index=(Path(source["path"]).parent/"aws-gap"/f"f{source['lead']:03}.idx").as_posix()
            validate_files(folder,{index:source["inventory_sha256"]})

def staged_receipt(staging,day):
    folder=staging/str(day)
    path=folder/"receipt.json"
    if not path.is_file():
        return None
    rec=json.loads(path.read_text())
    if rec["issue_date"]!=str(day) or set(rec["files"])!={"native.npz","hourly.parquet"}:
        raise ValueError(f"Invalid staged receipt for {day}")
    validate_files(folder,rec["files"])
    return rec

def window_receipt(folder,day):
    path=folder/f"{day}-windows.json"
    if not path.is_file():
        return None
    rec=json.loads(path.read_text())
    if (rec["day"]!=str(day) or rec["cycle_utc"]!=6 or rec["archive"] not in {"L","S","G","N"} or
        set(rec["points"])!={"Delhi","Shadipur"} or len(rec["hashes"])<4):
        raise ValueError(f"Invalid window checkpoint for {day}")
    windows={"bulletin_elapsed":6,"bulletin_future":18,"pm":24}
    for point in rec["points"].values():
        if set(point)!=set(windows) or any(len(point[name])!=hours or
                any("precip_mm" not in row for row in point[name]) for name,hours in windows.items()):
            raise ValueError(f"Window checkpoint has incomplete precipitation or hourly windows on {day}")
    validate_files(folder,rec["hashes"])
    for key in ("rain_fallback","lead_fallback","field_fallback"):
        validate_recovery_sources(folder,rec.get(key,{}).values())
    return rec
