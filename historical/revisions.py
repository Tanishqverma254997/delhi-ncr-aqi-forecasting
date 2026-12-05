"""Check accessible document versions for revision wording and incremental PDF updates."""

import hashlib, json, re
from pathlib import Path
import pypdfium2 as pdfium
from bulletins import D, ROOT, flatten

MARK = re.compile(
    r"\b(?:revised|corrigendum|supersed(?:es|ed)|corrected bulletin|amended bulletin)\b",
    re.I,
)


def run():
    for year in range(2016, 2026):
        out = D / f"revisions-{year}.json"
        if out.exists():
            continue
        result = {}
        for f in sorted((D / "pdf_checks").glob(f"{year}-*.json")):
            rec = json.loads(f.read_text())
            b = (ROOT / rec["source_file"]).read_bytes()
            if hashlib.sha256(b).hexdigest() != rec["sha256"]:
                raise ValueError("source version changed")
            hits = []
            with pdfium.PdfDocument(b) as doc:
                for n in range(len(doc)):
                    p = doc[n]
                    t = p.get_textpage()
                    try:
                        line = flatten(t.get_text_bounded())
                        hits.extend(
                            [n + 1, line[max(0, m.start() - 50) : m.end() + 55]]
                            for m in MARK.finditer(line)
                        )
                    finally:
                        t.close()
                        p.close()
            result[f.stem] = dict(
                sha256=rec["sha256"],
                revision_mentions=hits,
                incremental_pdf=bool(re.search(rb"/Prev\s+\d+", b)),
            )
        if len(result) != len(
            [
                k
                for k in json.loads((D / "candidates.json").read_text())
                if k.startswith(str(year))
            ]
        ):
            raise ValueError("missing dated checks")
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, sort_keys=True))
        tmp.replace(out)
        print(
            year,
            "marked",
            sum(bool(r["revision_mentions"]) for r in result.values()),
            flush=True,
        )


if __name__ == "__main__":
    run()
