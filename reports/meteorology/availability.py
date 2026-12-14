from pilot import *
from email.utils import parsedate_to_datetime
def audit(day,h):
 dest=D/f'{day}-{h:02}-availability.json'
 if dest.exists():return
 cutoff=dt.datetime.combine(day,dt.time(16,30),dt.timezone.utc)
 obj=stamps(day,h);results=[]
 for lead in steps(h):
  k=f'{lead:03}';entry={'lead':lead};results.append(entry)
  if k in obj:
   prefix=f'gfs.{day:%Y%m%d}/{h:02}/atmos/gfs.t{h:02}z.pgrb2.0p25.f{k}'
   b=fetch(f'{day}-{h:02}-{k}.idx',AWS+prefix+'.idx').decode()
   rows=[x.split(':') for x in b.splitlines() if len(x.split(':'))>=6 and f'd={day:%Y%m%d}{h:02}' in x]
   req=[('TMP','2 m above ground'),('RH','2 m above ground'),('UGRD','10 m above ground'),('VGRD','10 m above ground'),('PRES','surface'),('HPBL','surface')]+[(n,f'{p} mb') for n in ('TMP','HGT') for p in (850,925)]
   missing=[str(v) for v in req if not any(tuple(x[3:5])==v and x[5]==f'{lead} hour fcst' for x in rows)]
   rain=[x[5] for x in rows if x[3:5]==['APCP','surface'] and re.search(r'-'+str(lead)+r' hour acc',x[5])]
   entry.update(missing=missing,rain=rain,archive_stamp=obj[k],provider='AWS',pass_timing=dt.datetime.fromisoformat(obj[k])<=cutoff,fields_ok=not missing and bool(rain))
  else:
   url='https://data.gdex.ucar.edu/d084001/'+fname(day,h,lead)
   r=session().head(url,timeout=20);stamp=r.headers.get('Last-Modified')
   passed=r.ok and bool(stamp) and parsedate_to_datetime(stamp)<=cutoff
   entry.update(url=url,status=r.status_code,archive_stamp=stamp,provider='GDEX',pass_timing=passed,fields_ok=None)
   if not passed:break # single failed required object rules out this entire cycle
 commit_json(dest,results)
if __name__=='__main__':
 errors=batch(audit,[(d,h) for d in dates for h in (12,6)],8)
 errors+=batch(audit,[(d,0) for d in dates if not any((D/f'{d}-{h:02}-availability.json').exists() and all(x['pass_timing'] and x['fields_ok']!=False for x in json.loads((D/f'{d}-{h:02}-availability.json').read_text())) for h in (12,6))],6)
 commit_json(D/'availability-errors.json',errors)
