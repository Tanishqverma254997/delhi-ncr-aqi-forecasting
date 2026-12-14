"""Freeze a raw-only sampling plan, cache CPCB reports, then verify station-year clocks."""

import argparse
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO

import requests

from phase2.common import (
    EVIDENCE,
    POLICY,
    POLICY_PATH,
    ZONE,
    digest,
    local_start,
    np,
    pd,
    raw_year,
    save_json,
    source,
)

RULE = POLICY["verification"]
URL = "https://airquality.cpcb.gov.in/cpcb-common-report/api/excel/export"


def plan():
    groups = []
    hashes = {}
    for year in POLICY["years"]:
        hashes[str(year)] = digest(source(year))
        frame = raw_year(year, small=True)
        for sid, g in frame.groupby("station_id"):
            samples = (
                g.loc[g.pm25.ge(0)].drop_duplicates("source_timestamp").source_timestamp
            )
            counts = (
                samples.dt.tz_localize(None).dt.normalize().value_counts().sort_index()
            )
            days = counts[counts >= RULE["minimum_raw_quarters_per_sample_day"]].index
            picks = []
            if len(days) >= 2:
                picks = [
                    str(days[int(np.ceil(q * (len(days) - 1) - 0.5))].date())
                    for q in (0.25, 0.75)
                ]
            groups.append(
                {
                    "year": year,
                    "station_id": sid,
                    "station": str(g.station.iloc[0]),
                    "days": picks,
                }
            )
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / "plan.json"
    record = {"policy": digest(POLICY_PATH), "raw": hashes, "groups": groups}
    if path.exists():
        import json

        if json.loads(path.read_text()) != record:
            raise ValueError("Existing evidence plan differs. Start a new version.")
    save_json(path, record)


