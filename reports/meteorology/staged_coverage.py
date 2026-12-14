"""Count joins to verified targets by target date, station ID and UTC interval start."""
import json
from pathlib import Path
import csv
import hashlib
import pandas as pd

D=Path("data/experimental")
REPORT=Path("reports/meteorology")
STAGING=D/"weather_census_v1/operational-staging"

def report(selection=None, *, write=True):
    census=REPORT/"CENSUS_DATES.csv"
    assert hashlib.sha256(census.read_bytes()).hexdigest()==json.loads((REPORT/"CENSUS_RESULTS.json").read_text())["csv_sha256"]
    with census.open() as f:
        evidence={r["issue_date"]:r for r in csv.DictReader(f) if r["full_pm_06"] in ("L","S","G","N")}
    if selection is not None:
        evidence={d:r for d,r in evidence.items() if d in selection}
    records=[json.loads(p.read_text()) for p in sorted(STAGING.glob("*/receipt.json"))
             if selection is None or p.parent.name in selection]
    coverage={}
    valid_dates=set()
    unavailable=set()
    for r in records:
        d=r["issue_date"]
        assert r["archive"]==evidence[d]["full_pm_06"] and d not in valid_dates
        valid_dates.add(d)
        for name,h in r["files"].items():
            assert hashlib.sha256((STAGING/d/name).read_bytes()).hexdigest()==h
        from_py=pd.read_parquet(STAGING/d/"hourly.parquet")
        required=["TMP_L103_2","R_H_L103_2","U_GRD_L103_10","V_GRD_L103_10","HPBL_L1","PRES_L1","TMP_L100_925","TMP_L100_850","HGT_L100_925","HGT_L100_850","precip_mm"]
        pm=from_py[from_py.window.eq("pm") & from_py.point.str.startswith("site_")]
        assert not pm.duplicated(["point","start_utc"]).any()
        assert len(pm)==24*r["sites"]
        missing=pm.loc[pm[required].isna().any(axis=1),["point","start_utc"]]
        unavailable.update(missing.itertuples(index=False,name=None))
        target=(pd.Timestamp(d)+pd.Timedelta(days=1)).date().isoformat()
        coverage[target]=dict(issue=d,archive=r["archive"],evidence_sha256=evidence[d]["metadata_sha256"],
                              hourly_pm_pairs={k:0 for k in ("one_quarter","three_quarters","four_quarters")})
    verified=set()
    if coverage:
        labels=pd.read_parquet(D/"bulletin_aqi_v1/delhi_daily.parquet",
                               columns=["date_ist","verification_status","national_aqi"],
                               filters=[("date_ist","in",list(coverage))])
        verified=set(labels.loc[labels.verification_status.eq("national_verified")&labels.national_aqi.notna(),"date_ist"].astype(str))
    sites={r["id"] for r in json.loads((REPORT/"STATION_GRID_POINTS.json").read_text())["stations"]}
    for target,c in coverage.items():c["national_verified"]=target in verified
    for year in sorted({int(d[:4]) for d in coverage}):
        for path in (D/"observations_v2/hourly").glob(f"*_{year}.parquet"):
            sid=path.stem.rsplit("_",1)[0]
            if sid not in sites:continue
            df=pd.read_parquet(path,columns=["pm25","pm25_n","start_utc","station_id"])
            assert df.station_id.eq(sid).all() and not df.start_utc.duplicated().any()
            local=df.start_utc.dt.tz_convert("Asia/Kolkata")
            mask=df.pm25.notna() & local.dt.minute.eq(0) & local.dt.second.eq(0)
            if unavailable:
                mask &= ~pd.MultiIndex.from_frame(df[["station_id","start_utc"]]).isin(unavailable)
            dates=local.dt.strftime("%Y-%m-%d")
            for day,g in df[mask & dates.isin(coverage)].groupby(dates):
                for n,k in ((1,"one_quarter"),(3,"three_quarters"),(4,"four_quarters")):
                    coverage[day]["hourly_pm_pairs"][k]+=int(g.pm25_n.ge(n).sum())
    result=dict(eligible=len(evidence),staged=len(records),station_window_rows=sum(r["rows"] for r in records),
                native_missing=sum(sum(r["missing_cells"].values()) for r in records),
                national_overlap=sum(c["national_verified"] for c in coverage.values()),
                hourly_overlap={k:sum(c["hourly_pm_pairs"][k] for c in coverage.values())
                                for k in ("one_quarter","three_quarters","four_quarters")},targets=coverage)
    if write:
        path=D/"weather_census_v1/staged-coverage.json";tmp=path.with_suffix(".part")
        tmp.write_text(json.dumps(result,indent=2));tmp.replace(path)
        print({k:v for k,v in result.items() if k!="targets"})
    return result

if __name__=="__main__":report()
