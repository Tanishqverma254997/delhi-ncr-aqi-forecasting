"""Recover missing GDEX lead files from the same as-issued GFS run via NCSS."""
import hashlib
import json
import shutil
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

# Wide integrity bounds catch scrambled payloads without screening weather extremes.
INTEGRITY_BOUNDS={"PRES_L1":(25_000,115_000),"TMP_L103":(150,400),"TMP_L100":(150,400)}

def grid_for(n,name,day,lead,level,unit,lat,lon):
    v=n.variables
    field=v[name]
    clock=f"Hour since {day}T06:00:00Z".encode()
    if len(field.dimensions)!=(3 if level is None else 4) or field.dimensions[-2:]!=("latitude","longitude"):
        raise ValueError(f"{name} has unexpected dimensions: {field.dimensions}")
    time=v[field.dimensions[0]]
    if time.units!=clock or time.data.ndim!=1:
        raise ValueError("Supplement has unexpected clock or grid")
    actual=field.units.replace(b"/s",b" s-1").replace(b"kg/kg",b"kg kg-1").replace(b"kg.kg-1",b"kg kg-1")
    if actual!=unit:
        raise ValueError(f"Unexpected supplemental units for {name}: {actual!r}")
    matches=np.flatnonzero(time[:]==lead)
    if matches.size!=1:
        raise ValueError(f"{day} +{lead}h {name}: need one exact valid time; found {time[:].tolist()}")
    index=int(matches[0])
    if level is not None:
        axis=v[field.dimensions[1]]
        scale=100 if axis.units==b"Pa" else 1
        if axis.units not in (b"m",b"Pa",b"mbar"):
            raise ValueError(f"Unexpected supplemental level units for {name}")
        matches=np.flatnonzero(axis[:]==level*scale)
        if matches.size!=1:
            raise ValueError(f"{day} +{lead}h {name}: expected one level {level}; found {axis[:].tolist()}")
        value=field[index,int(matches[0])]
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

def validate_selection(path,day,lead,keys):
    """Check the response contains the requested cycle, times and requested field levels."""
    lat=np.arange(33,26.99,-.25)
    lon=np.arange(73,79.01,.25)
    try:
        with netcdf_file(path,mmap=False) as n:
            ref=n.variables["reftime"]
            if ref.units!=f"Hour since {day}T06:00:00Z".encode() or ref.data.size!=1 or ref.data.item()!=0:
                raise ValueError("Wrong initialization")
            for fields in GROUPS.values():
                for key,(levels,unit) in fields.items():
                    if key not in keys or key==KEY:
                        continue
                    name=FIELDS[key]
                    if key in {"DPT_L103","SPF_H_L103"} and name not in n.variables:
                        continue
                    for level in levels or [None]:
                        grid,mask=grid_for(n,name,day,lead,level,unit,lat,lon)
                        if key in INTEGRITY_BOUNDS:
                            low,high=INTEGRITY_BOUNDS[key]
                            if np.any(((grid<low)|(grid>high))&~mask):
                                raise ValueError(f"{name} outside payload integrity bounds [{low}, {high}]")
        if KEY in keys:
            decode(path,day,lead,lat,lon)
    except (AssertionError,KeyError,ValueError,TypeError,IndexError) as exc:
        raise ValueError(f"{day} +{lead}h invalid NCSS payload: {exc}") from exc

def replacement_path(folder,day,lead):
    return folder/"lead-fallback"/f"{day}-06-{lead:03}-replacement.nc"

def register_replacement(folder,day,lead,source,url,superseded,reason):
    """Register a complete same-run replacement while preserving the failed input."""
    validate_selection(source,day,lead,{key for fields in GROUPS.values() for key in fields})
    target=replacement_path(folder,day,lead)
    record=dict(path=target.relative_to(folder).as_posix(),url=url,
                sha256=hashlib.sha256(source.read_bytes()).hexdigest(),day=day,lead=lead,
                cycle_utc=6,groups=sorted(GROUPS),replacement=True,method="matching_operational_ncss_delivery",
                superseded=dict(path=superseded.relative_to(folder).as_posix(),
                                sha256=hashlib.sha256(superseded.read_bytes()).hexdigest(),reason=reason))
    receipt=target.with_suffix(".json")
    if receipt.exists():
        if json.loads(receipt.read_text())!=record or hashlib.sha256(target.read_bytes()).hexdigest()!=record["sha256"]:
            raise ValueError(f"{day} +{lead}h replacement already registered with different evidence")
        return record
    part=target.with_suffix(".part")
    shutil.copyfile(source,part)
    if hashlib.sha256(part.read_bytes()).hexdigest()!=record["sha256"]:
        raise ValueError("Replacement copy checksum differs")
    part.replace(target)
    part=receipt.with_suffix(".writing")
    part.write_text(json.dumps(record,indent=2),encoding="utf-8")
    part.replace(receipt)
    return record

def supplement_name(group,day,lead,replacement=False):
    label="-replacement" if replacement else ""
    return f"{group}-{day.replace('-','')}06-supplement{label}-f{lead:03}.tar"

