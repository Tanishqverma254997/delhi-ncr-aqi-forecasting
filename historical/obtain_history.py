"""Cache dated source files with transport provenance. Reruns reuse completed records."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime, timezone
import hashlib, json, sys, time, threading
from contextlib import contextmanager
import os
import requests

ROOT = Path.cwd()
D = ROOT / "data/experimental/historical_evidence"
P = ROOT / "data/experimental/phase2b_evidence"
PIN = "92d8e37904b1b3473dcffd71d20810895b197907"
sessions = threading.local()


@contextmanager
def writer(name):
    """The OS releases this lock if a worker exits or is interrupted."""
    D.mkdir(parents=True, exist_ok=True)
    with (D / ("writer-" + name + ".lock")).open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(
                "Another historical " + name + " writer is active"
            ) from exc
        yield


def session():
    if not hasattr(sessions, "s"):
        sessions.s = requests.Session()
    return sessions.s


def get(url, path, expected=None):
    path.parent.mkdir(exist_ok=True, parents=True)
    record = path.with_suffix(path.suffix + ".json")
    if record.exists():
        m = json.loads(record.read_text())
        if m.get("status") == 404:
            return m
        if m.get("sha256") and path.is_file():
            if expected and m["sha256"] != expected:
                raise ValueError("wrong saved source digest")
            if path.stat().st_size != m["bytes"]:
                raise ValueError("cached file size changed")
            return m
    m = {"url": url}
    for i in range(3):
        try:
            tmp = path.with_suffix(path.suffix + ".part")
            offset = tmp.stat().st_size if expected and tmp.exists() else 0
            headers = (
                {"Range": f"bytes={offset}-", "Accept-Encoding": "identity"}
                if offset
                else {}
            )
            with session().get(
                url, headers=headers, timeout=(12, 100), stream=True
            ) as r:
                m.update(
                    status=r.status_code,
                    last_modified=r.headers.get("Last-Modified"),
                    etag=r.headers.get("ETag"),
                    retrieved_utc=datetime.now(timezone.utc).isoformat(),
                )
                if r.status_code == 404:
                    break
                r.raise_for_status()
                append = r.status_code == 206 and offset > 0
                if append and not r.headers.get("Content-Range", "").startswith(
                    f"bytes {offset}-"
                ):
                    raise ValueError("wrong resume offset")
                with tmp.open("ab" if append else "wb") as f:
                    for b in r.iter_content(1024 * 1024):
                        f.write(b)
                with tmp.open("rb") as f:
                    sha = hashlib.file_digest(f, "sha256")
                if expected and sha.hexdigest() != expected:
                    tmp.replace(tmp.with_suffix(".rejected"))
                    raise ValueError("source checksum mismatch")
                if path.suffix == ".pdf":
                    with tmp.open("rb") as f:
                        if f.read(4) != b"%PDF":
                            raise ValueError("non-PDF response")
                tmp.replace(path)
                m.update(sha256=sha.hexdigest(), bytes=path.stat().st_size)
                m.pop("error", None)
                break
        except (requests.RequestException, ValueError) as exc:
            m["error"] = str(exc)[:250]
            time.sleep(1 + i)
    temp = record.with_suffix(".tmp")
    temp.write_text(json.dumps(m))
    temp.replace(record)
    return m


def national(day):
    f = day.strftime("%Y-%m-%d") + ".pdf"
    if (P / f).exists() or str(day) in gaps:
        return
    return get(
        "https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_"
        + day.strftime("%Y%m%d")
        + ".pdf",
        D / "pdf" / f,
    )


def main():
    global gaps
    inv = json.loads(
        (ROOT / "reports/historical-expansion/source-evidence.json").read_text()
    )
    if sys.argv[1] == "pdf":
        gaps = set(inv["bulletin_missing_delhi_dates"])
        dates = [
            date(2016, 1, 1) + timedelta(days=i)
            for i in range((date(2026, 1, 1) - date(2016, 1, 1)).days)
        ]
        with ThreadPoolExecutor(8) as pool:
            for i, _ in enumerate(pool.map(national, dates)):
                if i % 365 == 364:
                    print(i + 1, "dates processed", flush=True)
    elif sys.argv[1] == "sources":

        def raw(y):
            n = f"cpcb-air-quality-{y}.parquet"
            a = next(x for x in inv["vonter"] if x["year"] == y)
            m = get(
                f"https://github.com/Vonter/india-cpcb-aqi/releases/download/{y}/" + n,
                D / n,
                a["github_digest"].split(":")[-1],
            )
            if not m.get("sha256"):
                raise ValueError(f"{y} download incomplete: {m}")
            print(y, m["status"], flush=True)

        with ThreadPoolExecutor(3) as pool:
            list(pool.map(raw, [2019, 2020, 2021]))
        print(
            get(
                "https://api.github.com/repos/pradushan/cpcb/git/trees/"
                + PIN
                + "?recursive=1",
                D / "tree.json",
            ).get("status")
        )


if __name__ == "__main__":
    if sys.argv[1:] not in (["pdf"], ["sources"]):
        raise SystemExit("Specify pdf or sources")
    with writer(sys.argv[1]):
        main()
