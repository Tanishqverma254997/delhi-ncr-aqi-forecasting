from census import C,D,cf,session,commit_json
from validate_weather import dates,unpack,steps,fields,netcdf_file,interp,source,pq,pd,np,json,dt
from pathlib import Path
import hashlib,time
def sat(t):return 6.112*np.exp(17.67*t/(243.5+t))
def era(d):
 p=C/(d+'-dew.json')
 if not p.exists():
  end=str(dt.date.fromisoformat(d)+dt.timedelta(days=2))
  params=dict(latitude='28.65,30.90',longitude='77.30,75.85',models='era5',timezone='GMT',start_date=d,end_date=end,hourly='temperature_2m,dew_point_2m,relative_humidity_2m,surface_pressure,pressure_msl')
  r=session().get('https://archive-api.open-meteo.com/v1/archive',params=params,timeout=35);r.raise_for_status()
  commit_json(p,dict(url=r.url,sha256=hashlib.sha256(r.content).hexdigest(),data=r.json()))
 return json.loads(p.read_text())['data']
def main():
 selected={d:h for d,h in json.loads((D/'results.json').read_text())['selected'].items() if h is not None}
 with cf.ThreadPoolExecutor(3) as pool:list(pool.map(era,selected))
 rows=[]
 for d,h in selected.items():
  sites=era(d)
  for lead in steps(h):
   valid=pd.Timestamp(d)+pd.Timedelta(hours=h+lead)
   with netcdf_file(str(D/f'{d}-{h:02}-{lead:03}.nc'),mmap=False) as nc:
    v=nc.variables;lat=v['latitude'][:];lon=v['longitude'][:]
    for site,(y,x),reference in zip(['Delhi','Ludhiana'],[(28.65,77.30),(30.90,75.85)],sites):
     t,r=[interp(v[k][0,int(np.flatnonzero(v[v[k].dimensions[1]][:]==2).item())],lat,lon,y,x) for k in fields[:2]]
     t-=273.15
     ref=reference['hourly'];i=ref['time'].index(valid.strftime('%Y-%m-%dT%H:%M'))
     te=ref['temperature_2m'][i];td=ref['dew_point_2m'][i];rh=ref['relative_humidity_2m'][i]
     e=sat(td);ef=sat(t)*r/100
     nearest=float(v[fields[1]][0,0,np.abs(lat-y).argmin(),np.abs(lon-x).argmin()])
     rows.append(dict(issue=d,season={1:'winter',4:'pre-monsoon',7:'monsoon',10:'post-monsoon'}[int(d[5:7])],site=site,t_bias=t-te,rh_bias=r-rh,era_closure=100*e/sat(te)-rh,temp_component=100*e*(1/sat(t)-1/sat(te)),moisture_component=100*(ef-e)/sat(t),nearest_delta=nearest-r,mslp_surface=ref['pressure_msl'][i]-ref['surface_pressure'][i]))
 df=pd.DataFrame(rows);stats=df.drop(columns='issue').groupby(['site','season']).mean().round(3)
 local=[]
 for year in range(2021,2026):
  p=source(year);cols=pq.ParquetFile(p).schema.names;k=next(n for n in cols if n.startswith('AT ('))
  b=pq.read_table(p,columns=['Station ID',k],filters=[('State','=','Delhi')]).to_pandas()
  z=b[b['Station ID']=='site_113'][k];local.append(dict(year=year,rows=len(z),non_null=int(z.count()),plausible=int(z.between(-10,55).sum()),other_non_null=int(b.loc[b['Station ID']!='site_113',k].count())))
 commit_json(C/'thermo.json',dict(season=stats.reset_index().to_dict('records'),mean=df.drop(columns=['issue','season']).groupby('site').mean().round(3).reset_index().to_dict('records'),n=len(rows),local=local))
if __name__=='__main__':main()
