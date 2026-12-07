"""Recover contiguous selected cycles from the provider's uncompressed PAX archives."""
import hashlib
import io
import tarfile
import requests
from concurrent.futures import ThreadPoolExecutor
from threading import local
from network_recovery import download, object_length, RangeProtocolError, TransferExhausted, event

def get_cycles(url, rows, dest_dir, group, *, exclude_cycles=()):
    offset = 0
    selected = {}
    for row in rows:
        name = row["wfile"]
        size = int(row["size"])
        # GDEX prepends one 512-byte PAX header and one 512-byte extension record.
        end = offset + 1536 + ((size + 511) // 512) * 512
        if name.split(".")[2].endswith("06") and name.split(".")[2] not in exclude_cycles:
            selected.setdefault(name.split(".")[2], []).append((offset,end,name,size))
        offset = end
    connections = local()
    def fetch(item):
        cycle,entries = item
        if not hasattr(connections,"session"):
            connections.session=requests.Session()
        first,last = entries[0][0],entries[-1][1]
        dest = dest_dir / (group + "-" + cycle + "-" + entries[0][2].split(".")[3] + ".tar")
        if not dest.exists():
            wire=dest.with_suffix(".wire")
            download(connections.session,url,wire,start=first,stop=last,limit=last-first)
            raw=wire.read_bytes()
            wire.unlink()
            raw += bytes(1024)
        else:
            raw = dest.read_bytes()
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            members = [(m.name,m.size) for m in archive if m.isfile()]
        if members != [(e[2],e[3]) for e in entries]:
            raise ValueError("Provider inventory order or TAR layout differs")
        if not dest.exists():
            part = dest.with_suffix(".part")
            part.write_bytes(raw)
            part.replace(dest)
        return dest.name,hashlib.sha256(raw).hexdigest()
    with ThreadPoolExecutor(max_workers=3) as workers:
        return dict(workers.map(fetch,selected.items()))


def recover_reordered(url,rows,dest_dir,group,*,exclude_cycles=()):
    """Use the weather-only TAR for an isolated GDEX bundle with shuffled member order."""
    from pathlib import Path
    from urllib.parse import urlsplit
    if not url.endswith(".grib2.nc.tar") or not all(r["wfile"].endswith(".grib2.nc") for r in rows):
        raise ValueError("Expected a weather-only delivery TAR")
    expected={r["wfile"]:int(r["size"]) for r in rows}
    selected={n:n.split(".")[2] for n in expected if n.split(".")[2].endswith("06") and n.split(".")[2] not in exclude_cycles}
    if not selected:
        return {}
    limit=sum(expected.values())+len(expected)*3072+10240
    wire=dest_dir/(group+"-"+Path(urlsplit(url).path).name+".wire")
    if not wire.is_file():
        with requests.Session() as session:
            try:
                length=object_length(session,url,limit)
                download(session,url,wire,start=0,stop=length,limit=limit)
            except RangeProtocolError:
                download(session,url,wire,limit=limit)
    try:
        if wire.stat().st_size>limit:
            raise ValueError("weather TAR exceeds transfer budget")
        with tarfile.open(wire,"r:") as source:
            members=source.getmembers()
            if len(members)!=len(expected) or {m.name:m.size for m in members if m.isfile()}!=expected:
                raise ValueError("Weather-only archive does not match provider inventory")
            last=max(m.offset_data+((m.size+511)//512)*512 for m in members)
            with wire.open("rb") as raw:
                raw.seek(last)
                if raw.read(1024)!=bytes(1024):
                    raise ValueError("Weather-only archive lacks TAR end markers")
            hashes={}
            for cycle in sorted(set(selected.values())):
                dest=dest_dir/(group+"-"+cycle+"-f003.tar")
                names=sorted(n for n in selected if selected[n]==cycle)
                if not dest.exists():
                    part=dest.with_suffix(".part")
                    with tarfile.open(part,"w") as out:
                        for name in names:
                            m=source.getmember(name)
                            with source.extractfile(m) as body:
                                out.addfile(m,body)
                    part.replace(dest)
                # Existing per-cycle copies must agree byte-for-byte with this delivery.
                with tarfile.open(dest) as local:
                    copied=local.getmembers()
                    if {m.name:m.size for m in copied} != {n:expected[n] for n in names} or len(copied)!=len(names):
                        raise ValueError("Local weather TAR member mismatch")
                    for name in names:
                        with local.extractfile(name) as a, source.extractfile(name) as b:
                            if hashlib.file_digest(a,"sha256").digest()!=hashlib.file_digest(b,"sha256").digest():
                                raise ValueError("Local weather TAR payload mismatch")
                hashes[dest.name]=hashlib.sha256(dest.read_bytes()).hexdigest()
    except (tarfile.TarError, ValueError):
        event("invalid-tar",archive=Path(urlsplit(url).path).name,group=group)
        wire.replace(wire.with_suffix(".invalid"))
        raise
    wire.unlink()
    return hashes
