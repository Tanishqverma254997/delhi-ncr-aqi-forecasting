import test from "node:test";
import assert from "node:assert/strict";
import {targets, valid} from "./site/time.mjs";

const d = "2026-12-16";
const now = t => Date.parse(t + "+05:30");
const doc = {
  schema:"delhi-forecast/2", experimental:true, target:d, timezone:"Asia/Kolkata",
  model_sha256:"a".repeat(64), source_sha256:"b".repeat(64), trained_stations:39,
  issue:"2026-12-15T22:00:00+05:30", expires:"2026-12-17T00:00:00+05:30", delay_hours:3,
  aqi:{value:1, start:"2026-12-15T16:00:00+05:30", end:"2026-12-16T16:00:00+05:30"},
  pm25:{start:"2026-12-16T00:00:00+05:30", unit:"µg/m³", step_hours:1,
    names:{site_301:"Test"}, stations:{site_301:Array(24).fill(1)}}
};

test("IST issue, rollover, full target day, simultaneous dates and end", () => {
  assert(!valid(doc,d,now("2026-12-15T21:59:59")));
  assert.deepEqual(targets(now("2026-12-15T22:00:00")),["2026-12-15",d]);
  for (const t of ["2026-12-15T22:00:00","2026-12-16T00:00:00","2026-12-16T16:01:00","2026-12-16T23:59:59"])
    assert(valid(doc,d,now(t)));
  assert.deepEqual(targets(now("2026-12-16T00:00:00")),[d]);
  assert.deepEqual(targets(now("2026-12-31T22:00:00")),["2026-12-31","2027-01-01"]);
  assert(!valid(doc,d,now("2026-12-17T00:00:00")));
});
test("no stale, malformed or partial substitutes", () => {
  for (const delta of [{schema:"delhi-forecast/1"},{target:"2026-12-15"},{pm25:null},
      {aqi:{...doc.aqi,value:501}},{expires:"2026-12-18T00:00:00+05:30"},
      {pm25:{...doc.pm25,stations:{site_301:[1]}}},{issue:"2026-12-15T21:59:59+05:30"}])
    assert(!valid({...doc,...delta},d,now("2026-12-16T04:00:00")));
});
test("scheduled time cannot stand in for generation or publication", () => {
  const timed = {...doc, scheduled_issue_at:doc.issue, generated_at:"2026-12-15T22:01:12+05:30", published_at:null};
  assert(valid(timed,d,now("2026-12-15T22:02:00")));
  assert(!valid(timed,d,now("2026-12-15T22:01:00")));
  for (const delta of [{scheduled_issue_at:null}, {generated_at:null}, {published_at:doc.issue},
      {generated_at:"2026-12-15T21:59:59+05:30"}, {generated_at:doc.pm25.start}])
    assert(!valid({...timed,...delta},d,now("2026-12-16T01:00:00")));
});
