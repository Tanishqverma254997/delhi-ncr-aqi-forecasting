"""Recreate all release bytes offline, then discard only the temporary replay directory."""

import tempfile
from pathlib import Path
from unittest.mock import patch
from audit_cache import commit_json, read_json
from station_sources import D
from phase2.common import digest
import release
import labels


def main():
    result = {}
    with tempfile.TemporaryDirectory(prefix="phase2b-replay-", dir=D) as temp:
        copy = Path(temp)
        with patch.object(release, "BASE", copy), patch.object(labels, "BASE", copy):
            release.main(list(range(2016, 2026)))
            labels.main()
        for version in ("observations_v2", "bulletin_aqi_v1"):
            ref = D.parent / version
            m = read_json(ref / "manifest.json")
            if digest(copy / version / "manifest.json") != digest(
                ref / "manifest.json"
            ):
                raise ValueError("manifest not reproducible")
            for p, h in m["files"].items():
                release.checked(copy / version / p, h)
                release.checked(ref / p, h)
            result[version] = {
                "identical_files": len(m["files"]),
                "manifest_sha256": digest(ref / "manifest.json"),
            }
    commit_json(D / "replay.json", result)
    print(result)


if __name__ == "__main__":
    main()
