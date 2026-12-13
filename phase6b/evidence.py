"""Read immutable historical aggregates and externally pinned Phase 9 graphics."""
import csv
import hashlib
import io
import json
from pathlib import Path

from phase9.integrity import FREEZE, METRICS, ROOT


def historical(product, delay):
    content = (ROOT / "phase8/historical_results/metrics.csv").read_bytes()
    if hashlib.sha256(content).hexdigest() != METRICS:
        raise ValueError("Historical metrics checksum failed")
    results = {r["model"]: r for r in csv.DictReader(io.StringIO(content.decode()))
               if r["product"] == product and r["delay_hours"] == str(delay)
               and r["breakdown"] == "overall" and r["group"] == "all"}
    return results["point"], results["warning"]


def importance_png(directory, receipt, key, kind="importance_bar"):
    if key not in ("daily_point", "daily_warning", "hourly_point", "hourly_warning"):
        raise ValueError("Unknown model")
    root = Path(directory)
    raw = (root / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt:
        raise ValueError("Untrusted explanation manifest")
    info = json.loads(raw)
    if (info["kind"] != "full" or info["complete"] is not True or info["freeze"] != FREEZE
            or key not in info["models"] or not info["delay_sensitivity"] or not info["boundary_check"]):
        raise ValueError("Incomplete or incompatible explanation run")
    if kind not in ("importance_bar", "beeswarm", "waterfall"):
        raise ValueError("Unknown explanation figure")
    suffix = "_severe" if kind == "waterfall" else ""
    name = f"figures/{kind}_{key}{suffix}.png"
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid figure location")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != info["files"][name] or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid explanation graphic")
    return data
