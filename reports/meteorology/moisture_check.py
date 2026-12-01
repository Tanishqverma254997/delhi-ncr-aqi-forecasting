"""Check four original operational GRIB fields plus pressure on four pilot dates."""
from census import C
from validate_weather import *
import os,tempfile
sys.path.insert(0,str(Path(tempfile.gettempdir())/'met_raster'))
from rasterio.io import MemoryFile
from rasterio.windows import Window
def sat(t):return 6.112*np.exp(17.67*t/(t+243.5))
def sample(day):
 h=12;lead=12
 idx=(D/f'{day}-12-012.idx').read_text().splitlines()
 url=AWS+f'gfs.{day:%Y%m%d}/12/atmos/gfs.t12z.pgrb2.0p25.f012'
 result={}
 for name in ['TMP','DPT','RH','SPFH','PRES','PRMSL']:
  level={'PRES':'surface','PRMSL':'mean sea level'}.get(name,'2 m above ground')
  i=next(i for i,s in enumerate(idx) if f':{name}:{level}:12 hour fcst:' in s)
  a=int(idx[i].split(':')[1]);b=int(idx[i+1].split(':')[1])-1
  p=C/f'{day}-{name}.grb';meta=C/(p.name+'.json')
  if not meta.exists():
   t=time.monotonic()
   with session().get(url,headers={'Range':f'bytes={a}-{b}'},stream=True,timeout=35) as r:
    if r.status_code!=206 or not r.headers['Content-Range'].startswith(f'bytes {a}-{b}/'):raise ValueError('range')
    content=r.content
   if len(content)!=b-a+1 or content[:4]!=b'GRIB' or content[-4:]!=b'7777':raise ValueError('GRIB')
   p.write_bytes(content);commit_json(meta,dict(url=url,offset=a,bytes=len(content),seconds=time.monotonic()-t,sha256=hashlib.sha256(content).hexdigest(),inventory=idx[i]))
  raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==json.loads(meta.read_text())['sha256']
  with MemoryFile(raw) as mem,mem.open() as src:
   tag=src.tags(1);assert tag['GRIB_ELEMENT']==name
   def point(y,x):
    col,row=(~src.transform)*(x,y);col-=.5;row-=.5;i=int(np.floor(col));j=int(np.floor(row))
    pix=src.read(1,window=Window(i,j,2,2));return float(np.sum(pix*np.outer([1-row+j,row-j],[1-col+i,col-i])))
   result[name]=dict(unit=tag['GRIB_UNIT'],valid=tag.get('GRIB_VALID_TIME'),value=point(28.65,77.30),Punjab=point(30.90,75.85),Shadipur=point(28.6515,77.1473))
 r={k:v['value'] for k,v in result.items()}
 orig=unpack(day,h,lead)[0]['Delhi']
 result['check']=dict(ncss_T=orig['T']-273.15,ncss_RH=orig['RH'],ncss_P=orig['P'],rh_td=100*sat(r['DPT'])/sat(r['TMP']),rh_q=100*(r['PRES']/100)*r['SPFH']/(.622+.378*r['SPFH'])/sat(r['TMP']))
 commit_json(C/f'{day}-moisture.json',result)
if __name__=='__main__':
 for m in [1,4,7,10]:sample(dt.date(2025,m,15))
