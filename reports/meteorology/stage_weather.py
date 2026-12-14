"""Stage lossless native grids and hourly station/city weather from verified local subsets."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tarfile

import numpy as np
import pandas as pd
from scipy.io import netcdf_file
from acquisition_progress import update
from weather_checkpoints import staged_receipt, window_receipt
from validate_narrow import GROUPS,layer
from rain_fallback import KEY as RAIN, cached, gdex_grid
from lead_fallback import field_grids

ROOT = Path("data/experimental/weather_census_v1")
STAGING = ROOT / "operational-staging"
DIRECTORY = Path("reports/meteorology/STATION_GRID_POINTS.json")
LEADS = np.arange(3,40,3)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def produce(folder,day):
    cycle=day.replace("-","")+"06"
    date_out=STAGING/day
    date_out.mkdir(parents=True,exist_ok=True)
    receipt=date_out/"receipt.json"
    if staged_receipt(STAGING,day):
        return
    state=window_receipt(folder,day)
    if state is None:
        raise ValueError(f"No verified window checkpoint for {day}")
    stations=json.loads(DIRECTORY.read_text())["stations"]
    points=[("Delhi_reference",28.65,77.30)]+[(r["id"],r["latitude"],r["longitude"]) for r in stations]
    arrays,units,provenance={},{},{}
    lat=lon=None
    for group,fields in GROUPS.items():
        path=folder/(group+".json")
        provenance[group]=json.loads(path.read_text())["id"] if path.is_file() else None
        for name,digest in state["hashes"].items():
            if not (name.startswith(group+"-") or name==group+".tar"):continue
            src=folder/name
            assert sha(src)==digest
            with tarfile.open(src) as tar:
                for member in tar:
                    lead=int(member.name.split(".")[3][1:])
                    with netcdf_file(tar.extractfile(member),mmap=False) as n:
                        v=n.variables
                        if lat is None:lat,lon=v["lat"][:].copy(),v["lon"][:].copy()
                        np.testing.assert_array_equal(v["lat"][:],lat)
                        np.testing.assert_array_equal(v["lon"][:],lon)
                        record=state.get("field_fallback",{}).get(f"{group}:{lead}")
                        supplied=field_grids(folder,record,group,day,lead,lat,lon) if record else {}
                        for key,(levels,unit) in fields.items():
                            if key==RAIN:
                                source=gdex_grid(n,day,lead)
                                if source is None:
                                    record=state.get("rain_fallback",{}).get(str(lead))
                                    if record is None:
                                        raise ValueError(f"{day} +{lead}h missing verified NCSS precipitation receipt")
                                    source=cached(folder,record,day,lead,lat,lon)
                                rain,mask=source
                                if key not in arrays:
                                    arrays[key]=np.zeros((13,25,25),dtype=rain.dtype)
                                    arrays[key+"_mask"]=np.ones((13,25,25),dtype=bool)
                                    units[key]=unit.decode()
                                arrays[key][lead//3-1]=rain
                                arrays[key+"_mask"][lead//3-1]=mask
                                continue
                            if key not in v and key in ("DPT_L103","SPF_H_L103"):
                                continue
                            for level in levels or [None]:
                                var=key if level is None else key+"_"+str(level)
                                if key in v:
                                    a=layer(n,key,level)
                                    mask=(a==v[key]._FillValue)|~np.isfinite(a)
                                else:
                                    a,mask=supplied[key,level]
                                if var not in arrays:
                                    arrays[var]=np.zeros((13,25,25),dtype=a.dtype)
                                    arrays[var+"_mask"]=np.ones((13,25,25),dtype=bool)
                                    units[var]=unit.decode()
                                arrays[var][lead//3-1]=a
                                arrays[var+"_mask"][lead//3-1]=mask
    native_rain=np.where(arrays["A_PCP_L1_Accum_1_mask"],np.nan,arrays["A_PCP_L1_Accum_1"]).astype(float)
    for i,lead in enumerate(LEADS):
        increments=native_rain[i] if lead%6 else native_rain[i]-native_rain[i-1]
        bad=np.isfinite(increments)&(increments<-.001)
        if bad.any():
            raise ValueError(f"{day} lead {lead} has {bad.sum()} regional cells below rain threshold; minimum {np.nanmin(increments)} mm")
    grid=date_out/"native.npz"
    part=grid.with_suffix(".part")
    with part.open("wb") as f:np.savez_compressed(f,lat=lat,lon=lon,lead_hours=LEADS,**arrays)
    with np.load(part) as z:
        for k,v in arrays.items():np.testing.assert_array_equal(v,z[k])
    part.replace(grid)
    # Construct bilinear weights once per location. Reverse coordinate order if needed.
    ys,xs=np.argsort(lat),np.argsort(lon)
    y,x=np.array([(p[1],p[2]) for p in points]).T
    j=np.searchsorted(lat[ys],y)-1;i=np.searchsorted(lon[xs],x)-1
    assert np.all((j>=0)&(j<24)&(i>=0)&(i<24))
    fy=(y-lat[ys[j]])/(lat[ys[j+1]]-lat[ys[j]])
    fx=(x-lon[xs[i]])/(lon[xs[i+1]]-lon[xs[i]])
    weights=np.stack([(1-fy)*(1-fx),(1-fy)*fx,fy*(1-fx),fy*fx])
    np.testing.assert_allclose(weights.sum(axis=0),1,rtol=0,atol=1e-9)
    samples={}
    for var in units:
        a=np.where(arrays[var+"_mask"],np.nan,arrays[var]).astype(float)
        corners=np.stack([a[:,ys[j+dj],xs[i+di]] for dj,di in ((0,0),(0,1),(1,0),(1,1))])
        samples[var]=(corners*weights[:,None,:]).sum(axis=0)
    rain=samples.pop("A_PCP_L1_Accum_1")
    amount=np.stack([rain[k] if LEADS[k]%6 else rain[k]-rain[k-1] for k in range(1,len(LEADS))])
    if np.nanmin(amount)<-.001:
        idx=np.unravel_index(np.nanargmin(amount),amount.shape)
        raise ValueError(f"{day} {points[idx[1]][0]} lead {LEADS[idx[0]+1]} rain {amount[idx]} mm")
    amount=np.maximum(amount,0)
    starts=np.r_[np.arange(4.5,28.5),np.arange(12.5,36.5)]
    integration=[]
    for start in starts:
        edges=np.unique([start,*LEADS[(LEADS>start)&(LEADS<start+1)],start+1])
        integration.append([np.trapezoid(np.interp(edges,LEADS,row),edges) for row in np.eye(13)])
    mat=np.asarray(integration)
    def aligned(weights,values):
        out=weights@np.nan_to_num(values)
        return np.where((weights>0).astype(int)@(~np.isfinite(values)).astype(int)>0,np.nan,out)
    vals={k:aligned(mat,a) for k,a in samples.items()}
    rain_weights=np.maximum(0,np.minimum(starts[:,None]+1,LEADS[1:])-np.maximum(starts[:,None],LEADS[1:]-3))/3
    vals["precip_mm"]=aligned(rain_weights,amount)
    for a,b in ((0,24),(24,48)):
        expected=aligned((np.maximum(0,np.minimum(starts[b-1]+1,LEADS[1:])-np.maximum(starts[a],LEADS[1:]-3))/3)[None,:],amount)
        np.testing.assert_allclose(vals["precip_mm"][a:b].sum(axis=0),expected[0],atol=.001,rtol=0)
    init=datetime.strptime(cycle,"%Y%m%d%H").replace(tzinfo=timezone.utc)
    frame=pd.DataFrame({k:v.ravel() for k,v in vals.items()})
    frame["point"]=np.tile([p[0] for p in points],len(starts))
    frame["start_utc"]=np.repeat([init+timedelta(hours=float(s)) for s in starts],len(points))
    frame["window"]=np.repeat(["bulletin_elapsed"]*6+["bulletin_future"]*18+["pm"]*24,len(points))
    frame["below_ground_925"]=frame.PRES_L1<92500
    frame["below_ground_850"]=frame.PRES_L1<85000
    aligned_path=date_out/"hourly.parquet"
    part=aligned_path.with_suffix(".part")
    frame.to_parquet(part,index=False,compression="zstd");part.replace(aligned_path)
    record=dict(issue_date=day,init_utc=init.isoformat(),archive=state["archive"],actual_receipt=None,
                original_publication=None,source_sha256=state["hashes"],requests=provenance,units=units,
                directory_sha256=sha(DIRECTORY),coordinate_effective_dates=None,missing_cells=state["missing_cells"],
                sites=len(points)-1,reference_points=1,rows=len(frame),files={p.name:sha(p) for p in (grid,aligned_path)})
    if state.get("field_fallback"):
        record["field_fallback"]=state["field_fallback"]
    if state.get("lead_fallback"):
        record["lead_fallback"]=state["lead_fallback"]
    if state.get("rain_fallback"):
        record["rain_fallback"]=state["rain_fallback"]
    part=receipt.with_suffix(".part");part.write_text(json.dumps(record,sort_keys=True,indent=2));part.replace(receipt)
    update()
    print(day,len(frame),"station and reference-point intervals",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("dates",nargs="+")
    args=parser.parse_args()
    for d in args.dates:produce(args.folder,d)
