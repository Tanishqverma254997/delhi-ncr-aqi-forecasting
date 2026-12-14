"""Bounded, credential-safe HTTP retry and durable staged-object transfers."""
import hashlib
import http.client
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

LOG = Path("data/experimental/weather_census_v1/network-errors.jsonl")
TRANSIENT = {408, 425, 429, 500, 502, 503, 504}
IO_ERRORS = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError,
             ConnectionResetError, http.client.IncompleteRead)

class RetryableTransfer(Exception):
    pass

class TransferExhausted(RuntimeError):
    pass

class RangeProtocolError(ValueError):
    pass

def event(operation, **fields):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), operation=operation, **fields))+"\n")

def retry(operation, action, attempts=4):
    for index in range(attempts):
        try:
            return action()
        except (*IO_ERRORS, RetryableTransfer) as error:
            event(operation, attempt=index+1, error=type(error).__name__,
                  detail=str(error) if isinstance(error, RetryableTransfer) else None)
            if index+1 == attempts:
                raise TransferExhausted(f"{operation}: exhausted {attempts} attempts ({type(error).__name__})") from None
            time.sleep(min(30, 2**index)+random.uniform(0, 1))

def check_status(response):
    if response.status_code in TRANSIENT:
        raise RetryableTransfer(f"HTTP {response.status_code}")
    if response.status_code >= 400 or response.is_redirect:
        raise RangeProtocolError(f"unexpected HTTP {response.status_code}")

def download(session, url, dest, *, start=None, stop=None, limit):
    """Write one object or half-open range. Stitch fragments only under a strong ETag."""
    partial = dest.with_suffix(dest.suffix+".download")
    meta = partial.with_suffix(partial.suffix+".json")
    identity = hashlib.sha256(url.encode()).hexdigest()
    operation = "download:"+Path(urlsplit(url).path).name
    first = start or 0
    began=time.monotonic()
    wire_bytes=0
    if stop is not None and not 0 < stop-first <= limit:
        raise RangeProtocolError("requested range exceeds transfer budget")

    def attempt():
        nonlocal wire_bytes
        record = json.loads(meta.read_text()) if partial.is_file() and meta.is_file() else {}
        resumable = (record.get("identity")==identity and record.get("start")==start and
                     record.get("stop")==stop and record.get("etag") and isinstance(record.get("length"),int))
        offset = partial.stat().st_size if resumable else 0
        if offset and not 0 < offset < record["length"] <= limit:
            offset = 0
        headers = {"Accept-Encoding":"identity"}
        if offset or start is not None:
            end = stop if stop is not None else record["length"]
            headers["Range"] = f"bytes={first+offset}-{end-1}"
        if offset:
            headers["If-Range"] = record["etag"]
        with session.get(url, headers=headers, stream=True, timeout=(15,75), allow_redirects=False) as r:
            check_status(r)
            if r.headers.get("Content-Encoding","identity").lower()!="identity":
                raise RangeProtocolError("encoded body cannot be byte-validated")
            etag = r.headers.get("ETag","")
            strong = etag if re.fullmatch(r'"[^"]+"',etag) else None
            declared = r.headers.get("Content-Length")
            size = int(declared) if declared and declared.isdecimal() else None
            if declared is not None and size is None:
                raise RangeProtocolError("invalid Content-Length")
            if offset and (r.status_code!=206 or strong!=record["etag"]):
                meta.unlink(missing_ok=True)
                raise RetryableTransfer("remote object validator changed; restarting transfer")
            if "Range" in headers:
                match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)",r.headers.get("Content-Range",""))
                if r.status_code!=206 or not match or (int(match[1]),int(match[2]))!=(first+offset,end-1):
                    raise RangeProtocolError("invalid Content-Range")
                if match[3]!="*" and int(match[3])<end:
                    raise RangeProtocolError("invalid total in Content-Range")
                if size is not None and size!=end-first-offset:
                    raise RangeProtocolError("range length disagrees with Content-Length")
                length=end-first
            else:
                if r.status_code!=200:
                    raise RangeProtocolError("unexpected whole-object response")
                length=size
            if length is not None and not 0 < length <= limit:
                raise RangeProtocolError("response exceeds transfer budget")
            with partial.open("ab" if offset else "wb") as file:
                tmp=meta.with_suffix(".writing")
                tmp.write_text(json.dumps(dict(identity=identity,start=start,stop=stop,etag=strong,length=length)))
                tmp.replace(meta)
                received=offset
                try:
                    for chunk in r.iter_content(4096):
                        received+=len(chunk)
                        wire_bytes+=len(chunk)
                        if received>limit or (length is not None and received>length):
                            raise RangeProtocolError("body exceeds expected length")
                        file.write(chunk)
                except IO_ERRORS as error:
                    # Keep messages and underlying URLs out of logs, but record the repeatable byte boundary.
                    raise RetryableTransfer(f"{type(error).__name__}; received={received}; expected={length}") from None
                if not received or (length is not None and received!=length):
                    raise RetryableTransfer(f"short body; received={received}; expected={length}")
        partial.replace(dest)
        meta.unlink(missing_ok=True)
    retry(operation,attempt)
    event("transfer-complete",archive=Path(urlsplit(url).path).name, start=start, stop=stop,
          payload_bytes=dest.stat().st_size, wire_body_bytes=wire_bytes, seconds=time.monotonic()-began)

def object_length(session,url,limit):
    def head():
        with session.head(url,headers={"Accept-Encoding":"identity"},timeout=(15,45),allow_redirects=False) as r:
            check_status(r)
            size=r.headers.get("Content-Length","")
            if r.status_code!=200 or not size.isdecimal() or not 0<int(size)<=limit:
                raise RangeProtocolError("no safe whole-object range length from HEAD")
            return int(size)
    return retry("archive-length:"+Path(urlsplit(url).path).name,head)
