"""Recover missing GDEX lead files from the same as-issued GFS run via NCSS."""
import hashlib
import json
import tarfile

import numpy as np
import requests
from scipy.io import netcdf_file

from network_recovery import download,RangeProtocolError
from rain_fallback import HOST, KEY, decode
from validate_narrow import GROUPS

FIELDS={
    "PRES_L1":"Pressure_surface","HPBL_L1":"Planetary_Boundary_Layer_Height_surface",
    "TMP_L103":"Temperature_height_above_ground","DPT_L103":"Dewpoint_temperature_height_above_ground",
    "R_H_L103":"Relative_humidity_height_above_ground","SPF_H_L103":"Specific_humidity_height_above_ground",
    "U_GRD_L103":"u-component_of_wind_height_above_ground","V_GRD_L103":"v-component_of_wind_height_above_ground",
    "TMP_L100":"Temperature_isobaric","HGT_L100":"Geopotential_height_isobaric",
}

def grid_for(n,name,day,lead,level,unit,lat,lon):
    v=n.variables
    field=v[name]
    clock=f"Hour since {day}T06:00:00Z".encode()
    time=v[field.dimensions[0]]
    if time.units!=clock or field.dimensions[-2:]!=("latitude","longitude"):
        raise ValueError("Supplement has unexpected clock or grid")
    actual=field.units.replace(b"/s",b" s-1").replace(b"kg/kg",b"kg kg-1").replace(b"kg.kg-1",b"kg kg-1")
    if actual!=unit:
        raise ValueError(f"Unexpected supplemental units for {name}: {actual!r}")
    index=np.flatnonzero(time[:]==lead).item()
    if level is not None:
        axis=v[field.dimensions[1]]
        scale=100 if axis.units==b"Pa" else 1
        if axis.units not in (b"m",b"Pa",b"mbar"):
            raise ValueError(f"Unexpected supplemental level units for {name}")
        value=field[index,np.flatnonzero(axis[:]==level*scale).item()]
    else:
        value=field[index]
    y=v["latitude"][:]; x=v["longitude"][:]
    np.testing.assert_array_equal(np.sort(y),np.sort(lat))
    np.testing.assert_array_equal(np.sort(x),np.sort(lon))
    yi=np.argsort(y)[np.argsort(np.argsort(lat))];xi=np.argsort(x)[np.argsort(np.argsort(lon))]
    grid=value[np.ix_(yi,xi)].astype(np.float32)
    mask=~np.isfinite(grid)|(np.abs(grid)>1e15)
    for flag in (getattr(field,"_FillValue",None),getattr(field,"missing_value",None)):
        if flag is not None:
            mask|=grid==flag
    return grid,mask

def fetch(folder,day,lead):
    stamp=day.replace("-","")
    member=f"gfs.0p25.{stamp}06.f{lead:03}.grib2.nc"
    directory=folder/"lead-fallback"
    directory.mkdir(exist_ok=True)
    native=directory/f"{day}-06-{lead:03}.nc"
    receipt=native.with_suffix(".json")
    if receipt.exists():
        record=json.loads(receipt.read_text())
        if hashlib.sha256(native.read_bytes()).hexdigest()!=record["sha256"]:
            raise ValueError("Supplemental raw checksum differs")
        return native,member,record
    duration=3 if lead%6 else 6
    with requests.Session() as session:
        for kind in (f"{duration}_Hour","Mixed_intervals"):
            rain=f"Total_precipitation_surface_{kind}_Accumulation"
            query=requests.Request("GET",f"{HOST}/{stamp[:4]}/{stamp}/{member.removesuffix('.nc')}",
                       params=dict(var=",".join([*FIELDS.values(),rain]),north=33,south=27,west=73,east=79,
                                   time="all",accept="netcdf3")).prepare().url
            try:
                download(session,query,native,limit=1_500_000)
            except RangeProtocolError as exc:
                if str(exc) not in ("unexpected HTTP 400","unexpected HTTP 404"):
                    raise
                continue
            break
        else:
            raise ValueError(f"Original NCSS forecast not available for {day} +{lead} h")
    record=dict(path=native.relative_to(folder).as_posix(),url=query,
                sha256=hashlib.sha256(native.read_bytes()).hexdigest(),day=day,lead=lead,cycle_utc=6)
    tmp=receipt.with_suffix(".writing")
    tmp.write_text(json.dumps(record,indent=2));tmp.replace(receipt)
    return native,member,record

def normalize(folder,group,day,lead,lat,lon):
    native,member,record=fetch(folder,day,lead)
    supplement=folder/f"{group}-{day.replace('-','')}06-supplement-f{lead:03}.tar"
    stamp=day.replace("-","")+"06"
    fill=np.float32(3.4e38)
    tmp_nc=supplement.with_suffix(".ncpart")
    with netcdf_file(native,mmap=False) as src,netcdf_file(tmp_nc,"w") as out:
        ref=src.variables["reftime"]
        if ref.units!=f"Hour since {day}T06:00:00Z".encode() or ref.data.item()!=0:
            raise ValueError("Supplement has the wrong initialization")
        for axis,values in (("lat",lat),("lon",lon)):
            out.createDimension(axis,len(values))
            out.createVariable(axis,"f",(axis,))[:]=values
        out.createDimension("stamp",10)
        out.createDimension("bounds",2)
        for suffix in ("0","1"):
            out.createDimension("time"+suffix,1)
            t=out.createVariable("time"+suffix,"d",("time"+suffix,))
            t.units=f"hours since {day} 00:00:00.0 +0:00"
            t[:]=[lead+6]
            out.createVariable("ref_date_time"+suffix,"c",("stamp",))[:]=list(stamp)
            out.createVariable("forecast_hour"+suffix,"i",("time"+suffix,))[:]=[lead]
        bounds=out.createVariable("time_bnds0","d",("time0","bounds"))
        bounds[:]=[[lead+6-(3 if lead%6 else 6),lead+6]]
        for key,(levels,unit) in GROUPS[group].items():
            if key in ("DPT_L103","SPF_H_L103") and FIELDS[key] not in src.variables:
                continue
            grids=[]
            for level in levels or [None]:
                result=(decode(native,day,lead,lat,lon) if key==KEY
                        else grid_for(src,FIELDS[key],day,lead,level,unit,lat,lon))
                values,mask=result
                grids.append(np.where(mask,fill,values))
            dims=("time0" if key==KEY else "time1",)
            if levels:
                axis_name="level_"+key
                out.createDimension(axis_name,len(levels))
                level_axis=out.createVariable(axis_name,"i",(axis_name,))
                level_axis.units="mbar" if key.endswith("L100") else "m"
                level_axis[:]=levels
                dims+=(axis_name,)
            target=out.createVariable(key,"f",dims+("lat","lon"))
            target.units=unit
            target._FillValue=fill
            target[0]=np.stack(grids) if levels else grids[0]
    part=supplement.with_suffix(".part")
    with tarfile.open(part,"w") as tar:
        tar.add(tmp_nc,arcname=member)
    part.replace(supplement)
    tmp_nc.unlink()
    return supplement,dict(record,member=member,group=group)
