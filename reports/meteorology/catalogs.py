from pilot import *
def catalog(day):
 url=f'https://thredds.rda.ucar.edu/thredds/catalog/files/g/d084001/{day:%Y}/{day:%Y%m%d}/catalog.xml'
 root=ET.fromstring(fetch(f'{day}-catalog.xml',url))
 lookup={x.get('name'):x for x in root.iter() if x.tag.endswith('dataset')}
 result={}
 for h in (12,6,0):
  rows=[]
  for f in steps(h):
   name=fname(day,h,f).split('/')[-1];node=lookup.get(name)
   stamp=None if node is None else node.findtext('{*}date')
   rows.append({'lead':f,'exists':node is not None,'modified':stamp})
  result[h]=rows
 commit_json(D/f'{day}-catalog.json',result)
if __name__=='__main__':print(batch(catalog,[(d,) for d in dates],1))
