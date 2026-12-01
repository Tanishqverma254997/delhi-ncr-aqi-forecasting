"""Check a single terrain message and audit native GRIB parameter/packing identifiers."""
from moisture_check import C, D, MemoryFile, Window, np, AWS, session, dt, json, hashlib, time
from census import commit_json
from scipy.io import netcdf_file
from validate_weather import interp
import struct

def terrain():
    name="2025-01-15-12-012"
    rows=(D/(name+".idx")).read_text().splitlines()
    i=next(i for i,s in enumerate(rows) if ":HGT:surface:12 hour fcst:" in s)
    a,b=int(rows[i].split(":")[1]),int(rows[i+1].split(":")[1])-1
    url=AWS+"gfs.20250115/12/atmos/gfs.t12z.pgrb2.0p25.f012"
    path=C/"pilot-terrain.grib2"
    receipt=C/"pilot-terrain-receipt.json"
    if not receipt.exists():
        t=time.monotonic()
        with session().get(url,headers={"Range":f"bytes={a}-{b}"},stream=True,timeout=45) as r:
            if r.status_code!=206 or not r.headers["Content-Range"].startswith(f"bytes {a}-{b}/"):
                raise ValueError("range")
            raw=r.content
        assert len(raw)==b-a+1 and raw[-4:]==b"7777"
        path.write_bytes(raw)
        commit_json(receipt,dict(url=url,offset=a,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),
                                 seconds=time.monotonic()-t,inventory=rows[i]))
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==json.loads(receipt.read_text())["sha256"]
    with MemoryFile(raw) as mem,mem.open() as src:
        assert src.tags(1)["GRIB_ELEMENT"]=="HGT"
        def height(y,x):
            col,row=(~src.transform)*(x,y)
            col-=0.5
            row-=0.5
            i,j=int(np.floor(col)),int(np.floor(row))
            corners=src.read(1,window=Window(i,j,2,2))
            return float(np.sum(corners*np.outer([1-row+j,row-j],[1-col+i,col-i])))
        return {p:height(*yx) for p,yx in {"airport":(28.5665,77.103088),"Delhi":(28.65,77.30),
                                          "Ludhiana":(30.9,75.85)}.items()}

def sections(raw):
    assert raw[:4]==b"GRIB" and raw[7]==2 and int.from_bytes(raw[8:16])==len(raw)
    i=16
    result={}
    while i<len(raw)-4:
        n=int.from_bytes(raw[i:i+4])
        if n<5 or i+n>len(raw)-4:
            raise ValueError("invalid section length")
        result[raw[i+4]]=raw[i:i+n]
        i+=n
    assert raw[i:]==b"7777"
    return result

def magnitude_signed(raw):
    n=int.from_bytes(raw)
    sign=1<<(8*len(raw)-1)
    return -(n-sign) if n&sign else n

def main():
    results=[]
    codes={"TMP":(0,0,103),"DPT":(0,6,103),"RH":(1,1,103),"SPFH":(1,0,103),
           "PRES":(3,0,1),"PRMSL":(3,1,101)}
    for p in sorted(C.glob("*.grb")):
        field=p.stem.rsplit("-",1)[1]
        raw=p.read_bytes()
        s=sections(raw)
        stamp=dt.date.fromisoformat(p.name[:10])
        init=dt.datetime(int.from_bytes(s[1][12:14]),*s[1][14:19],tzinfo=dt.timezone.utc)
        assert init.date()==stamp and init.hour==12 and int.from_bytes(s[4][18:22])==12 and s[4][17]==1
        assert (s[4][9],s[4][10],s[4][22])==codes[field]
        if s[4][22]==103:
            assert s[4][23]==0 and int.from_bytes(s[4][24:28])==2
        assert raw[6]==0
        results.append(dict(sample=p.name,discipline=raw[6],category=s[4][9],parameter=s[4][10],surface=s[4][22],
                            valid=(init+dt.timedelta(hours=12)).isoformat(),packing=int.from_bytes(s[5][9:11]),
                            decimal_scale=magnitude_signed(s[5][17:19]),binary_scale=magnitude_signed(s[5][15:17]),
                            reference=struct.unpack(">f",s[5][11:15])[0]))
    commit_json(C/"grid-diagnostics.json",dict(terrain_gpm=terrain(),parameters=results))

if __name__=="__main__":
    main()
