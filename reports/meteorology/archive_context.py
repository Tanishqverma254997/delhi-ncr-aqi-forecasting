"""Low-volume, secondary archive and distribution evidence. No forecast payloads."""
from census import C, session, commit_json, dt, ET, hashlib, cf
import re

def snapshot(key, url, params, extract):
    path = C / (key + ".json")
    if path.exists():
        return
    response = session().get(url, params=params, timeout=50)
    response.raise_for_status()
    commit_json(path, dict(url=response.url, bytes=len(response.content),
                sha256=hashlib.sha256(response.content).hexdigest(), data=extract(response)))

def inspect_year(year):
    snapshot(f"gdex-year-{year}", f"https://tds.gdex.ucar.edu/thredds/catalog/files/g/d084001/{year}/catalog.xml", {},
             lambda r: sorted({x.attrib["name"] for x in ET.fromstring(r.content).iter()
                               if re.fullmatch(r"\d{8}", x.attrib.get("name",""))}))
    snapshot(f"google-year-{year}", "https://storage.googleapis.com/storage/v1/b/global-forecast-system/o",
             dict(prefix=f"gfs.{year}", maxResults=1, fields="items(name,timeCreated,updated),nextPageToken"),
             lambda r: r.json())
    if year > 2020:
        return
    for month in (1,4,7,10):
        day = dt.date(year, month, 15)
        snapshot(f"nco-{day}", "https://mesonet.agron.iastate.edu/cgi-bin/afos/retrieve.py",
                 dict(sdate=f"{day}T00:00Z", edate=f"{day}T16:31Z", fmt="text",
                      pil="ADMSDM,ADMNFD", center="KWNO", limit=100),
                 lambda r: r.text)

if __name__ == "__main__":
    with cf.ThreadPoolExecutor(2) as pool:
        list(pool.map(inspect_year, range(2016,2026)))
    snapshot("gdex-bulk-template","https://gdex.ucar.edu/api/control_file_template/d084001",{},
             lambda r:r.json())
