"""Check forecast clocks, grids, units, coverage and hourly conservation on staged data."""
import argparse
import csv
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import tarfile

import numpy as np
from scipy.io import netcdf_file
from validate_narrow import GROUPS, layer
from window_math import POINTS, integrate, interp
from rain_fallback import KEY as RAIN, gdex_grid, recover
from lead_fallback import normalize, recover_fields, fetch, replacement_path, supplement_name
from concurrent.futures import ThreadPoolExecutor

def group_checkpoint(folder,group,allow_ncss):
    path=folder/(group+".json")
    if allow_ncss and not path.is_file():
        path=folder/(group+".ncss.json")
    return path

def prime_missing(folder,day):
    """When more than one group is missing a lead, share a single NCSS request."""
    cycle=day.replace("-","")+"06"
    need={lead:set() for lead in range(3,40,3)}
    for group in GROUPS:
        path=group_checkpoint(folder,group,True)
        data=json.loads(path.read_text()) if path.exists() else {}
        have=set()
        downloads={**data.get("downloads",{}),**data.get("lead_supplements",{})}
        for name in downloads:
            if cycle not in name:
                continue
            with tarfile.open(folder/name) as archive:
                have.update(int(m.name.split(".")[3][1:]) for m in archive)
        for lead in need:
            if lead not in have:
                need[lead].add(group)
    def prime(item):
        lead,groups=item
        path=folder/"lead-fallback"
        existing=path/f"{day}-06-{lead:03}"
        if existing.with_suffix(".json").is_file():
            return
        # If a resumed bundle is already present, normalize() can read it for its covered groups.
        if existing.with_name(existing.name+"-combined.json").is_file():
            return
        fetch(folder,day,lead,groups=groups)
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(prime,[(lead,groups) for lead,groups in need.items() if len(groups)>1]))

