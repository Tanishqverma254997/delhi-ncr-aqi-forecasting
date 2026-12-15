"""Manual by default. Azure job writes only private artifacts, never the website."""

import argparse
import base64
import json
import logging
import os
import re
import sqlite3
import uuid
from contextlib import closing, suppress
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from phase2.common import ROOT
from phase6a.contracts import IST, schedule_for
from phase9.integrity import verify
from phase13a import trial

from .snapshot import displayable, encode, once, project

ALLOWED = re.compile(
    r"(?:(?:site_\d+\.xlsx|f\d{3}\.grib2|(?:directory|\d{4}-\d{2}-\d{2})\.pdf|ogd\.json)\.json"
    r"|verified\.json|batch-[a-f0-9]{64}\.db|forecast\.v1\.json)"
)


def smoke():
    from azure.identity import ManagedIdentityCredential
    from azure.keyvault.secrets import SecretClient
    from azure.storage.blob import BlobServiceClient

    verify()
    models, sha = trial.schemas()
    if not (ManagedIdentityCredential and SecretClient and BlobServiceClient and len(models) == 8):
        raise ValueError("Missing runtime")
    if any((ROOT / name).exists() for name in [".git", ".env", ".aws", "data/experimental"]):
        raise ValueError("Unexpected private contents")
    print("Offline preflight", sha)


class Checkpoints:
    """Only restore expected leaf files. A verified marker is always written last."""

    def __init__(self, store, target):
        self.store = store
        self.prefix = f"{target}/inputs/"
        self.saved = set()

    def restore(self, folder):
        for item in self.store.list_blobs(name_starts_with=self.prefix):
            name = item.name.removeprefix(self.prefix)
            if not item.name.startswith(self.prefix) or not ALLOWED.fullmatch(name):
                raise ValueError("Unexpected checkpoint name")
            data = self.store.download_blob(item.name).readall()
            if name not in ("verified.json", "forecast.v1.json") and name.endswith(".json"):
                receipt, payload = json.loads(data)
                once(folder / name[:-5], base64.b64decode(payload, validate=True))
                data = base64.b64decode(receipt, validate=True)
            once(folder / name, data)
            self.saved.add(name)

        batches = list(folder.glob("batch-*.db"))
        if (
            len(batches) > 1
            or (batches and "verified.json" not in self.saved)
            or ("forecast.v1.json" in self.saved and not batches)
        ):
            raise ValueError("Orphan or ambiguous checkpoint")
        if batches:
            (db,) = batches
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
                if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError("Corrupt batch")
                ((identity, state, report),) = conn.execute("SELECT id,state,report FROM issues")
            key = json.loads((folder / "verified.json").read_bytes())
            result = json.loads(report)
            if not (
                identity == json.dumps([key["issue"], key["delay"], sorted(key["stations"])])
                and state == result["status"] == "completed"
                and result["result"]["inputs_sha256"] == db.stem[6:]
            ):
                raise ValueError("Uncommitted or mismatched batch")

    def sync(self, folder):
        paths = sorted(folder.iterdir(), key=lambda p: (p.name == "verified.json", p.name))
        for path in paths:
            name = path.name
            if name in self.saved or not ALLOWED.fullmatch(name):
                continue
            data = path.read_bytes()
            if name not in ("verified.json", "forecast.v1.json") and name.endswith(".json"):
                # A transfer and its exact receipt must survive a crash together.
                data = encode(
                    [base64.b64encode(x).decode() for x in (data, path.with_suffix("").read_bytes())]
                )
            self.store.upload_blob(self.prefix + name, data, overwrite=False)
            self.saved.add(name)


def diagnostic(target, stage, exc):
    # Never serialize messages, response bodies, file paths or provider URLs.
    status = getattr(exc, "status_code", None)
    if isinstance(exc, (ValueError, ConnectionError)) and re.fullmatch(r"HTTP [45]\d\d", str(exc)):
        status = int(str(exc)[5:])
    event = dict(
        status="failed",
        target=str(target),
        stage=stage,
        at=trial.now().isoformat(),
        error=type(exc).__name__,
    )
    if type(status) is int and 400 <= status < 600:
        event["http"] = status
    return event