def report_rows(content, name):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(BytesIO(content)) as book:
        strings = [
            "".join(x.itertext())
            for x in ET.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(ns + "row"):
        record = {}
        for cell in row.iter(ns + "c"):
            key = cell.get("r").rstrip("0123456789")
            value = cell.findtext(ns + "v", "")
            record[key] = strings[int(value)] if cell.get("t") == "s" else value
        rows.append(record)
    if not any(r.get("A") == "Station" and r.get("C") == name for r in rows):
        raise ValueError("Unmatched station header")
    if not any(
        r.get("A") == "From Date" and r.get("B") == "To Date" and r.get("C") == "PM2.5"
        for r in rows
    ):
        raise ValueError("Unmatched pollutant or time headers")
    frame = pd.DataFrame(rows)
    start = pd.to_datetime(frame.A, format="%d-%m-%Y %H:%M", errors="coerce")
    end = pd.to_datetime(frame.B, format="%d-%m-%Y %H:%M", errors="coerce")
    ok = start.notna()
    if (
        not ((end[ok] - start[ok]) == pd.Timedelta(minutes=15)).all()
        or start[ok].duplicated().any()
    ):
        raise ValueError("Invalid reference time intervals")
    return pd.Series(
        pd.to_numeric(frame.loc[ok, "C"], errors="coerce").to_numpy(),
        index=pd.DatetimeIndex(start[ok]).tz_localize(ZONE),
    )


def report_path(g, day):
    return EVIDENCE / f"{g['station_id']}_{day}.xlsx"


def fetch(item):
    g, day = item
    path = report_path(g, day)
    if path.exists():
        return
    end = pd.Timestamp(day) + pd.Timedelta(days=1)
    now = datetime.now()
    call = "get-real-time-report-excel"
    body = {
        "reportDate": now.strftime("%d-%m-%Y"),
        "reportTime": now.strftime("%H:%M:%S"),
        "stationId": g["station_id"],
        "state": "Delhi",
        "city": "Delhi",
        "station": g["station"],
        "parameters": "PM25",
        "columns": "from_time,to_time,PM25",
        "avgPeriod": "15M",
        "fromDate": f"{day} 00:00:00",
        "toDate": str(end),
        "callid": call,
        "templateId": call,
        "callIdArguments": "stationId,fromDate,toDate,avgPeriod,parameters",
    }
    for attempt in range(3):
        try:
            response = requests.post(URL, json=body, timeout=25)
            response.raise_for_status()
            report_rows(response.content, g["station"])
            tmp = path.with_suffix(".part")
            tmp.write_bytes(response.content)
            tmp.replace(path)
            return
        except (
            requests.RequestException,
            ValueError,
            zipfile.BadZipFile,
            KeyError,
        ) as exc:
            if attempt == 2:
                print(path.name, type(exc).__name__, flush=True)
            else:
                time.sleep(attempt + 1)


def compare(raw, ref):
    ref = ref.where(ref.ge(0))
    panel = pd.DataFrame({"reference": ref})
    metrics = {}
    for key in POLICY["offset_candidates_minutes_to_IST_start"]:
        candidate = pd.Series(raw.to_numpy(), index=local_start(raw.index, key))
        panel[key] = candidate.reindex(ref.index)
        metrics[key] = {"paired": int(panel[[key, "reference"]].dropna().shape[0])}
    common = panel.dropna()
    for key, metric in metrics.items():
        d = (common[key] - common.reference).abs()
        metric.update(
            n=len(d),
            agree=float((d <= RULE["quarter_absolute_tolerance_ug_m3"]).mean())
            if len(d)
            else 0,
            mae=float(d.mean()) if len(d) else None,
        )
    order = sorted(metrics, key=lambda k: -metrics[k]["agree"])
    best = metrics[order[0]]
    passed = (
        len(common) >= RULE["minimum_common_quarters"]
        and common.reference.nunique() >= RULE["minimum_distinct_reference_values"]
        and best["agree"] >= RULE["minimum_agreement_fraction"]
        and best["mae"] <= RULE["maximum_mae_ug_m3"]
        and best["agree"] - metrics[order[1]]["agree"]
        >= RULE["minimum_advantage_over_runner_up"]
    )
    pair = panel[["reference", order[0]]].resample("h")
    means = pair.mean().loc[pair.count().eq(4).all(axis=1)]
    delta = (means.iloc[:, 0] - means.iloc[:, 1]).abs()
    return {
        "metrics": metrics,
        "reference_valid": int(ref.notna().sum()),
        "reference_hours": len(delta),
        "hourly_matches": int((delta <= RULE["hour_absolute_tolerance_ug_m3"]).sum()),
        "winner": order[0],
        "passed": bool(passed),
    }


def verify(record):
    import json

    decisions = []
    for year in POLICY["years"]:
        if digest(source(year)) != record["raw"][str(year)]:
            raise ValueError("Raw snapshot differs from the sampling plan")
        df = raw_year(year, small=True)
        for g in [x for x in record["groups"] if x["year"] == year]:
            raw = (
                df.loc[df.station_id == g["station_id"]]
                .set_index("source_timestamp")
                .pm25
            )
            raw = raw.loc[~raw.index.duplicated(keep=False)].where(lambda x: x.ge(0))
            results = []
            for day in g["days"]:
                path = report_path(g, day)
                if path.exists():
                    ref = report_rows(path.read_bytes(), g["station"])
                    if not all(ref.index.strftime("%Y-%m-%d") == day):
                        raise ValueError("CPCB returned a different date")
                    results.append(
                        dict(day=day, sha256=digest(path), **compare(raw, ref))
                    )
            mapping = None
            if len(results) == 2:
                selection, holdout = results
                if (
                    selection["passed"]
                    and holdout["passed"]
                    and selection["winner"] == holdout["winner"]
                    and holdout["reference_hours"]
                    >= RULE["minimum_complete_confirmation_hours"]
                    and holdout["hourly_matches"] / holdout["reference_hours"]
                    >= RULE["minimum_hour_agreement_fraction"]
                ):
                    mapping = selection["winner"]
            decisions.append(dict(**g, mapping=mapping, samples=results))
    result = {"policy": record["policy"], "raw": record["raw"], "groups": decisions}
    frozen = POLICY_PATH.parent / "manifests/verification.json"
    if frozen.exists() and result != json.loads(frozen.read_text()):
        raise ValueError(
            "Reference snapshot differs from the versioned evidence. Use a new version."
        )
    save_json(EVIDENCE / "verification.json", result)


if __name__ == "__main__":
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["plan", "fetch", "verify"])
    step = parser.parse_args().step
    if step == "plan":
        plan()
    else:
        record = json.loads((EVIDENCE / "plan.json").read_text())
        if record["policy"] != digest(POLICY_PATH):
            raise ValueError("Predeclared policy changed")
        if step == "fetch":
            with ThreadPoolExecutor(4) as pool:
                list(
                    pool.map(
                        fetch, [(g, day) for g in record["groups"] for day in g["days"]]
                    )
                )
        else:
            verify(record)
