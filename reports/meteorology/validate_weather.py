"""Validate regional cutouts, record point estimates and pair with retrospective references."""
from pilot import *
import pandas as pd
from station_sources import source
import pyarrow.parquet as pq
from collections import Counter
from phase2.common import local_start
POINTS={'Delhi':(28.65,77.30),'Shadipur':(28.6515,77.1473)}
def clean(x):
 a=np.asarray(x,dtype='float64')
 return np.where(np.isfinite(a)&(np.abs(a)<1e15),a,np.nan)
def interp(grid,lat,lon,y,x):
 ys=np.argsort(lat);xs=np.argsort(lon);la=lat[ys];lo=lon[xs]
 if not la[0]<=y<la[-1] or not lo[0]<=x<lo[-1]:raise ValueError('outside box')
 j=np.searchsorted(la,y,side='right')-1;i=np.searchsorted(lo,x,side='right')-1
 fy=(y-la[j])/(la[j+1]-la[j]);fx=(x-lo[i])/(lo[i+1]-lo[i])
 w=np.outer([1-fy,fy],[1-fx,fx])
 if abs(w.sum()-1)>1e-9:raise ValueError('weights')
 corners=grid[np.ix_(ys[j:j+2],xs[i:i+2])]
 if not np.isfinite(corners).all():raise ValueError('invalid corner')
 return float((w*corners).sum())
def unpack(day,h,lead):
 path=D/f'{day}-{h:02}-{lead:03}.nc'
 b=path.read_bytes()
 if hashlib.sha256(b).hexdigest()!=json.loads(Path(str(path)+'.json').read_text())['sha256']:raise ValueError('hash')
 with netcdf_file(BytesIO(b),mmap=False) as nc:
  v=nc.variables;lat=v['latitude'][:];lon=v['longitude'][:]
  if not (len(lat)==len(lon)==25 and np.allclose(sorted(lat),np.arange(27,33.01,.25)) and np.allclose(sorted(lon),np.arange(73,79.01,.25))):raise ValueError('domain')
  init=f'{day}T{h:02}:00:00Z'
  ref=v['reftime']
  if init not in ref.units.decode() or float(ref.data)!=0:raise ValueError('initialization')
  out={p:{} for p in POINTS}
  for short,key,lev,unit in [('T',fields[0],2,'K'),('RH',fields[1],2,'%'),('U',fields[2],10,'m/s'),('V',fields[3],10,'m/s'),('BLH',fields[4],None,'m'),('P',fields[5],None,'Pa')]+[(s+str(p),k,p*100,u) for s,k,u in [('T',fields[6],'K'),('Z',fields[7],'gpm')] for p in (850,925)]+[('rain',next(k for k in v if k.startswith('Total_precipitation')),None,'kg.m-2')]:
   a=v[key];t=v[a.dimensions[0]]
   if a.units.decode()!=unit or init not in t.units.decode():raise ValueError('units')
   record=0
   if short=='rain':
    intervals=v[t.bounds.decode()][:]
    record=min((i for i,(a0,b0) in enumerate(intervals) if b0==lead and a0<b0),key=lambda i:lead-intervals[i,0])
    lo,hi=intervals[record]
    if hi!=lead or lo>=hi:raise ValueError('rain bounds')
   elif float(t.data[0])!=lead:raise ValueError('valid time')
   if lev is not None:
    axis=v[a.dimensions[1]]
    if axis.units.decode()!=('Pa' if lev>100 else 'm'):raise ValueError('vertical units')
    layer=a[0,int(np.flatnonzero(axis[:]==lev).item())]
   else:layer=a[record]
   for p,(y,x) in POINTS.items():out[p][short]=interp(clean(layer),lat,lon,y,x)
 return out,(float(lo),float(hi))
def amount(prev_bounds,prev,new_bounds,new):
 a,b=new_bounds
 if b-a==3:q=new
 elif a==prev_bounds[0] and prev_bounds[1]==b-3:q=new-prev
 else:raise ValueError('unsupported rain window')
 if q<-.001:raise ValueError('negative rain')
 return max(0,q)
