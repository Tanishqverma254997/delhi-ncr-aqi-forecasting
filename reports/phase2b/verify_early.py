import json,sys,hashlib
from pathlib import Path
import pandas as pd,pyarrow.parquet as pq,numpy as np
repo=Path.cwd();sys.path.insert(0,str(repo));from phase2.verify import compare,RULE
from phase2.common import ZONE,SPECIES,COLUMNS,local_start,digest
from phase2.build import aggregate
D=repo/'data/experimental/phase2b_evidence';out=Path(__file__).resolve().parent
cat=json.loads((D/'old-archive-catalogue.json').read_text());plan=json.loads((D/'station-sample-plan.json').read_text()); files={x['path']:x for x in cat['files']};by={(sid,day):paths for sid,day,paths in cat['dates']}
rows=[];groups=[]
for g in plan:
 y,sid=g['year'],g['id']
 if y>2018:continue
 q=pq.read_table(D/f'cpcb-air-quality-{y}.parquet',columns=['Timestamp','Station Name',*COLUMNS],filters=[('Station ID','=',sid),('State','=','Delhi')]).to_pandas().rename(columns=COLUMNS)
 assert set(q['Station Name'])=={g['station']};q=q.set_index('Timestamp').sort_index();assert q.index.is_unique
 raw=q.pm25.where(q.pm25.ge(0));res=[]
 for day in g['dates']+[f'{y}-01-15']:
  paths=by[sid,day];r={'year':y,'id':sid,'date':day,'role':'winter' if day.endswith('-01-15') else ('selection' if day==g['dates'][0] else 'confirmation')};res.append(r);rows.append(r)
  if not paths:r['status']='no archived station-month';continue
  assert len(paths)==1;f=D/files[paths[0]]['file'];assert digest(f)==files[paths[0]]['sha256'];schema=next(x[2] for x in cat['annual_prefixes'] if x[0].startswith(str(y))).split(',')
  # Station names contain unquoted commas. Match the complete station identity before splitting the pollutant fields.
  values=[];ts=[];ends=[];tag=',Delhi,Delhi,'+g['station']+','
  for line in f.read_text(encoding='utf-8-sig').splitlines():
   stamps,chem=line.split(tag);cols=chem.split(',');assert len(cols)==len(schema)-7,(f,len(cols),len(schema));a,b,c,d=stamps.split(',')
   ts.append(a+' '+b);ends.append(c+' '+d);values.append(cols[schema.index('PM2_5')-7])
  ti=pd.to_datetime(ts,format='%d-%b-%Y %H:%M').tz_localize(ZONE);te=pd.to_datetime(ends,format='%d-%b-%Y %H:%M').tz_localize(ZONE);assert ti.is_unique and (te-ti==pd.Timedelta(minutes=15)).all()
  ref=pd.Series(pd.to_numeric(pd.Series(values),errors='raise').to_numpy(),index=ti).loc[day];r.update(file=f.name,sha256=digest(f),intervals_validated=len(ti),**compare(raw,ref))
  k=r['winner'];t=q.copy();t['start_ist']=local_start(t.index,k);t=t[t.start_ist.dt.strftime('%Y-%m-%d').eq(day)]
  if not t.empty:
   h,_=aggregate(t);b=ref.where(ref.ge(0)).resample('h');delta=(h.pm25.where(h.pm25_n.eq(4))-b.mean().where(b.count().eq(4))).dropna().abs()
   r['built_hours']=len(delta);r['built_match']=int(delta.le(.11).sum())
  r['status']='pass' if r['passed'] else 'inconclusive'
 core=res[:len(g['dates'])];win=res[-1]
 ok=(len(core)==2 and all(x.get('passed') for x in core) and core[0]['winner']==core[1]['winner'] and core[1].get('built_hours',0)>=10 and core[1]['built_match']/core[1]['built_hours']>=.90)
 contradiction=bool(win.get('passed') and ok and win['winner']!=core[0]['winner'])
 groups.append({'id':sid,'year':y,'station':g['station'],'decision':core[0]['winner'] if ok and not contradiction else None,'winter':win['status'],'winter_contradiction':contradiction})
(out/'early-decisions.json').write_text(json.dumps({'policy':digest(repo/'phase2/policy.json'),'archive_commit':cat['commit'],'decisions':groups,'dates':rows},indent=2));print(groups)