def verify(folder, day, *, offline=False, allow_ncss=False):
    cycle = day.replace("-","") + "06"
    issue = datetime.strptime(cycle,"%Y%m%d%H")
    with Path("reports/meteorology/CENSUS_DATES.csv").open() as f:
        evidence = next(r for r in csv.DictReader(f) if r["issue_date"] == day)
    assert evidence["full_pm_06"] in ("S","L","G","N")
    leads = list(range(3,40,3))
    series = {p:{} for p in POINTS}
    hashes = {}
    masks = {}
    fallback = {}
    lead_fallback = {}
    field_fallback = {}
    new_leads=0
    if allow_ncss and not offline:
        prime_missing(folder,day)
    for group, fields in GROUPS.items():
        checkpoint=group_checkpoint(folder,group,allow_ncss)
        manifest=json.loads(checkpoint.read_text()) if checkpoint.exists() else (
            {"downloads":{}} if allow_ncss else None)
        if manifest is None:
            raise FileNotFoundError(checkpoint)
        seen = set()
        downloads = manifest.get("downloads")
        if downloads is None and manifest.get("control",{}).get("date")==cycle+"00/to/"+cycle+"00":
            downloads = {group+".tar":manifest["sha256"]}
        downloads=dict(downloads or {})
        present=set()
        lat=lon=None
        for filename,digest in downloads.items():
            if cycle not in filename and filename!=group+".tar":
                continue
            base=folder/filename
            assert hashlib.sha256(base.read_bytes()).hexdigest()==digest
            with tarfile.open(base) as archive:
                members=archive.getmembers()
                present.update(int(m.name.split(".")[3][1:]) for m in members)
                if lat is None and members:
                    with netcdf_file(archive.extractfile(members[0]),mmap=False) as n:
                        lat=n.variables["lat"][:].copy()
                        lon=n.variables["lon"][:].copy()
        missing=set(leads)-present
        if missing:
            if lat is None:
                # The immutable spatial specification is also checked in the NCSS decoder.
                lat=np.arange(33,26.99,-.25)
                lon=np.arange(73,79.01,.25)
            for lead in sorted(missing):
                replacement=replacement_path(folder,day,lead).with_suffix(".json").is_file()
                name=supplement_name(group,day,lead,replacement)
                if replacement:
                    old=supplement_name(group,day,lead)
                    history=manifest.setdefault("superseded_lead_supplements",{})
                    active=manifest.get("lead_supplements",{})
                    if old in active:
                        history[old]=active.pop(old)
                previous=manifest.get("lead_supplements",{}).get(name)
                if previous:
                    path=folder/name
                    if (hashlib.sha256(path.read_bytes()).hexdigest()!=previous["tar_sha256"] or
                        hashlib.sha256((folder/previous["path"]).read_bytes()).hexdigest()!=previous["sha256"]):
                        raise ValueError(f"Supplemental checkpoint checksum changed for {day} +{lead}h")
                    record=previous
                else:
                    if offline and not any((folder/"lead-fallback"/f"{day}-06-{lead:03}{suffix}.json").is_file()
                                           for suffix in ("","-"+group,"-combined","-replacement")):
                        raise FileNotFoundError(f"{day} +{lead}h original NCSS lead not cached")
                    cached_source=any((folder/"lead-fallback"/f"{day}-06-{lead:03}{suffix}.json").is_file()
                                      for suffix in ("","-"+group,"-combined","-replacement"))
                    if not cached_source:
                        new_leads+=1
                        if new_leads>13:
                            raise ValueError(f"{day} exceeds the 13 missing group-lead recovery budget per pass")
                    path,record=normalize(folder,group,day,lead,lat,lon)
                group_receipt=manifest.setdefault("lead_supplements",{})
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                group_receipt[path.name]=dict(record,tar_sha256=digest)
                downloads[path.name]=digest
                lead_fallback[path.name]=group_receipt[path.name]
            tmp=checkpoint.with_suffix(".writing")
            tmp.write_text(json.dumps(manifest,indent=2))
            tmp.replace(checkpoint)
        for filename, sha in downloads.items():
            if cycle not in filename and filename != group+".tar":
                continue
            path = folder/filename
            assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
            hashes[filename] = sha
            with tarfile.open(path) as archive:
                for member in archive:
                    prefix = "gfs.0p25."+cycle+".f"
                    assert member.name.startswith(prefix) and member.name.endswith(".grib2.nc")
                    lead = int(member.name[len(prefix):][:3])
                    assert lead in leads and lead not in seen
                    seen.add(lead)
                    with netcdf_file(archive.extractfile(member),mmap=False) as nc:
                        v = nc.variables
                        lat,lon = v["lat"][:].astype(np.float64),v["lon"][:].astype(np.float64)
                        np.testing.assert_array_equal(np.sort(lat),np.arange(27,33.01,.25))
                        np.testing.assert_array_equal(np.sort(lon),np.arange(73,79.01,.25))
                        missing_fields=set(fields)-v.keys()-{RAIN,"DPT_L103","SPF_H_L103"}
                        supplied={}
                        if missing_fields:
                            supplied,record=recover_fields(folder,group,day,lead,missing_fields,lat,lon,offline)
                            field_fallback[f"{group}:{lead}"]=record
                        for key,(levels,unit) in fields.items():
                            if key in ("DPT_L103","SPF_H_L103") and key not in v:
                                continue
                            if key==RAIN:
                                native=gdex_grid(nc,day,lead)
                                if native is None:
                                    native,record=recover(folder,day,lead,lat,lon,offline=offline)
                                    fallback[str(lead)]=record
                                grid,mask=native
                                masks[key]=masks.get(key,0)+int(mask.sum())
                                grid=np.where(mask,np.nan,grid.astype(float))
                                for point,(y,x) in POINTS.items():
                                    series[point].setdefault(key,{})[lead]=interp(grid,lat,lon,y,x)
                                continue
                            if key in missing_fields:
                                for level in levels or [None]:
                                    grid,mask=supplied[key,level]
                                    ident=key+(str(level) if level is not None else "")
                                    masks[ident]=masks.get(ident,0)+int(mask.sum())
                                    grid=np.where(mask,np.nan,grid.astype(float))
                                    for point,(y,x) in POINTS.items():
                                        series[point].setdefault(ident,{})[lead]=interp(grid,lat,lon,y,x)
                                continue
                            a=v[key]
                            axis=a.dimensions[0]
                            suffix=axis[4:]
                            assert a.units==unit and v["ref_date_time"+suffix][:].tobytes().decode()==cycle
                            assert v[axis].units.decode()==f"hours since {issue:%Y-%m-%d} 00:00:00.0 +0:00"
                            assert float(v[axis][:].item())==lead+6
                            assert int(v["forecast_hour"+suffix][:].item())==lead
                            for level in levels or [None]:
                                grid=layer(nc,key,level).astype(float)
                                mask=(grid==a._FillValue)|~np.isfinite(grid)
                                ident = key + (str(level) if level else "")
                                masks[ident]=masks.get(ident,0)+int(mask.sum())
                                grid[mask]=np.nan
                                for point,(y,x) in POINTS.items():
                                    series[point].setdefault(ident,{})[lead]=interp(grid,lat,lon,y,x)
        assert seen==set(leads),(group,sorted(seen))
    output={}
    for point,data in series.items():
        rainfall=data["A_PCP_L1_Accum_1"]
        amounts=[rainfall[h] if h%6 else rainfall[h]-rainfall[h-3] for h in leads[1:]]
        if min(amounts)<-.001:
            raise ValueError(f"{day} {point} negative precipitation increment {min(amounts)}")
        amounts=np.maximum(amounts,0)
        values={}
        for name,start,count in [("bulletin_elapsed",4.5,6),("bulletin_future",10.5,18),("pm",12.5,24)]:
            rows=[]
            for h in range(count):
                s=start+h
                row={"start_utc":(issue+timedelta(hours=s)).isoformat()+"Z"}
                for var,pairs in data.items():
                    if var=="A_PCP_L1_Accum_1": continue
                    if set(pairs)!=set(leads):
                        continue
                    row[var],row["precip_mm"]=integrate(s,s+1,leads,[pairs[l] for l in leads],amounts)
                rows.append(row)
            direct=integrate(start,start+count,leads,np.zeros(len(leads)),amounts)[1]
            assert abs(sum(r["precip_mm"] for r in rows)-direct)<.001
            values[name]=rows
        output[point]=values
    result=dict(day=day,cycle_utc=6,archive=evidence["full_pm_06"],receipt=None,hashes=hashes,missing_cells=masks,points=output)
    if field_fallback:
        result["field_fallback"]=field_fallback
    if lead_fallback:
        result["lead_fallback"]=lead_fallback
    if fallback:
        result["rain_fallback"]=fallback
    path=folder/(day+"-windows.json")
    temp=path.with_suffix(".part");temp.write_text(json.dumps(result,sort_keys=True));temp.replace(path)
    print(day,"passed",len(hashes),"TARs,",len(POINTS),"locations, 6+18 bulletin hours and 24 PM hours",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("dates",nargs="+")
    parser.add_argument("--offline",action="store_true")
    args=parser.parse_args()
    from stage_weather import STAGING, produce
    from weather_checkpoints import staged_receipt, window_receipt
    for day in args.dates:
        if staged_receipt(STAGING,day):
            continue
        if window_receipt(args.folder,day) is None:
            verify(args.folder,day,offline=args.offline)
        produce(args.folder,day)
