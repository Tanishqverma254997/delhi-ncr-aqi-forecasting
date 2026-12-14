"""Compare every selected cell with the previously validated GDEX bulk run."""
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

import numpy as np
from scipy.io import netcdf_file

CACHE=Path("data/experimental/weather_census_v1")
OUT=CACHE/"narrow-2024101506"
GROUPS={"surface":{"PRES_L1":(None,b"Pa"),"HPBL_L1":(None,b"m"),"A_PCP_L1_Accum_1":(None,b"kg m-2")},
        "screen":{k:([2],u) for k,u in [("TMP_L103",b"K"),("DPT_L103",b"K"),("SPF_H_L103",b"kg kg-1"),("R_H_L103",b"%")]},
        "wind":{k:([10],b"m s-1") for k in ["U_GRD_L103","V_GRD_L103"]},
        "pressure":{k:([925,850],u) for k,u in [("TMP_L100",b"K"),("HGT_L100",b"gpm")]}}

def layer(n,k,level):
    v=n.variables[k]
    if level is None:return v[0].copy()
    unit=b"mbar" if k.endswith("L100") else b"m"
    if len(v.dimensions)==3:
        assert str(level).encode()+b" "+unit in v.level,(k,v.level)
        return v[0].copy()
    axis=n.variables[v.dimensions[1]];assert axis.units==unit
    return v[0,int(np.flatnonzero(axis[:]==level).item())].copy()

def main():
    counts={};packed={};total=0;meta={};max_diff=0
    for group,fields in GROUPS.items():
        j=json.loads((OUT/(group+".json")).read_text());meta[group]=j
        raw=(OUT/(group+".tar")).read_bytes();assert hashlib.sha256(raw).hexdigest()==j["sha256"];total+=len(raw)
        seen=set()
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            for member in tar.getmembers():
                if not member.isfile():continue
                match=re.fullmatch(r"gfs\.0p25\.2024101506\.f(\d{3})\.grib2\.nc",Path(member.name).name)
                assert match,member.name
                lead=int(match[1]);assert lead not in seen;seen.add(lead)
                with netcdf_file(tar.extractfile(member),mmap=False) as n, netcdf_file(str(CACHE/"bulk-1018469"/Path(member.name).name),mmap=False) as ref:
                    v=n.variables
                    assert all(np.array_equal(v[k][:],ref.variables[k][:]) for k in ("lat","lon"))
                    actual={k for k,a in v.items() if a.dimensions[-2:]==("lat","lon")}
                    assert actual==set(fields),(group,actual)
                    for k,(levels,u) in fields.items():
                        a=v[k];t=a.dimensions[0];idx=t[4:]
                        assert a.units==u and ref.variables[k].units==u
                        assert v["ref_date_time"+idx][:].tobytes()==b"2024101506"
                        np.testing.assert_array_equal(v[t][:],ref.variables[ref.variables[k].dimensions[0]][:])
                        assert v[t].units==ref.variables[ref.variables[k].dimensions[0]].units
                        if k.startswith("A_PCP"):
                            np.testing.assert_array_equal(v["time_bnds"+idx][:].ravel()-6,[lead-(3 if lead%6 else 6),lead])
                        else:assert v["forecast_hour"+idx][:].item()==lead
                        if levels and len(a.dimensions)==4: assert set(v[a.dimensions[1]][:])==set(levels)
                        for level in levels or [None]:
                            x=layer(n,k,level);y=layer(ref,k,level)
                            mask=(x==a._FillValue)|~np.isfinite(x)
                            np.testing.assert_array_equal(mask,(y==ref.variables[k]._FillValue)|~np.isfinite(y))
                            np.testing.assert_array_equal(x[~mask],y[~mask])
                            name=f"{lead}_{k}_{level}";packed[name]=x;packed[name+"_mask"]=mask
                            counts[k]=counts.get(k,0)+x.size
        assert seen==set(range(3,40,3))
    stream=io.BytesIO();np.savez_compressed(stream,**packed)
    stream.seek(0)
    with np.load(stream) as archive:
        for k,v in packed.items():np.testing.assert_array_equal(v,archive[k])
    result=dict(bytes=total,compressed_arrays_and_masks=stream.getbuffer().nbytes,cell_counts=counts,
                maximum_absolute_difference=max_diff,transfer_projection_GB=total*1770/1e9,
                array_storage_projection_GB=stream.getbuffer().nbytes*1770/1e9,
                elapsed_seconds=max(v["download_end"] for v in meta.values())-min(v["submitted"] for v in meta.values()),
                timing={k:dict(events=v["events"],submitted=v["submitted"],download=v["download_end"]-v["download_start"]) for k,v in meta.items()})
    (OUT/"validation.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
if __name__=="__main__":main()
