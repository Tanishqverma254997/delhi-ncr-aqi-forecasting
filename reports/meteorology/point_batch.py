"""Measure a small multi-point/multi-lead operational forecast request."""
from census import C, dt, session, time, hashlib, commit_json, json
from validate_weather import D, fields, netcdf_file
import numpy as np

def main():
    path=C/"point-batch-response.json"
    coords=[(28.5,77.25),(28.5,77.5),(28.75,77.25),(28.75,77.5)]
    queries=[dict(dataProductId="noaa-gfs-forecast",queryId=str(i),initTime="2025-07-15T12:00:00Z",
                  location=dict(latitude=y,longitude=x),variables=["temperature_2m","relative_humidity_2m"],
                  maxLeadTimeHours=33) for i,(y,x) in enumerate(coords)]
    if not path.exists():
        url="https://api.dynamical.org/v1/forecasts"
        started=time.monotonic()
        response=session().post(url,json={"queries":queries},timeout=90)
        response.raise_for_status()
        commit_json(path,dict(url=url,queries=queries,seconds=time.monotonic()-started,bytes=len(response.content),
                    sha256=hashlib.sha256(response.content).hexdigest(),data=response.json()))
    saved=json.loads(path.read_text())
    errors={"T":[],"RH":[]}
    for result in saved["data"]["results"]:
        y,x=coords[int(result["queryId"])]
        f=result["forecasts"][0]
        for lead in range(6,34,3):
            valid=dt.datetime(2025,7,15,12,tzinfo=dt.timezone.utc)+dt.timedelta(hours=lead)
            index=next(i for i,v in enumerate(f["validTimes"]) if dt.datetime.fromisoformat(v)==valid)
            with netcdf_file(str(D/f"2025-07-15-12-{lead:03}.nc"),mmap=False) as nc:
                v=nc.variables
                iy=int(np.flatnonzero(v["latitude"][:]==y).item())
                ix=int(np.flatnonzero(v["longitude"][:]==x).item())
                for k,key,src,offset in zip(("T","RH"),fields,("temperature_2m","relative_humidity_2m"),(273.15,0)):
                    a=v[key]
                    level=int(np.flatnonzero(v[a.dimensions[1]][:]==2).item())
                    errors[k].append(float(f["data"][src][index])-(float(a[0,level,iy,ix])-offset))
    commit_json(C/"point-batch.json",dict(comparisons={k:len(v) for k,v in errors.items()},
                max_abs={k:max(map(abs,v)) for k,v in errors.items()},bytes=saved["bytes"],seconds=saved["seconds"]))

if __name__=="__main__":
    main()
