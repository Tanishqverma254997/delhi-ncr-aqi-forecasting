"""Retrieve the same as-issued rain accumulation when a GDEX subset omitted it."""
import hashlib
import json
import re

import numpy as np
from scipy.io import netcdf_file
import requests

from network_recovery import download, RangeProtocolError

KEY = "A_PCP_L1_Accum_1"
HOST = "https://thredds.rda.ucar.edu/thredds/ncss/grid/files/g/d084001"

def gdex_grid(nc,day,lead):
    """Resolve GDEX's numbered APCP aliases by level, clock, units and bounds."""
    v=nc.variables
    candidates=[(name,a) for name,a in v.items() if re.fullmatch(r"A_PCP_L1_Accum(?:_\d+)?",name)]
    if not candidates:
        return None
    duration=3 if lead%6 else 6
    target=(lead+6-duration,lead+6)
    cycle=day.replace("-","")+"06"
    matches=[]
    for name,a in candidates:
        axis=a.dimensions[0]
        suffix=axis[4:]
        if (a.dimensions!=(axis,"lat","lon") or a.units!=b"kg m-2" or
            v[axis].units!=f"hours since {day} 00:00:00.0 +0:00".encode() or
            v["ref_date_time"+suffix][:].tobytes().decode()!=cycle):
            raise ValueError(f"{day} +{lead}h GDEX precipitation has invalid units, grid or initialization")
        times=v[axis][:]
        for i,bounds in enumerate(v["time_bnds"+suffix][:]):
            if times[i]==lead+6 and tuple(bounds)==target:
                result=a[i].copy()
                mask=(result==a._FillValue)|~np.isfinite(result)
                matches.append((result,mask))
    if len(matches)!=1:
        raise ValueError(f"{day} +{lead}h GDEX precipitation requires one exact accumulation interval")
    return matches[0]

def decode(path, day, lead, lat, lon):
    duration = 3 if lead % 6 else 6
    clock = f"Hour since {day}T06:00:00Z".encode()
    with netcdf_file(path,mmap=False) as nc:
        v=nc.variables
        if v["reftime"].units != clock or v["reftime"].data.size!=1 or v["reftime"].data.item() != 0:
            raise ValueError("Rain fallback has wrong initialization")
        found=[]
        for name,a in v.items():
            if not name.startswith("Total_precipitation_surface_"):
                continue
            if len(a.dimensions)!=3 or a.dimensions[-2:]!=("latitude","longitude"):
                raise ValueError(f"Unexpected rain dimensions for {name}: {a.dimensions}")
            t=v[a.dimensions[0]]
            if a.units!=b"kg.m-2" or t.units!=clock:
                raise ValueError("Rain fallback has unexpected units")
            for i,bounds in enumerate(v[t.bounds.decode()][:]):
                # NCSS labels accumulations by midpoint. The bounds identify the forecast lead.
                if tuple(bounds)==(lead-duration,lead) and t[i] in (lead-duration/2,lead):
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

def recover(folder,day,lead,lat,lon,*,offline=False):
    duration=3 if lead%6 else 6
    stamp=day.replace("-","")
    url=f"{HOST}/{stamp[:4]}/{stamp}/gfs.0p25.{stamp}06.f{lead:03}.grib2"
    path=folder/"rain-fallback"/f"{day}-06-{lead:03}.nc"
    receipt=path.with_suffix(".json")
    if receipt.is_file():
        record=json.loads(receipt.read_text())
        return cached(folder,record,day,lead,lat,lon),record
    if offline:
        raise FileNotFoundError(f"{day} +{lead}h verified NCSS precipitation is absent from the local cache")
    path.parent.mkdir(exist_ok=True)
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
    duration=3 if lead%6 else 6
    if (record["day"]!=day or record["lead"]!=lead or record["initialization_hour_utc"]!=6 or
        record["accumulation_hours"]!=duration):
        raise ValueError("Rain fallback receipt identifies a different forecast")
    path=(folder/record["path"]).resolve()
    if not path.is_relative_to((folder/"rain-fallback").resolve()):
        raise ValueError("Rain fallback source path is outside the expected cache")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=record["sha256"]:
        raise ValueError("Rain fallback checksum drift")
    return decode(path,day,lead,lat,lon)
