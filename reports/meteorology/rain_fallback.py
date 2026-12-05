"""Retrieve the same as-issued rain accumulation when a GDEX subset omitted it."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import netcdf_file
import requests

from network_recovery import download, RangeProtocolError

KEY = "A_PCP_L1_Accum_1"
HOST = "https://thredds.rda.ucar.edu/thredds/ncss/grid/files/g/d084001"

def decode(path, day, lead, lat, lon):
    duration = 3 if lead % 6 else 6
    clock = f"Hour since {day}T06:00:00Z".encode()
    with netcdf_file(path,mmap=False) as nc:
        v=nc.variables
        if v["reftime"].units != clock or v["reftime"].data.item() != 0:
            raise ValueError("Rain fallback has wrong initialization")
        found=[]
        for name,a in v.items():
            if not name.startswith("Total_precipitation_surface_") or a.dimensions[-2:] != ("latitude","longitude"):
                continue
            t=v[a.dimensions[0]]
            if a.units!=b"kg.m-2" or t.units!=clock:
                raise ValueError("Rain fallback has unexpected units")
            for i,bounds in enumerate(v[t.bounds.decode()][:]):
                if tuple(bounds)==(lead-duration,lead):
                    found.append((a[i].copy(),getattr(a,"_FillValue",None),getattr(a,"missing_value",None)))
        if len(found)!=1:
            raise ValueError(f"{day} +{lead}h rain fallback requires one exact accumulation interval")
        y=v["latitude"][:]; x=v["longitude"][:]
        np.testing.assert_array_equal(np.sort(y),np.sort(lat))
        np.testing.assert_array_equal(np.sort(x),np.sort(lon))
        grid,fill,missing=found[0]
        grid=grid[np.ix_(np.argsort(y)[np.argsort(np.argsort(lat))],np.argsort(x)[np.argsort(np.argsort(lon))])]
        mask=~np.isfinite(grid)|(np.abs(grid)>1e15)
        for flag in (fill,missing):
            if flag is not None:
                mask|=grid==flag
        return grid,mask

def recover(folder,day,lead,lat,lon):
    duration=3 if lead%6 else 6
    stamp=day.replace("-","")
    url=f"{HOST}/{stamp[:4]}/{stamp}/gfs.0p25.{stamp}06.f{lead:03}.grib2"
    path=folder/"rain-fallback"/f"{day}-06-{lead:03}.nc"
    path.parent.mkdir(exist_ok=True)
    receipt=path.with_suffix(".json")
    if receipt.is_file():
        record=json.loads(receipt.read_text())
        return cached(folder,record,day,lead,lat,lon),record
    candidates=(f"{duration}_Hour_Accumulation","Mixed_intervals_Accumulation")
    with requests.Session() as session:
        for suffix in candidates:
            query=requests.Request("GET",url,params=dict(var="Total_precipitation_surface_"+suffix,
                     north=33,south=27,west=73,east=79,time="all",accept="netcdf3")).prepare().url
            try:
                download(session,query,path,limit=1_000_000)
            except RangeProtocolError as exc:
                if str(exc) not in ("unexpected HTTP 400","unexpected HTTP 404"):
                    raise
                continue
            result=decode(path,day,lead,lat,lon)
            record=dict(path=path.relative_to(folder).as_posix(),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                        url=query,day=day,initialization_hour_utc=6,lead=lead,accumulation_hours=duration)
            tmp=receipt.with_suffix(".writing")
            tmp.write_text(json.dumps(record,indent=2))
            tmp.replace(receipt)
            return result,record
    raise ValueError(f"{day} +{lead}h accumulation unavailable via the original-run subset")

def cached(folder,record,day,lead,lat,lon):
    if record["day"]!=day or record["lead"]!=lead:
        raise ValueError("Rain fallback receipt identifies a different forecast")
    path=folder/record["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest()!=record["sha256"]:
        raise ValueError("Rain fallback checksum drift")
    return decode(path,day,lead,lat,lon)
