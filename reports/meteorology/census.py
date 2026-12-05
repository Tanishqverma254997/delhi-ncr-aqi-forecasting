"""Enumerate archive objects; no GRIB value requests. Run from repository root."""
from pilot import AWS,D,session,ET,dt,cf,time,json,hashlib,Path,commit_json
import calendar
C=D.parent/'weather_census_v1';C.mkdir(exist_ok=True)
def listing(key,params):
 p=C/(key+'.json')
 if p.exists():return json.loads(p.read_text())
 for attempt in range(4):
  try:
   t=time.monotonic();r=session().get(AWS,params=params,timeout=(8,35));r.raise_for_status();root=ET.fromstring(r.content)
   rec=dict(url=r.url,sha256=hashlib.sha256(r.content).hexdigest(),bytes=len(r.content),seconds=time.monotonic()-t,
            prefixes=[x.text for x in root.findall('{*}CommonPrefixes/{*}Prefix')],
            objects={v.findtext('{*}Key').split('/')[-1]:v.findtext('{*}LastModified') for v in root.findall('{*}Contents')},
            truncated=root.findtext('{*}IsTruncated'))
   commit_json(p,rec);return rec
  except Exception:
   if attempt==3:raise
   time.sleep(2**attempt)
def month(ym):
 m=listing(ym,{'list-type':2,'prefix':'gfs.'+ym,'delimiter':'/'})
 assert m['truncated']=='false'
 return [p[4:-1] for p in m['prefixes'] if len(p)==13]
def get(task):
 day,h=task
 key=f'gfs.t{h:02}z.pgrb2.0p25.f';base=f'gfs.{day}/{h:02}/atmos/'
 pilot=D/f'{day}-{h}-objects.xml'
 if pilot.exists():
  root=ET.fromstring(pilot.read_bytes())
  return {x.findtext('{*}Key').split('/')[-1]:x.findtext('{*}LastModified') for x in root.findall('{*}Contents')}
 return listing(f'{day}-{h}',{'list-type':2,'prefix':base+key,'max-keys':100})['objects']
def daytask(day):
 out=C/(day+'-decision.json')
 if out.exists():return
 cutoff=dt.datetime.strptime(day,'%Y%m%d').replace(hour=16,minute=30,tzinfo=dt.timezone.utc)
 result={}
 for h in (12,6,0):
  obj=get((day,h));row={}
  for name,start,end in [('pm',18,45),('future',15,36),('full',9,36)]:
   leads=list(range(start-h,end-h+1,3))
   keys=[f'gfs.t{h:02}z.pgrb2.0p25.f{f:03}' for f in leads]
   stamps=[obj[k] for k in keys if k in obj]
   row[name]=dict(complete=len(stamps)==len(keys),latest=max(stamps,default=None),
                  timely=len(stamps)==len(keys) and all(dt.datetime.fromisoformat(s)<=cutoff for s in stamps))
  result[h]=row
 commit_json(out,result)
def main():
 months=[f'{y}{m:02}' for y in range(2016,2026) for m in range(1,13)]
 with cf.ThreadPoolExecutor(16) as pool:
  present=sorted(set(d for days in pool.map(month,months) for d in days))
  print('Date prefixes',len(present),present[:1],flush=True)
  list(pool.map(daytask,present))
 print('complete',flush=True)
if __name__=='__main__':main()