def hourly(day,h):
 leads=steps(h);files=[unpack(day,h,f) for f in leads];result=[]
 for point in POINTS:
  rows=[r[0][point] for r in files]
  rain=[amount(files[i-1][1],rows[i-1]['rain'],files[i][1],rows[i]['rain']) for i in range(1,len(files))]
  for hour in range(24):
   a=18.5-h+hour;b=a+1; knots=sorted({a,b,*[t for t in leads if a<t<b]})
   z={k:float(np.trapezoid(np.interp(knots,leads,[r[k] for r in rows]),knots)) for k in rows[0] if k!='rain'}
   z['rain']=sum(q*max(0,min(b,end)-max(a,end-3))/3 for q,end in zip(rain,leads[1:]))
   z['stability_K_per_km']=(z['T850']-z['T925'])*1000/(z['Z850']-z['Z925']) if z['P']>=92500 and z['Z850']>z['Z925'] else None
   z['start_utc']=(dt.datetime.combine(day,dt.time(h),dt.timezone.utc)+dt.timedelta(hours=a)).isoformat()
   z.update(point=point,hour_ist=hour);result.append(z)
  expected=sum(rain)-rain[0]*(0.5/3)-rain[-1]*(2.5/3)
  if abs(sum(r['rain'] for r in result[-24:])-expected)>.001:raise ValueError('daily rain conservation')
 return result
def refs():
 groups=json.loads(Path('historical/manifests/station-verification.json').read_text())['groups']
 ref={}
 for g in groups:
  if g['id']!='site_113' or not g['mapping']:continue
  p=source(g['year']);names=pq.ParquetFile(p).schema.names
  cols=[next(n for n in names if n.startswith(k+' (')) for k in ['AT','RH','WS']]
  df=pq.read_table(p,columns=['Timestamp']+cols,filters=[('Station ID','=','site_113')]).to_pandas()
  df.index=local_start(df.pop('Timestamp'),g['mapping']);df.columns=['T','RH','speed']
  df=df.loc[~df.index.duplicated(keep=False)].sort_index()
  for k,low,high in [('T',-10,55),('RH',0,100),('speed',0,60)]:df[k]=df[k].where(df[k].between(low,high))
  h=df.resample('h');ref.update(h.mean().where(h.count()>=3).to_dict('index'))
 return ref
def audit():
 start=time.monotonic();ref=refs();ledger={};pairs=[];fail=Counter()
 for day in dates:
  datekey=str(day);ledger[datekey]={}
  for h in (12,6,0):
   ap=D/f'{day}-{h:02}-availability.json'
   av=json.loads(ap.read_text()) if ap.exists() else []
   timely=len(av)==10 and all(x['pass_timing'] and x['fields_ok']!=False for x in av)
   rec=dict(timely=timely,count=sum((D/f'{day}-{h:02}-{f:03}.nc').exists() for f in steps(h)))
   ledger[datekey][h]=rec
   if rec['count']!=10:continue
   try:series=hourly(day,h)
   except Exception as e:rec['issue']=str(e);fail[str(e)]+=1;continue
   commit_json(D/f'{day}-{h:02}-hours.json',series);rec['decoded']=True
   E=json.loads((D/f'{day}-era.json').read_text())['hourly']
   for r in series:
    t=pd.Timestamp(r['start_utc']);center=t+pd.Timedelta(minutes=30)
    pred={'T':r['T']-273.15,'RH':r['RH'],'speed':np.hypot(r['U'],r['V'])}
    if r['point']=='Delhi':
     # Mean of a piecewise-linear instantaneous reference over the IST hour
     i=E['time'].index(center.strftime('%Y-%m-%dT%H:%M'))
     actual={k:sum(w*E[v][i+j] for j,w in [(-1,.125),(0,.75),(1,.125)]) for k,v in [('T','temperature_2m'),('RH','relative_humidity_2m'),('speed','wind_speed_10m')]}
     actual['rain']=(E['precipitation'][i]+E['precipitation'][i+1])/2
     pred['rain']=r['rain']
     actual['pressure']=sum(w*E['surface_pressure'][i+j] for j,w in [(-1,.125),(0,.75),(1,.125)])
     pred['pressure']=r['P']/100
    else:actual=ref.get(t,{})
    for k in pred:
     if np.isfinite(actual.get(k,np.nan)):pairs.append((datekey,h,r['point'],k,pred[k]-actual[k]))
 selected={d:next((h for h,r in cycles.items() if r['timely'] and r.get('decoded')),None) for d,cycles in ledger.items()}
 metrics={}
 for mode in ['timely','diagnostic12']:
  data=[v for v in pairs if (selected[v[0]]==v[1] if mode=='timely' else v[1]==12)]
  for p,k in sorted({(v[2],v[3]) for v in data}):
   err=np.array([v[-1] for v in data if v[2:4]==(p,k)])
   metrics[f'{mode}_{p}_{k}']=dict(n=len(err),mae=float(abs(err).mean()),bias=float(err.mean()))
 commit_json(D/'results.json',dict(ledger=ledger,selected=selected,metrics=metrics,errors=dict(fail),validation_seconds=time.monotonic()-start))
if __name__=='__main__':audit()
