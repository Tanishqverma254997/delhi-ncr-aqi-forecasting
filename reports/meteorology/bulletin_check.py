"""One bounded replay of both weather windows on the pilot's 06 UTC fallback."""
import re
from contextlib import contextmanager
import pilot
import validate_weather as weather
from census import C, D, dt, json, commit_json, hashlib
import numpy as np

DAY = dt.date(2024, 10, 15)
CYCLE = 6

@contextmanager
def cache(module, folder):
    previous = module.D
    try:
        module.D = folder
        yield
    finally:
        module.D = previous

def load_lead(lead):
    base = f"{DAY}-{CYCLE:02}-{lead:03}"
    source = D if (D/(base+".nc")).exists() else C
    if source == C:
        remote = f"gfs.{DAY:%Y%m%d}/06/atmos/gfs.t06z.pgrb2.0p25.f{lead:03}.idx"
        with cache(pilot,C):
            pilot.fetch(base+".idx", pilot.AWS+remote)
            pilot.grid(DAY,CYCLE,lead)
    with cache(weather, source):
        return weather.unpack(DAY,CYCLE,lead)

def integrate(start, stop, knots, temp, rain):
    edges = sorted({start,stop,*[i for i in knots if start<i<stop]})
    duration = stop-start
    mean = np.trapezoid(np.interp(edges,knots,temp),edges)/duration
    total = sum(v*max(0,min(stop,b)-max(start,b-3))/3 for b,v in zip(knots[1:],rain))
    return float(mean), float(total)

def main():
    leads = list(range(3,40,3))
    files = [load_lead(f) for f in leads]
    temp = [v[0]["Delhi"]["T"]-273.15 for v in files]
    rain = [weather.amount(a[1],a[0]["Delhi"]["rain"],b[1],b[0]["Delhi"]["rain"]) for a,b in zip(files,files[1:])]
    windows = {"elapsed":(4.5,10.5), "future":(10.5,28.5), "bulletin":(4.5,28.5), "pm":(12.5,36.5)}
    summary = {}
    for name,(a,b) in windows.items():
        mean,amount = integrate(a,b,leads,temp,rain)
        hourly = [integrate(x,x+1,leads,temp,rain) for x in np.arange(a,b)]
        assert abs(sum(x[1] for x in hourly)-amount)<0.001
        assert abs(np.mean([x[0] for x in hourly])-mean)<1e-8
        summary[name] = dict(hours=len(hourly),temperature_C=mean,rain_mm=amount)
    assert abs(summary["elapsed"]["rain_mm"]+summary["future"]["rain_mm"]-summary["bulletin"]["rain_mm"])<0.001
    commit_json(C/"dual-window.json",dict(issue=str(DAY),cycle=CYCLE,leads=leads,windows=summary))

if __name__=="__main__":
    main()
