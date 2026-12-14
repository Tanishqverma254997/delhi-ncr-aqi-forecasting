"""Verify original dated national bulletins. One checkpoint per immutable document hash."""

import re, json, hashlib, sys, unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
import pypdfium2 as pdfium
import pandas as pd

ROOT = Path.cwd()
D = ROOT / "data/experimental/historical_evidence"
P = ROOT / "data/experimental/phase2b_evidence"
POL = "national-v1.3"
CATEGORY = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]


def flatten(t):
    return " ".join(unicodedata.normalize("NFKC", t).replace("\u200b", "").split())


def inspect(p, day, candidate):
    with pdfium.PdfDocument(p) as doc:
        pages = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                tp = page.get_textpage()
                try:
                    pages.append(flatten(tp.get_text_bounded()))
                finally:
                    tp.close()
            finally:
                page.close()
            # Most later documents have many pages after Delhi. Read the whole
            # document so a duplicate or corrected Delhi row cannot pass.
    header = pages[0][:600]
    dates = re.findall(r"\b([A-Za-z]{3,9})\s+(\d{1,2})\s*,?\s*(20\d{2})\b", header)
    matches = []
    for month, d, y in dates:
        try:
            matches.append(
                datetime.strptime(f"{month[:3]} {d} {y}", "%b %d %Y").date().isoformat()
            )
        except ValueError:
            continue
    window = bool(re.search(r"past\s+24\s*(?:hours|hrs)", header, re.I))
    cutoff = bool(
        re.search(
            r"(?:@|at|as on)\s*0?4(?:[:.]00)?\s*p\.?\s*m\.?\b|(?:@|at)\s*16:00\b",
            header,
            re.I,
        )
    )
    rows = []
    for i, t in enumerate(pages):
        for m in re.finditer(
            r"(?<![\w-])Delhi\s+(Very\s+Poor|Good|Satisfactory|Moderate|Poor|Severe)\s+(\d{1,3})(?!\d)",
            t,
            re.I,
        ):
            rows.append(
                (
                    i + 1,
                    m[1].title(),
                    int(m[2]),
                    t[max(0, m.start() - 12) : m.end() + 42],
                )
            )
    rec = dict(
        extracted_dates=matches,
        cutoff_16_ist=cutoff,
        past_24h=window,
        rows=rows,
        header=header[:138],
        pages=len(pages),
        revision_marker=bool(
            re.search(r"\brevis(?:ed|ion)\b|corrigendum", header, re.I)
        ),
    )
    if rec["revision_marker"]:
        status = "review_revision"
    elif day not in matches or len(set(matches)) != 1:
        status = "review_date"
    elif not window or not cutoff:
        status = "review_reference_window"
    elif len(rows) != 1:
        status = "review_city_row"
    else:
        page, cat, aqi, _ = rows[0]
        expected = next(
            (
                c
                for high, c in zip((50, 100, 200, 300, 400, 500), CATEGORY)
                if aqi <= high
            ),
            None,
        )
        if expected != cat or (candidate is not None and aqi != candidate):
            status = "review_category_or_compilation_disagreement"
        else:
            status = "national_verified"
    rec["status"] = status
    return rec


def run():
    pilot = json.loads((ROOT / "reports/phase2b/pilot-evidence.json").read_text())
    gaps = {r["date"]: r for r in pilot["gap_decisions"]}
    labels = json.loads((D / "candidates.json").read_text())

    dest = D / "pdf_checks"
    dest.mkdir(exist_ok=True)
    for f in sorted(list((D / "pdf").glob("*.pdf")) + list(P.glob("????-??-??.pdf"))):
        day = f.stem
        if day in gaps:
            continue
        out = dest / (day + ".json")
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        if out.exists():
            prior = json.loads(out.read_text())
            if prior.get("sha256") != h:
                raise ValueError("document revision requires separate review: " + day)
            if prior.get("parser_version") == POL:
                continue
        cand = labels.get(day)
        try:
            r = inspect(f, day, cand)
        except Exception as e:
            r = {"status": "review_pdf", "error": str(e)[:220]}
        r.update(
            parser_version=POL,
            date=day,
            candidate=cand,
            sha256=h,
            source_file=f.relative_to(ROOT).as_posix(),
            url="https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_"
            + day.replace("-", "")
            + ".pdf",
        )
        temp = out.with_suffix(".tmp")
        temp.write_text(json.dumps(r, sort_keys=True), encoding="utf-8")
        temp.replace(out)


if __name__ == "__main__":
    run()
