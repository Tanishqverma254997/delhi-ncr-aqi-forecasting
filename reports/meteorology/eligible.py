"""Acquire regional values only for the freshest metadata-qualified cycle per date."""
from pilot import *
def schedule():
 pairs=[]
 for d in dates:
  for h in (12,6,0):
   p=D/f'{d}-{h:02}-availability.json'
   if not p.exists():continue
   a=json.loads(p.read_text())
   if len(a)==10 and all(x['pass_timing'] and x['fields_ok']!=False for x in a):
    pairs.append((d,h));break
 return pairs
if __name__=='__main__':
 start=time.monotonic()
 errors=batch(grid,[(d,h,f) for d,h in schedule() for f in steps(h)],3)
 commit_json(D/'eligible-run.json',dict(errors=errors,seconds=time.monotonic()-start))
