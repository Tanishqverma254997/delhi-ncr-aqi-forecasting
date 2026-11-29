"""Pin the dated PDF hashes and compare recoverable embedded document versions."""

import hashlib, json, re
from collections import Counter
from pathlib import Path
from bulletins import D, P, ROOT, inspect


def dump(path, obj):
    path.write_text(
        json.dumps(obj, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def main():
    reviewed = {
        d: r
        for year in range(2016, 2026)
        for d, r in json.loads((D / f"revisions-{year}.json").read_text()).items()
    }
    pilot = json.loads((ROOT / "reports/phase2b/pilot-evidence.json").read_text())
    records = {}
    versions = {}
    mentions = {}
    for day, r in sorted(reviewed.items()):
        check = json.loads((D / "pdf_checks" / (day + ".json")).read_text())
        if r["sha256"] != check["sha256"]:
            raise ValueError("document changed")
        records[day] = dict(
            document_sha256=r["sha256"],
            extraction_status=check["status"],
            source_page=check["rows"][0][0] if len(check["rows"]) == 1 else None,
        )
        if day in ("2018-02-24", "2018-10-02", "2023-01-08", "2023-11-15"):
            records[day].update(
                final_status="national_verified_visual",
                source_page={
                    "2018-02-24": 1,
                    "2018-10-02": 2,
                    "2023-01-08": 5,
                    "2023-11-15": 4,
                }[day],
            )
        if r["revision_mentions"]:
            mentions[day] = r["revision_mentions"]
        if not r["incremental_pdf"]:
            continue
        b = (ROOT / check["source_file"]).read_bytes()
        ends = list(re.finditer(rb"%%EOF", b))
        if len(ends) < 2:
            raise ValueError("unreadable prior PDF revision " + day)
        history = []
        for end in ends[:-1]:
            old = b[: end.end()] + b"\n"
            prior = inspect(old, day, check["candidate"])
            same = all(
                prior[k] == check[k]
                for k in ("extracted_dates", "cutoff_16_ist", "past_24h", "status")
            ) and [list(r)[:3] for r in prior["rows"]] == [r[:3] for r in check["rows"]]
            history.append(dict(prefix_bytes=end.end(), same_delhi_outcome=same))
            if not same:
                raise ValueError("changed embedded bulletin outcome " + day)
        versions[day] = history
    if len(records) != 3638:
        raise ValueError("incomplete document version audit")
    for g in pilot["gap_decisions"]:
        records[g["date"]] = {
            "final_status": g["status"],
            "national_document_sha256": g["hash"]
            if g["regional_aqi"] is None
            else None,
            "regional_document_sha256": g["hash"]
            if g["regional_aqi"] is not None
            else None,
        }
    dest = ROOT / "historical/manifests/document-index.json"
    dump(
        dest,
        dict(
            national_url_template="https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_YYYYMMDD.pdf",
            revision_mentions=mentions,
            embedded_versions=versions,
            calendar=records,
        ),
    )
    print("Embedded versions", versions, "revision wording", mentions)


if __name__ == "__main__":
    main()
