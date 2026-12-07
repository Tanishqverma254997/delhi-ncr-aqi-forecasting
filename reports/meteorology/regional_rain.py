"""Check interval rain mass at directory stations using only the cached surface TARs."""
import argparse
from pathlib import Path
import json
import tarfile

import numpy as np
from scipy.io import netcdf_file
from validate_weather import interp

def check(path,stations):
    rain={}
    with tarfile.open(path) as t:
        for member in t:
            lead=int(member.name.split(".")[3][1:])
            with netcdf_file(t.extractfile(member),mmap=False) as n:
                field=n.variables["A_PCP_L1_Accum_1"]
                a=field[0].astype(float)
                a[a==field._FillValue]=np.nan
                lat=n.variables["lat"][:].copy()
                lon=n.variables["lon"][:].copy()
                rain[lead]=a
    assert sorted(rain)==list(range(3,40,3))
    issue=member.name.split(".")[2]
    results=[]
    for lead in range(6,40,3):
        amount=rain[lead] if lead%6 else rain[lead]-rain[lead-3]
        count=int(np.count_nonzero(amount<-.001))
        if count:
            affected=[]
            for s in stations:
                value=interp(amount,lat,lon,s["latitude"],s["longitude"])
                if value<-.001:affected.append([s["id"],value])
            results.append(dict(issue=issue,lead=lead,failed_cells=count,minimum_mm=float(np.nanmin(amount)),affected_points=affected))
    return results

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    stations=json.loads(Path("reports/meteorology/STATION_GRID_POINTS.json").read_text())["stations"]
    files=sorted(args.folder.glob("surface-*.tar"))
    rows=[r for p in files for r in check(p,stations)]
    print(json.dumps(dict(files=len(files),violations=rows)))
