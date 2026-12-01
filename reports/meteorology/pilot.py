"""Run from repository root. Bounded seasonal GFS/ERA5 pilot, cached HTTP evidence."""
import concurrent.futures as cf
import datetime as dt
import hashlib,json,re,sys,time,threading
from pathlib import Path
from xml.etree import ElementTree as ET
import requests,numpy as np
from scipy.io import netcdf_file
from io import BytesIO
sys.path.insert(0,'historical')
from obtain_history import session
from audit_cache import commit_json
D=Path('data/experimental/weather_pilot_v1')
D.mkdir(exist_ok=True,parents=True)
dates=[dt.date(y,m,15) for y in range(2016,2026) for m in (1,4,7,10)]
AWS='https://noaa-gfs-bdp-pds.s3.amazonaws.com/'
G='https://thredds.rda.ucar.edu/thredds/ncss/grid/files/g/d084001/'
fields=['Temperature_height_above_ground','Relative_humidity_height_above_ground','u-component_of_wind_height_above_ground','v-component_of_wind_height_above_ground','Planetary_Boundary_Layer_Height_surface','Pressure_surface','Temperature_isobaric','Geopotential_height_isobaric']
def fetch(key,url,params=None):
 p=D/key;m=p.with_suffix(p.suffix+'.json')
 if m.exists() and p.exists():
  b=p.read_bytes();j=json.loads(m.read_text())
  if hashlib.sha256(b).hexdigest()!=j['sha256']:raise ValueError(key)
  return b
 t=time.monotonic()
 for i in range(2):
  try:
   r=session().get(url,params=params,timeout=(8,55));r.raise_for_status();break
  except requests.RequestException:
   if i:raise
   time.sleep(2)
 b=r.content
 if len(b)>15000000:raise ValueError('unexpected subset size')
 tmp=p.with_suffix(p.suffix+'.part');tmp.write_bytes(b);tmp.replace(p)
 commit_json(m,dict(url=r.url,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b),seconds=round(time.monotonic()-t,3),retrieved=dt.datetime.now(dt.timezone.utc).isoformat(),modified=r.headers.get('Last-Modified')))
 return b
def fname(day,h,f):
 d=day.strftime('%Y%m%d');return f'{d[:4]}/{d}/gfs.0p25.{d}{h:02}.f{f:03}.grib2'
def steps(h):return list(range(18-h,46-h,3))
def stamps(day,h):
 d=day.strftime('%Y%m%d');prefix=f'gfs.{d}/{h:02}/atmos/gfs.t{h:02}z.pgrb2.0p25.f'
 b=fetch(f'{d}-{h}-objects.xml',AWS,{'list-type':2,'prefix':prefix})
 root=ET.fromstring(b)
 return {x.findtext('{*}Key')[len(prefix):]:x.findtext('{*}LastModified') for x in root.findall('{*}Contents')}
def era(day):
 target=day+dt.timedelta(days=1)
 return fetch(str(day)+'-era.json','https://archive-api.open-meteo.com/v1/archive',dict(latitude=28.65,longitude=77.30,start_date=str(day),end_date=str(target),models='era5',timezone='GMT',wind_speed_unit='ms',hourly='temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,surface_pressure'))
def grid(day,h,f):
 key=f'{day}-{h:02}-{f:03}.nc'
 url=G+fname(day,h,f)
 # Six-hour accumulations at even multiples of six, three-hour otherwise.
 rain='Total_precipitation_surface_'+str(6 if f%6==0 else 3)+'_Hour_Accumulation'
 idx=D/f'{day}-{h:02}-{f:03}.idx'
 if idx.exists():
  import re
  bounds=set(re.findall(r':APCP:surface:(\d+-\d+) (?:hour|day) acc',idx.read_text()))
  if len(bounds)>1:rain='Total_precipitation_surface_Mixed_intervals_Accumulation'
 return fetch(key,url,dict(time='all',var=','.join(fields+[rain]),north=33,south=27,west=73,east=79,accept='netcdf3'))
def attempt(fn,*args):
 try:fn(*args);return None
 except Exception as e:return [str(x) for x in args]+[str(e)[:300]]
def batch(fn,items,n):
 with cf.ThreadPoolExecutor(n) as pool:return [x for x in pool.map(lambda a:attempt(fn,*a),items) if x]
if __name__=='__main__':
 mode=sys.argv[1];start=time.monotonic()
 if mode=='meta':
  errors=batch(stamps,[(d,h) for d in dates for h in (12,6,0)],8)+batch(era,[(d,) for d in dates],4)
 else:
  if mode=='primary':pairs=[(d,h) for d in dates for h in (12,6)]
  else:pairs=[(dt.date.fromisoformat(s),0) for s in sys.argv[2:]]
  errors=batch(grid,[(d,h,f) for d,h in pairs for f in steps(h)],3)
 commit_json(D/(mode+'-run.json'),dict(wall_seconds=time.monotonic()-start,errors=errors))
 print(mode,len(errors),errors[:2],flush=True)
