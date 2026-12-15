"""Manual by default. Azure job writes only private artifacts, never the website."""

import argparse
import base64
import json
import os
import re
import uuid
from datetime import datetime, timedelta

from phase2.common import ROOT
from phase6a.contracts import IST
from phase9.integrity import verify
from phase13a import trial

from .snapshot import encode, once, project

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
            if not ALLOWED.fullmatch(name):
                raise ValueError("Unexpected checkpoint name")
            data = self.store.download_blob(item.name).readall()
            if name not in ("verified.json", "forecast.v1.json") and name.endswith(".json"):
                receipt, payload = json.loads(data)
                once(folder / name[:-5], base64.b64decode(payload, validate=True))
                data = base64.b64decode(receipt, validate=True)
            once(folder / name, data)
            self.saved.add(name)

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


def execute(store, target):
    from azure.core import MatchConditions

    lock = store.get_blob_client(f"{target}/run.lock")
    held = lock.upload_blob(uuid.uuid4().bytes, overwrite=False)
    try:
        folder = trial.BASE / str(target)
        checkpoints = Checkpoints(store, target)
        checkpoints.restore(folder)
        output = trial.run(target, checkpoint=checkpoints.sync)
        checkpoints.sync(folder)
        key = json.loads((folder / "verified.json").read_bytes())
        doc = project(output.read_bytes(), key, target)
        dest = store.get_blob_client(f"{target}/forecast.v2.json")
        payload = encode(doc)
        if dest.exists():
            if dest.download_blob().readall() != payload:
                raise ValueError("Existing snapshot differs")
        else:
            dest.upload_blob(payload, overwrite=False)
        print(
            json.dumps({"status": "completed", "target": str(target), "stations": len(key["stations"])})
        )
    finally:
        lock.delete_blob(etag=held["etag"], match_condition=MatchConditions.IfNotModified)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    if parser.parse_args().smoke:
        return smoke()
    if os.getenv("ENABLE_COLLECTION") != "approved":
        raise SystemExit("Collection disabled")
    from azure.identity import ManagedIdentityCredential
    from azure.keyvault.secrets import SecretClient
    from azure.storage.blob import BlobServiceClient

    start = datetime.now(IST)
    if start.hour < 21:
        raise SystemExit("Outside evening run window")
    target = start.date() + timedelta(days=1)
    identity = ManagedIdentityCredential()
    storage = BlobServiceClient(os.environ["STORAGE_URL"], credential=identity)
    bundle = ROOT / "data/serving/phase10/phase10a-v1"
    models, _ = trial.schemas()
    release = storage.get_container_client("release")
    names = ["manifest.json"] + [
        k + (".json" if k.startswith("daily_warning_") else ".ubj") for k in models
    ]
    for name in names:
        once(bundle / name, release.download_blob(name).readall())
    vault = SecretClient(vault_url=os.environ["VAULT_URL"], credential=identity)
    os.environ["CPCB_API_KEY"] = vault.get_secret("ogd-key").value
    try:
        execute(storage.get_container_client("issues"), target)
    except Exception as exc:  # noqa: BLE001 - report type only, never provider URLs or secrets
        print(json.dumps({"status": "failed", "target": str(target), "error": type(exc).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
