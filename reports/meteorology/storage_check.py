"""In-memory lossless packaging benchmark on the 190 previously acquired regional grids."""
from io import BytesIO
import time
import numpy as np
from scipy.io import netcdf_file
from census import C, D, json, commit_json
from pilot import fields, steps

def benchmark():
    rows = []
    selected = json.loads((D / "results.json").read_text())["selected"]
    for day, cycle in selected.items():
        if cycle is None:
            continue
        start = time.perf_counter()
        cpu = time.process_time()
        byte_count = 0
        stacks = {}
        for lead in steps(cycle):
            path = D / f"{day}-{cycle:02}-{lead:03}.nc"
            byte_count += path.stat().st_size
            with netcdf_file(str(path),mmap=False) as nc:
                variables = nc.variables
                def append(key,value):
                    stacks.setdefault(key,[]).append(np.array(value,copy=True))
                for key, levels in zip(fields,[(2,),(2,),(10,),(10,),(),(),(92500,85000),(92500,85000)]):
                    v = variables[key]
                    if levels:
                        axis = variables[v.dimensions[1]][:]
                        for level in levels:
                            append(key+"_"+str(level),v[0,int(np.flatnonzero(axis==level).item())])
                    else:
                        append(key,v[0])
                rain = next(v for k,v in variables.items() if k.startswith("Total_precipitation"))
                time_axis = variables[rain.dimensions[0]]
                bounds = variables[time_axis.bounds.decode()][:]
                i = min((j for j,(lo,hi) in enumerate(bounds) if hi==lead and lo<hi),
                        key=lambda j: lead-bounds[j,0])
                append("rain",rain[i])
                append("rain_bounds",bounds[i])
                lat = variables["latitude"][:].copy()
                lon = variables["longitude"][:].copy()
        arrays = {k:np.stack(v) for k,v in stacks.items()}
        arrays.update(latitude=lat,longitude=lon,leads=np.array(steps(cycle)),init=np.array(f"{day}T{cycle:02}:00Z"))
        buffer = BytesIO()
        np.savez_compressed(buffer,**arrays)
        buffer.seek(0)
        with np.load(buffer) as packed:
            for key,array in arrays.items():
                np.testing.assert_array_equal(array, packed[key])
        rows.append(dict(day=day,source_bytes=byte_count,packed_bytes=buffer.getbuffer().nbytes,
                         seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu))
    commit_json(C/"storage.json", rows)

if __name__=="__main__":
    benchmark()
