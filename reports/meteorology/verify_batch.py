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
from validate_weather import interp, POINTS
from bulletin_check import integrate
from rain_fallback import KEY as RAIN, recover
from lead_fallback import normalize

def verify(folder, day):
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
    for group, fields in GROUPS.items():
        manifest = json.loads((folder/(group+".json")).read_text())
        seen = set()
        downloads = manifest.get("downloads")
        if downloads is None and manifest.get("control",{}).get("date")==cycle+"00/to/"+cycle+"00":
            downloads = {group+".tar":manifest["sha256"]}
        downloads=dict(downloads)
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
                raise ValueError(f"{day} {group} has no original grid to anchor supplemental retrieval")
            for lead in sorted(missing):
                path,record=normalize(folder,group,day,lead,lat,lon)
                group_receipt=manifest.setdefault("lead_supplements",{})
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                group_receipt[path.name]=dict(record,tar_sha256=digest)
                downloads[path.name]=digest
                lead_fallback[path.name]=group_receipt[path.name]
            checkpoint=folder/(group+".json")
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
                        for key,(levels,unit) in fields.items():
                            if key in ("DPT_L103","SPF_H_L103") and key not in v:
                                continue
                            if key==RAIN and key not in v:
                                (grid,mask),record=recover(folder,day,lead,lat,lon)
                                fallback[str(lead)]=record
                                masks[key]=masks.get(key,0)+int(mask.sum())
                                grid=np.where(mask,np.nan,grid)
                                for point,(y,x) in POINTS.items():
                                    series[point].setdefault(key,{})[lead]=interp(grid,lat,lon,y,x)
                                continue
                            a=v[key]
                            axis=a.dimensions[0]
                            suffix=axis[4:]
                            assert a.units==unit and v["ref_date_time"+suffix][:].tobytes().decode()==cycle
                            assert v[axis].units.decode()==f"hours since {issue:%Y-%m-%d} 00:00:00.0 +0:00"
                            assert float(v[axis][:].item())==lead+6
                            if key.startswith("A_PCP"):
                                np.testing.assert_array_equal(v["time_bnds"+suffix][:].ravel(),[lead+6-(3 if lead%6 else 6),lead+6])
                            else:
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
    args=parser.parse_args()
    from stage_weather import produce
    for day in args.dates:
        verify(args.folder,day)
        produce(args.folder,day)
