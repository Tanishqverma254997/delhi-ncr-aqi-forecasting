"""Save CPCB's independent date-search response for the misdated 1 April PDF."""

import re
import hashlib
from audit_cache import read_json, commit_json
from obtain_history import D, session


def main():
    out = D / "2016-04-01-archive-lookup.json"
    if out.exists():
        print(read_json(out))
        return
    s = session()
    landing = s.get("https://cpcb.gov.in/AQI_Bulletin.php", timeout=35)
    landing.raise_for_status()
    token = re.search(r'name="anticsrf"\s+value="([^"]+)"', landing.text).group(1)
    response = s.post(
        "https://cpcb.gov.in/pdf.php",
        data={"search": "01-Apr-2016", "anticsrf": token, "btnSearch": "Search"},
        headers={"Referer": landing.url},
        timeout=45,
    )
    response.raise_for_status()
    is_pdf = response.content.startswith(b"%PDF")
    result = dict(
        url=response.url,
        http_status=response.status_code,
        sha256=hashlib.sha256(response.content).hexdigest(),
        is_pdf=is_pdf,
    )
    path = D / ("2016-04-01-form." + ("pdf" if is_pdf else "html"))
    path.write_bytes(response.content)
    commit_json(out, result)
    print(result)


if __name__ == "__main__":
    main()