def release_lock(lock, etag):
    from azure.core import MatchConditions

    lock.delete_blob(etag=etag, match_condition=MatchConditions.IfNotModified)


def execute(store, target, stage, secret):
    stage("lock")
    lock = store.get_blob_client(f"{target}/run.lock")
    held = lock.upload_blob(
        encode({"owner": uuid.uuid4().hex, "at": trial.now().isoformat()}), overwrite=False
    )
    try:
        with TemporaryDirectory() as scratch:
            stations = resume(store, target, stage, secret, Path(scratch))
    finally:
        try:
            release_lock(lock, held["etag"])
        except Exception:
            stage("unlock")
            raise
    print(json.dumps({"status": "completed", "target": str(target), "stations": stations}))


def resume(store, target, stage, secret, base):
    stage("restore")
    folder = base / str(target)
    checkpoints = Checkpoints(store, target)
    checkpoints.restore(folder)
    dest = store.get_blob_client(f"{target}/forecast.v2.json")
    exists = dest.exists()
    if exists and "forecast.v1.json" not in checkpoints.saved:
        raise ValueError("Orphan projection")
    if "verified.json" not in checkpoints.saved:
        if trial.now() >= schedule_for(trial.DAILY, target).issue:
            raise ValueError("No timely checkpoint")
        if "ogd.json.json" not in checkpoints.saved:
            stage("secret")
            os.environ["CPCB_API_KEY"] = secret()
    stage("preflight")
    output = trial.run(target, checkpoint=checkpoints.sync, stage=stage, base=base)
    stage("output_checkpoint")
    checkpoints.sync(folder)
    key = json.loads((folder / "verified.json").read_bytes())
    stage("projection")
    doc = project(output.read_bytes(), key, target)
    payload = encode(doc)
    now = trial.now()
    if not displayable(doc, now) or now >= datetime.fromisoformat(doc["pm25"]["start"]):
        raise ValueError("Outside issue window")
    if exists:
        if dest.download_blob().readall() != payload:
            raise ValueError("Existing snapshot differs")
    else:
        dest.upload_blob(payload, overwrite=False)
    return len(key["stations"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    if parser.parse_args().smoke:
        return smoke()
    if os.getenv("ENABLE_COLLECTION") != "approved":
        raise SystemExit("Collection disabled")
    logging.disable(logging.CRITICAL)
    start = datetime.now(IST)
    if start.hour < 21:
        raise SystemExit("Outside evening run window")
    target = start.date() + timedelta(days=1)
    store = None
    current = "identity"

    def stage(name):
        nonlocal current
        current = name

    try:
        from azure.identity import ManagedIdentityCredential
        from azure.keyvault.secrets import SecretClient
        from azure.storage.blob import BlobServiceClient

        identity = ManagedIdentityCredential()
        storage = BlobServiceClient(os.environ["STORAGE_URL"], credential=identity)
        store = storage.get_container_client("issues")
        stage("release")
        bundle = ROOT / "data/serving/phase10/phase10a-v1"
        models, _ = trial.schemas()
        release = storage.get_container_client("release")
        names = ["manifest.json"] + [
            k + (".json" if k.startswith("daily_warning_") else ".ubj") for k in models
        ]
        for name in names:
            once(bundle / name, release.download_blob(name).readall())

        def secret():
            vault = SecretClient(vault_url=os.environ["VAULT_URL"], credential=identity)
            return vault.get_secret("ogd-key").value

        execute(store, target, stage, secret)
    except Exception as exc:
        event = diagnostic(target, current, exc)
        print(json.dumps(event), flush=True)
        if store is not None and current != "lock":
            with suppress(Exception):
                store.upload_blob(
                    f"{target}/failures/{uuid.uuid4().hex}.json", encode(event), overwrite=False
                )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
