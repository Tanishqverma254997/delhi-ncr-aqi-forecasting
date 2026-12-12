"""Offline verification of the original freeze and restored development evidence."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FREEZE = "f868795527c309f09b2b9a04d76e734d15145af7718db243c36e493cef2c95c0"
METRICS = "6f07acb0d915f0748a3177222136c0a119d358ef56187fe5fe23fc0931816d41"
EVIDENCE = ROOT / "phase7/results_multi_tier"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(root=ROOT):
    directory = root / "phase8"
    manifest = directory / "frozen_models.json"
    history = directory / "historical_results"
    if digest(manifest) != FREEZE or digest(history / "metrics.csv") != METRICS:
        raise ValueError("Phase 8 manifest or historical metrics changed")
    for folder in (directory, history):
        if (folder / "freeze.sha256").read_text().strip() != FREEZE:
            raise ValueError("Phase 8 freeze receipt changed")
    frozen = json.loads(manifest.read_bytes())
    for name, expected in frozen["text_sha256_lf"].items():
        content = (root / name).read_text(encoding="utf8").encode()
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError(f"Frozen Phase 8 source changed: {name}")
    return frozen


def evidence_status(frozen, directory=EVIDENCE):
    status = {}
    for name, expected in frozen["evidence_sha256"].items():
        candidates = [directory / name, ROOT / "phase7/results" / name]
        if name == "folds.csv":
            candidates.append(ROOT / "phase4/results/folds.csv")
        available = [p for p in candidates if p.is_file()]
        if available and digest(available[0]) == expected:
            status[name] = "matched"
        else:
            status[name] = "mismatch" if available else "missing"
    return status


def require_evidence(frozen):
    problems = {k: v for k, v in evidence_status(frozen).items() if v != "matched"}
    if problems:
        raise ValueError(f"Restore verified phase7/results_multi_tier evidence: {problems}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    manifest = verify()
    print(f"Verified freeze, {len(manifest['text_sha256_lf'])} sources and Phase 8B metrics")
    print(json.dumps(evidence_status(manifest), indent=2))
    if args.strict:
        require_evidence(manifest)
