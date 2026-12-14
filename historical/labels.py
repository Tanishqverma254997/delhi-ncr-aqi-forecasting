"""Publish a daily calendar of document-backed outcomes, explicit absences and regional fallbacks."""

import pandas as pd
from audit_cache import candidates, commit_json, read_json
from station_sources import D, P, PILOT, INV, ROOT
from phase2.common import ZONE, digest
from phase2.build import parquet
from release import checked, publish, BASE

# Values transcribed from rendered original rows. Bind decisions to these exact bytes.
VISUAL = {
    "2018-02-24": (
        "d5f38277ca6472cd19bfd026413afe8333b058d9010fc6a254ba2c7d0ef60b7a",
        1,
        300,
        "Very Poor",
        16,
        "Numeric value and printed category disagree at the 300 boundary. Numeric label checked visually.",
    ),
    "2018-10-02": (
        "71ec8a25d737d1e51c20b9c24984288bc6abec7037850a76e13de8489f501baf",
        2,
        200,
        "Moderate",
        26,
        "Category recovered from rendered cell.",
    ),
    "2023-01-08": (
        "f4c6ab8a6fd2e2fb8b2005a9f9f5301c20e0bf44d65b9ea65cf6ef2b5499a76d",
        5,
        371,
        "Very Poor",
        38,
        "AQI recovered from rendered cell.",
    ),
    "2023-11-15": (
        "94fdc17142b6c83ad7a4fd8e9073b2b738fc4578adf9de77eb570d0081700938",
        4,
        398,
        "Very Poor",
        35,
        "Rendered row reads Very Poor 398, 35/40 stations; the PDF text layer displays Severe without the number.",
    ),
}
NATIONAL = "https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_"


def row(day, candidate, check=None, gap=None):
    url = NATIONAL + day.replace("-", "") + ".pdf"
    r = dict(
        date_ist=day,
        national_aqi=None,
        published_category=None,
        regional_aqi=None,
        regional_url=None,
        regional_sha256=None,
        compiled_candidate=candidate,
        document_sha256=None,
        national_lookup_url=url,
        document_page=None,
        checked_stations=None,
        revision_marker=None,
        review_note=None,
        verification_status=None,
    )
    if gap:
        r["verification_status"] = gap["status"]
        if gap.get("regional_aqi") is not None:
            r.update(
                regional_aqi=gap["regional_aqi"],
                regional_url="https://cpcb.gov.in/uploads/AQM/AQ-NCR-01012025.pdf",
                regional_sha256=gap["hash"],
            )
        else:
            r["document_sha256"] = gap.get("hash")
        return r
    if not check:
        raise ValueError("candidate document unaccounted for " + day)
    if check["date"] != day or check["candidate"] != candidate or check["url"] != url:
        raise ValueError("document key mismatch")
    h = check["sha256"]
    r.update(
        document_sha256=h,
        revision_marker=check["revision_marker"],
        verification_status=check["status"],
    )
    valid_clock = (
        set(check["extracted_dates"]) == {day}
        and check["past_24h"]
        and check["cutoff_16_ist"]
    )
    if day in VISUAL:
        expected, page, aqi, cat, n, note = VISUAL[day]
        if (
            expected != h
            or candidate != aqi
            or not valid_clock
            or check["revision_marker"]
        ):
            raise ValueError("changed visual evidence")
        r.update(
            national_aqi=aqi,
            published_category=cat,
            document_page=page,
            checked_stations=n,
            review_note=note,
            verification_status="national_verified_visual",
        )
    elif check["status"] == "national_verified":
        if not valid_clock or check["revision_marker"] or len(check["rows"]) != 1:
            raise ValueError("invalid reviewed row")
        page, cat, aqi, _ = check["rows"][0]
        if aqi != candidate or not 0 <= aqi <= 500:
            raise ValueError("value mismatch")
        r.update(national_aqi=aqi, published_category=cat, document_page=page)
    elif day == "2016-04-01":
        r["review_note"] = (
            "The linked file is byte-identical to 31 March and prints that earlier date."
        )
    return r


def main():
    c = candidates()
    gaps = {g["date"]: g for g in PILOT["gap_decisions"]}
    checks = {}
    paths = {}
    for p in sorted((D / "pdf_checks").glob("*.json")):
        v = read_json(p)
        if v["parser_version"] != "national-v1.3":
            raise ValueError("incomplete extraction")
        checked(ROOT / v["source_file"], v["sha256"])
        checks[p.stem] = v
        paths[p.name] = digest(p)
    if set(checks) != set(c) or set(c) & set(gaps):
        raise ValueError("incomplete candidate verification")
    if checks["2016-04-01"]["sha256"] != checks["2016-03-31"]["sha256"]:
        raise ValueError("dated document has changed")
    for g in gaps.values():
        if g["file"]:
            checked(P / g["file"], g["hash"])
    days = pd.date_range("2016-01-01", "2025-12-31", freq="D", tz=ZONE)
    data = [
        row(
            t.date().isoformat(),
            c.get(str(t.date())),
            checks.get(str(t.date())),
            gaps.get(str(t.date())),
        )
        for t in days
    ]
    df = pd.DataFrame(data)
    if len(df) != 3653 or not df.date_ist.is_unique:
        raise ValueError("incomplete historical calendar")
    for k in [
        "national_aqi",
        "compiled_candidate",
        "regional_aqi",
        "document_page",
        "checked_stations",
    ]:
        df[k] = df[k].astype("Int64")
    df["window_end_ist"] = days + pd.Timedelta(hours=16)
    df["window_start_ist"] = df.window_end_ist - pd.Timedelta(days=1)
    df["available_at_utc"] = pd.Series(
        pd.NaT, index=df.index, dtype="datetime64[ns, UTC]"
    )
    version = "bulletin_aqi_v1"
    stage = BASE / ("." + version + ".staging")
    stage.mkdir(exist_ok=True)
    f = stage / "delhi_daily.parquet"
    parquet(df, f)
    m = dict(
        version=version,
        source_compilation_sha256=INV["bulletin_parquet_sha256"],
        pilot_evidence_sha256=digest(ROOT / "reports/phase2b/pilot-evidence.json"),
        document_check_sha256=paths,
        rows=len(df),
        verified=int(df.national_aqi.count()),
        files={f.name: digest(f)},
    )
    publish(stage, BASE / version, m)
    # On an identical replay, remove only the single newly written staging file.
    if f.exists():
        f.unlink()
        stage.rmdir()
    print("Published or reproduced", m["verified"], "national outcomes", flush=True)


if __name__ == "__main__":
    main()
