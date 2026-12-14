"""Pair exact UTC FM-15 airport reports with unmodified pilot forecast grids."""
from thermodynamics import C, D, dt, pd, np, sat, fields, interp, json, steps, netcdf_file
from census import session, commit_json, hashlib, cf, time


def read_temperature(token):
    value, quality = token.split(",")
    if quality in {"1", "5"} and value != "+9999":
        return int(value) / 10


def check(item):
    date, cycle = item
    path = C / f"{date}-airport-input.json"
    if not path.exists():
        params = dict(dataset="global-hourly", stations="42181099999", startDate=date,
                      endDate=str(dt.date.fromisoformat(date) + dt.timedelta(days=2)),
                      format="json", dataTypes="TMP,DEW", includeStationLocation=1, includeStationName=1)
        for attempt in range(3):
            response = session().get("https://www.ncei.noaa.gov/access/services/data/v1", params=params, timeout=50)
            if response.ok:
                break
            time.sleep(3 * (attempt + 1))
        response.raise_for_status()
        commit_json(path, dict(url=response.url, sha256=hashlib.sha256(response.content).hexdigest(),
                               records=response.json()))
    records = json.loads(path.read_text())["records"]
    pairs = []
    for lead in steps(cycle):
        instant = (pd.Timestamp(date) + pd.Timedelta(hours=cycle + lead)).isoformat()
        matches = set()
        for row in records:
            if (row.get("STATION"), row.get("REPORT_TYPE"), row.get("DATE")) != ("42181099999", "FM-15", instant):
                continue
            t, td = [read_temperature(row.get(key, "+9999,9")) for key in ("TMP", "DEW")]
            if t is not None and td is not None and td <= t:
                matches.add((t, td, float(row["LATITUDE"]), float(row["LONGITUDE"])))
        if len(matches) != 1:
            continue
        t, td, y, x = matches.pop()
        with netcdf_file(str(D / f"{date}-{cycle:02}-{lead:03}.nc"), mmap=False) as nc:
            v = nc.variables
            def at_airport(key):
                a = v[key]
                layer = int(np.flatnonzero(v[a.dimensions[1]][:] == 2).item())
                return interp(a[0, layer], v["latitude"][:], v["longitude"][:], y, x)
            pairs.append(dict(date=date, valid=instant, t=at_airport(fields[0])-273.15-t,
                              rh=at_airport(fields[1])-100*sat(td)/sat(t)))
    return pairs


if __name__ == "__main__":
    selected = json.loads((D / "results.json").read_text())["selected"]
    with cf.ThreadPoolExecutor(3) as pool:
        df = pd.DataFrame([p for batch in pool.map(check, [(d,h) for d,h in selected.items() if h is not None]) for p in batch])
    commit_json(C / "airport.json", dict(n=len(df), dates=int(df.date.nunique()),
                bias=df[["t","rh"]].mean().to_dict(), mae=df[["t","rh"]].abs().mean().to_dict(),
                pairs=df.to_dict("records")))
