"""Bounded December pilot cross-check against the same operational run via NCSS."""
from datetime import date
from pathlib import Path
import hashlib
import json

import numpy as np
from scipy.io import netcdf_file
import pilot

CACHE=Path("data/experimental/weather_census_v1")
FOLDER=CACHE/"historical-2025-11-30-2025-12-06"
REFERENCES=FOLDER/"ncss-reference"
SAMPLES=(("2025-11-30",9),("2025-12-06",30))

def fetch():
    previous=pilot.D
    REFERENCES.mkdir(exist_ok=True)
    pilot.D=REFERENCES
    try:
        for issue,lead in SAMPLES:
            day=date.fromisoformat(issue)
            remote=f"gfs.{day:%Y%m%d}/06/atmos/gfs.t06z.pgrb2.0p25.f{lead:03}.idx"
            pilot.fetch(f"{issue}-06-{lead:03}.idx",pilot.AWS+remote)
            pilot.grid(day,6,lead)
    finally:
        pilot.D=previous

def verify():
    checks={}
    for issue,lead in SAMPLES:
        ref=REFERENCES/f"{issue}-06-{lead:03}.nc"
        assert hashlib.sha256(ref.read_bytes()).hexdigest()==json.loads(ref.with_suffix(".nc.json").read_text())["sha256"]
        grid=CACHE/"operational-staging"/issue/"native.npz"
        with netcdf_file(ref,mmap=False) as n, np.load(grid) as g:
            variables=n.variables
            yi=np.argsort(variables["latitude"][:]);xi=np.argsort(variables["longitude"][:])
            gy=np.argsort(g["lat"]);gx=np.argsort(g["lon"])
            np.testing.assert_array_equal(variables["latitude"][:][yi],g["lat"][gy])
            np.testing.assert_array_equal(variables["longitude"][:][xi],g["lon"][gx])
            specs=list(zip(pilot.fields[:6],["TMP_L103_2","R_H_L103_2","U_GRD_L103_10","V_GRD_L103_10","HPBL_L1","PRES_L1"],[2,2,10,10,None,None]))
            specs += [(key,name+str(level),level*100) for key,name in zip(pilot.fields[6:],["TMP_L100_","HGT_L100_"]) for level in (850,925)]
            rain=next(key for key in variables if key.startswith("Total_precipitation"))
            specs.append((rain,"A_PCP_L1_Accum_1",None))
            limits={"PRES_L1":.01,"HPBL_L1":.001,"HGT_L100_850":.001,"HGT_L100_925":.001,"A_PCP_L1_Accum_1":.001}
            maxima={}
            for field,key,level in specs:
                a=variables[field]
                t=variables[a.dimensions[0]]
                assert f"{issue}T06:00:00Z" in t.units.decode()
                if field==rain:
                    interval=[lead-(6 if lead%6==0 else 3),lead]
                    record=np.flatnonzero(np.all(variables[t.bounds.decode()][:]==interval,axis=1)).item()
                else:
                    record=np.flatnonzero(t[:]==lead).item()
                if level is None:
                    value=a[record]
                else:
                    layer=np.flatnonzero(variables[a.dimensions[1]][:]==level).item()
                    value=a[record,layer]
                value=value[np.ix_(yi,xi)].astype(float)
                mask=~np.isfinite(value)|(np.abs(value)>1e15)
                entry=np.flatnonzero(g["lead_hours"]==lead).item()
                target=g[key][entry][np.ix_(gy,gx)]
                np.testing.assert_array_equal(mask,g[key+"_mask"][entry][np.ix_(gy,gx)])
                diff=np.abs(value[~mask]-target[~mask]).max(initial=0)
                assert diff<=limits.get(key,.0002),(issue,lead,key,diff)
                maxima[key]=float(diff)
            checks[f"{issue}-f{lead:03}"]=maxima
    path=FOLDER/"ncss-comparison.json"
    tmp=path.with_suffix(".part")
    tmp.write_text(json.dumps(checks,indent=2))
    tmp.replace(path)
    print(json.dumps(checks))
    return checks

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("fetch","verify"))
    args=parser.parse_args()
    (fetch if args.action=="fetch" else verify)()