def fetch(folder,day,lead,group=None,*,fields=None,groups=None,offline=False):
    stamp=day.replace("-","")
    member=f"gfs.0p25.{stamp}06.f{lead:03}.grib2.nc"
    directory=folder/"lead-fallback"
    directory.mkdir(exist_ok=True)
    native=directory/f"{day}-06-{lead:03}.nc"
    replacement=replacement_path(folder,day,lead)
    if replacement.with_suffix(".json").is_file():
        record=json.loads(replacement.with_suffix(".json").read_text())
        if (record["day"]!=day or record["lead"]!=lead or record["cycle_utc"]!=6 or
            set(record["groups"])!=set(GROUPS) or hashlib.sha256(replacement.read_bytes()).hexdigest()!=record["sha256"]):
            raise ValueError("Replacement source evidence differs")
        return replacement,member,record
    combined=directory/f"{day}-06-{lead:03}-combined.nc"
    if groups is not None:
        requested_groups=set(groups)
        native=combined
    elif group and combined.with_suffix(".json").is_file():
        prior=json.loads(combined.with_suffix(".json").read_text())
        requested_groups=set(prior["groups"])
        if group in requested_groups and fields is None:
            native=combined
    if fields is not None:
        native=directory/f"{day}-06-{lead:03}-{group}-{'-'.join(sorted(fields))}.nc"
    elif groups is None and not native.with_suffix(".json").exists() and group:
        native=directory/f"{day}-06-{lead:03}-{group}.nc"
    receipt=native.with_suffix(".json")
    if receipt.exists():
        record=json.loads(receipt.read_text())
        if groups is not None and not set(groups)<=set(record.get("groups",[])):
            raise ValueError("Cached NCSS bundle does not cover all requested groups")
        if hashlib.sha256(native.read_bytes()).hexdigest()!=record["sha256"]:
            raise ValueError("Supplemental raw checksum differs")
        return native,member,record
    if offline:
        raise FileNotFoundError(f"{day} +{lead}h NCSS source is absent from the local cache")
    duration=3 if lead%6 else 6
    keys=fields if fields is not None else GROUPS[group] if group else (*FIELDS,KEY)
    if groups is not None:
        keys=sorted({k for name in groups for k in GROUPS[name]})
    fields=[FIELDS[k] for k in keys if k!=KEY]
    products=(f"{duration}_Hour","Mixed_intervals") if KEY in keys else (None,)
    with requests.Session() as session:
        for kind in products:
            requested=fields+([f"Total_precipitation_surface_{kind}_Accumulation"] if kind else [])
            query=requests.Request("GET",f"{HOST}/{stamp[:4]}/{stamp}/{member.removesuffix('.nc')}",
                       params=dict(var=",".join(requested),north=33,south=27,west=73,east=79,
                                   time="all",accept="netcdf3")).prepare().url
            try:
                download(session,query,native,limit=1_500_000)
            except RangeProtocolError as exc:
                if str(exc) not in ("unexpected HTTP 400","unexpected HTTP 404"):
                    raise
                continue
            try:
                validate_selection(native,day,lead,keys)
            except ValueError:
                digest=hashlib.sha256(native.read_bytes()).hexdigest()
                rejected=native.with_name(f"{native.stem}-rejected-{digest[:16]}.nc")
                native.replace(rejected)
                continue
            break
        else:
            raise ValueError(f"Original NCSS forecast not available or failed validation for {day} +{lead} h")
    record=dict(path=native.relative_to(folder).as_posix(),url=query,
                sha256=hashlib.sha256(native.read_bytes()).hexdigest(),day=day,lead=lead,cycle_utc=6)
    if groups is not None:
        record["groups"]=sorted(groups)
    tmp=receipt.with_suffix(".writing")
    tmp.write_text(json.dumps(record,indent=2));tmp.replace(receipt)
    return native,member,record

def field_grids(folder,record,group,day,lead,lat,lon):
    if record["day"]!=day or record["lead"]!=lead or record["cycle_utc"]!=6:
        raise ValueError("Supplemental field receipt identifies a different forecast")
    native=(folder/record["path"]).resolve()
    if (not native.is_relative_to((folder/"lead-fallback").resolve()) or
        hashlib.sha256(native.read_bytes()).hexdigest()!=record["sha256"]):
        raise ValueError("Supplemental field source checksum differs")
    with netcdf_file(native,mmap=False) as source:
        ref=source.variables["reftime"]
        if ref.units!=f"Hour since {day}T06:00:00Z".encode() or ref.data.item()!=0:
            raise ValueError("Supplemental field has the wrong initialization")
        return {(key,level):grid_for(source,FIELDS[key],day,lead,level,unit,lat,lon)
                for key in record["fields"] for levels,unit in (GROUPS[group][key],) for level in levels or [None]}

def recover_fields(folder,group,day,lead,fields,lat,lon,offline=False):
    _,_,record=fetch(folder,day,lead,group,fields=fields,offline=offline)
    record=dict(record,fields=sorted(fields))
    return field_grids(folder,record,group,day,lead,lat,lon),record

def normalize(folder,group,day,lead,lat,lon):
    native,member,record=fetch(folder,day,lead,group)
    supplement=folder/supplement_name(group,day,lead,record.get("replacement",False))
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
