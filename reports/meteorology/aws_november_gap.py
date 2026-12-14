"""Bounded repair of four missing NCSS leads from the original NOAA GRIB messages."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
import hashlib
import json
import struct

import numpy as np
import requests
from scipy.io import netcdf_file
from rasterio import Env
from rasterio.io import MemoryFile
from rasterio.windows import Window

from lead_fallback import FIELDS
from network_recovery import download
from narrow_bulk import CACHE
from weather_period import cohort

DAY="2024-11-06"
LEADS=(30,33,36,39)
AWS="https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20241106/06/atmos/gfs.t06z.pgrb2.0p25"
FOLDER=CACHE/"historical-2024-11-01-2024-11-30"/"lead-fallback"
INIT=datetime(2024,11,6,6,tzinfo=timezone.utc)
SPECS=(
 ("TMP_L103","TMP","2 m above ground",2,"HTGL",b"K",0,0,103),
 ("DPT_L103","DPT","2 m above ground",2,"HTGL",b"K",0,6,103),
 ("R_H_L103","RH","2 m above ground",2,"HTGL",b"%",1,1,103),
 ("SPF_H_L103","SPFH","2 m above ground",2,"HTGL",b"kg/kg",1,0,103),
 ("U_GRD_L103","UGRD","10 m above ground",10,"HTGL",b"m/s",2,2,103),
 ("V_GRD_L103","VGRD","10 m above ground",10,"HTGL",b"m/s",2,3,103),
 ("PRES_L1","PRES","surface",0,"SFC",b"Pa",3,0,1),
 ("HPBL_L1","HPBL","surface",0,"SFC",b"m",3,196,1),
 ("TMP_L100","TMP","925 mb",925,"ISBL",b"K",0,0,100),
 ("TMP_L100","TMP","850 mb",850,"ISBL",b"K",0,0,100),
 ("HGT_L100","HGT","925 mb",925,"ISBL",b"gpm",3,5,100),
 ("HGT_L100","HGT","850 mb",850,"ISBL",b"gpm",3,5,100),
 ("rain","APCP","surface",0,"SFC",b"kg.m-2",1,8,1),
)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def grib_sections(raw):
    if raw[:4]!=b"GRIB" or raw[6:8]!=b"\0\2" or int.from_bytes(raw[8:16])!=len(raw) or raw[-4:]!=b"7777":
        raise ValueError("Invalid GRIB2 record")
    result={}
    offset=16
    while offset<len(raw)-4:
        size,section=struct.unpack_from(">IB",raw,offset)
        if size<5 or offset+size>len(raw)-4:
            raise ValueError("Invalid GRIB2 section length")
        result[section]=raw[offset:offset+size]
        offset+=size
    return result

def decode(raw,spec,lead):
    key,element,_,level,kind,unit,category,parameter,surface=spec
    sections=grib_sections(raw)
    product=sections[4]
    date=sections[1]
    init=datetime(int.from_bytes(date[12:14]),*date[14:19],tzinfo=timezone.utc)
    rain=key=="rain"
    duration=3 if lead%6 else 6
    if init!=INIT or tuple(product[9:11])!=(category,parameter) or product[22]!=surface:
        raise ValueError(f"Wrong GRIB parameter, surface or initialization for {spec}")
    if (product[17]!=1 or int.from_bytes(product[18:22])!=(lead-duration if rain else lead) or
        int.from_bytes(product[7:9])!=(8 if rain else 0)):
        raise ValueError("Wrong forecast period or product template")
    if rain:
        end=datetime(int.from_bytes(product[34:36]),*product[36:41],tzinfo=timezone.utc)
        if (end!=INIT+timedelta(hours=lead) or product[41]!=1 or product[46]!=1 or
            product[48]!=1 or int.from_bytes(product[49:53])!=duration):
            raise ValueError("Wrong GRIB precipitation accumulation bounds")
    with Env(GRIB_NORMALIZE_UNITS="NO",GRIB_ADJUST_LONGITUDE_RANGE="NO"), MemoryFile(raw) as original,original.open() as src:
        tags=src.tags(1)
        expected_unit="kg/(m^2)" if rain else unit.decode()
        if tags["GRIB_UNIT"]!=f"[{expected_unit}]":
            raise ValueError(f"Unexpected decoded unit for {element}")
        if (int(tags["GRIB_REF_TIME"])!=int(INIT.timestamp()) or
            int(tags["GRIB_VALID_TIME"])!=int((INIT+timedelta(hours=lead)).timestamp()) or
            not tags["GRIB_ELEMENT"].startswith(element) or
            tags["GRIB_SHORT_NAME"]!=f"{level*100 if kind=='ISBL' else level}-{kind}"):
            raise ValueError(f"Wrong decoded identity for {element}: {tags.get('GRIB_SHORT_NAME')}")
        row,col=src.index(73,33)
        x,y=src.xy(row,col)
        np.testing.assert_allclose([x,y,src.transform.a,src.transform.e],[73,33,.25,-.25],atol=1e-8,rtol=0)
        values=src.read(1,window=Window(col,row,25,25),masked=True)
        if values.shape!=(25,25) or np.ma.getmaskarray(values).any() or not np.isfinite(values).all():
            raise ValueError("Missing required cells in bounded raw GRIB")
        return np.asarray(values,dtype=np.float32)

def recover(lead):
    issue=INIT.date()
    assert issue in cohort(issue+timedelta(days=1),issue+timedelta(days=1))
    path=FOLDER/f"{DAY}-06-{lead:03}-combined.nc"
    receipt=path.with_suffix(".json")
    if receipt.exists():
        state=json.loads(receipt.read_text())
        assert sha(path)==state["sha256"]
        for spec,source in zip(SPECS,state["messages"],strict=True):
            raw=FOLDER.parent/source["path"]
            assert sha(raw)==source["sha256"]
            decode(raw.read_bytes(),spec,lead)
        return
    path.parent.mkdir(exist_ok=True,parents=True)
    native=path.parent/"aws-gap"
    native.mkdir(exist_ok=True)
    url=f"{AWS}.f{lead:03}"
    index=native/f"f{lead:03}.idx"
    with requests.Session() as session:
        if not index.exists():
            download(session,url+".idx",index,limit=100_000)
        rows=[r.split(":") for r in index.read_text().splitlines()]
        record=[]
        arrays={}
        duration=3 if lead%6 else 6
        for spec in SPECS:
            key,element,level=spec[:3]
            forecast=f"{lead-duration}-{lead} hour acc fcst" if key=="rain" else f"{lead} hour fcst"
            matches=[(int(row[1]),int(nxt[1])) for row,nxt in zip(rows,rows[1:])
                     if row[2:6]==["d=2024110606",element,level,forecast]]
            if len(matches)!=1:
                raise ValueError(f"Expected one original message for {element} {level}: {matches}")
            first,last=matches[0]
            grib=native/f"f{lead:03}-{element}-{spec[3]}.grb"
            if not grib.exists():
                download(session,url,grib,start=first,stop=last,limit=2_500_000)
            if grib.stat().st_size!=last-first:
                raise ValueError("GRIB byte length mismatch")
            values=decode(grib.read_bytes(),spec,lead)
            arrays[key,spec[3]]=values
            record.append(dict(element=element,level=level,offset=first,bytes=last-first,
                               sha256=sha(grib),path=grib.relative_to(FOLDER.parent).as_posix()))
    tmp=path.with_suffix(".part")
    clock=f"Hour since {DAY}T06:00:00Z"
    with netcdf_file(tmp,"w") as data:
        for axis,values in (("latitude",np.arange(33,26.99,-.25)),("longitude",np.arange(73,79.01,.25))):
            data.createDimension(axis,len(values))
            data.createVariable(axis,"f",(axis,))[:]=values
        ref=data.createVariable("reftime","i",())
        ref.units=clock
        ref.data[...]=0
        for axis,values,unit in (("time",[lead],clock),("rain_time",[lead],clock),
                                 ("height2",[2],"m"),("height10",[10],"m"),("pressure",[92500,85000],"Pa")):
            data.createDimension(axis,len(values))
            value=data.createVariable(axis,"i",(axis,))
            value.units=unit
            value[:]=values
        data.createDimension("bounds",2)
        data.variables["rain_time"].bounds="rain_bounds"
        bounds=data.createVariable("rain_bounds","i",("rain_time","bounds"))
        bounds[:]=[[lead-duration,lead]]
        for key in dict.fromkeys(s[0] for s in SPECS):
            subset=[spec for spec in SPECS if spec[0]==key]
            spec=subset[0]
            vertical={"SFC":None,"HTGL":"height"+str(spec[3]),"ISBL":"pressure"}[spec[4]]
            dims=(("rain_time" if key=="rain" else "time"),)+((vertical,) if vertical else ())+("latitude","longitude")
            variable=data.createVariable(FIELDS.get(key,"Total_precipitation_surface_AWS_Accumulation"),"f",dims)
            variable.units=spec[5]
            values=[arrays[key,s[3]] for s in subset]
            variable[0]=np.stack(values) if vertical else values[0]
    tmp.replace(path)
    info=dict(path=path.relative_to(FOLDER.parent).as_posix(),url=url,sha256=sha(path),
              day=DAY,lead=lead,cycle_utc=6,groups=["surface","screen","wind","pressure"],
              method="original_noaa_grib2_ranges",inventory_sha256=sha(index),messages=record)
    tmp=receipt.with_suffix(".writing")
    tmp.write_text(json.dumps(info,indent=2))
    tmp.replace(receipt)
    print(f"+{lead}h: {len(record)} original GRIB messages, {sum(r['bytes'] for r in record):,} bytes",flush=True)

if __name__=="__main__":
    with ThreadPoolExecutor(max_workers=3) as slots:
        list(slots.map(recover,LEADS))
