import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dates, sites, example } from "../portfolio/fixtures.mjs";

test("demonstration cases are historical and each site has 24 finite values", () => {
  assert.equal(new Set(dates.map(day => day.target)).size, dates.length);
  assert.equal(new Set(sites.map(site => site.id)).size, sites.length);
  for (const day of dates) {
    assert.equal(Date.parse(day.target) - Date.parse(day.issue), 86400000);
    assert(day.target < "2026-01-01");
    for (const value of [day.forecast, day.observed]) assert(value >= 0 && value <= 500);
    for (const site of sites) {
      assert.match(site.label, /illustrative/);
      const { hourly } = example(day.target, site.id);
      assert.equal(hourly.length, 24);
      hourly.forEach((row, hour) => {
        assert.equal(row.hour, hour);
        for (const value of [row.forecast, row.observed]) assert(Number.isFinite(value) && value >= 0);
      });
    }
  }
  assert.notDeepEqual(example(dates[0].target, sites[0].id), example(dates[1].target, sites[0].id));
  assert.notDeepEqual(example(dates[0].target, sites[0].id), example(dates[0].target, sites[1].id));
  assert.throws(() => example("2026-12-18", "central"), RangeError);
});

test("aggregate metrics use the original frozen evaluation and the fixture is labelled", () => {
  const base = new URL("../", import.meta.url);
  const html = readFileSync(new URL("portfolio/index.html", base), "utf8");
  const csv = readFileSync(new URL("phase8/historical_results/metrics.csv", base), "utf8");
  assert.match(html, /Synthetic examples/);
  assert.match(html, /connect-src 'none'/);
  const rows = csv.trim().split(/\r?\n/).slice(1).map(line => line.split(",")).filter(
    row => row[2] === "point" && row[3] === "overall" && row[4] === "all",
  );
  assert.equal(rows.length, 4);
  for (const row of rows) {
    const label = { daily_aqi: "Delhi AQI (points)", hourly_pm25: "Hourly PM₂.₅ (µg/m³)" }[row[0]];
    assert(html.includes(`<th scope="row">${label}</th><td>${row[1]} h</td><td>${Number(row[10]).toFixed(2)}</td><td>${Number(row[11]).toFixed(2)}</td>`));
  }
})
