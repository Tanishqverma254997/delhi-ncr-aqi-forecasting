"""Optional isolated Chromium test. All requests intercepted in process, no server."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).with_name("site")
SNAPSHOT = SITE.parents[1] / "data/phase14a/2026-12-16/forecast.v2.json"
EXPECTED = json.loads(SNAPSHOT.read_bytes())


def serve(route):
    url = route.request.url
    if url == "https://trial.invalid/forecasts/2026-12-16.json":
        route.fulfill(path=SNAPSHOT, content_type="application/json")
    elif url.startswith("https://trial.invalid/") and url.split("/")[-1] in {
        "index.html",
        "style.css",
        "app.mjs",
        "time.mjs",
    }:
        path = SITE / url.split("/")[-1]
        route.fulfill(
            path=path,
            content_type={".mjs": "text/javascript", ".html": "text/html", ".css": "text/css"}[
                path.suffix
            ],
        )
    else:
        route.fulfill(status=404, body="")


with sync_playwright() as engine:
    browser = engine.chromium.launch(channel="chrome", args=["--disable-background-networking"])
    page = browser.new_page(timezone_id="America/Los_Angeles", viewport={"width": 360, "height": 800})
    page.route("**/*", serve)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.set_fixed_time("2026-12-15T16:29:59Z")
    page.goto("https://trial.invalid/index.html")
    page.wait_for_selector("article")
    assert page.locator("section:visible").count() == 0
    for stamp, label, count in [
        ("2026-12-15T16:30:00Z", "Tomorrow", 2),
        ("2026-12-15T18:30:00Z", "Today", 1),
        ("2026-12-16T16:30:00Z", "Today", 2),
    ]:
        page.clock.set_fixed_time(stamp)
        page.evaluate("window.dispatchEvent(new Event('pageshow'))")
        page.wait_for_selector("section:visible")
        assert page.locator("article").count() == count
        card = page.locator("article:has(section:visible)")
        assert label in card.locator("h2").inner_text()
        assert card.locator("strong").inner_text() == f"{EXPECTED['aqi']['value']:.2f}"
        assert card.locator("option").count() == 25
        (selected,) = card.locator("select").select_option(index=1)
        assert card.locator("li").count() == 24
        for i, value in enumerate(EXPECTED["pm25"]["stations"][selected]):
            assert card.locator("li").nth(i).inner_text().split() == [f"{i:02}:00", f"{value:.2f}"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.clock.set_fixed_time("2026-12-16T18:30:00Z")
    page.evaluate("window.dispatchEvent(new Event('pageshow'))")
    assert page.locator("section:visible").count() == 0 and not errors, errors
    browser.close()
    print("Private issue verified across two IST midnights in a Pacific time browser")
