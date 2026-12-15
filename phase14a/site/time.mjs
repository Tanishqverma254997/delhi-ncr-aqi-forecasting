// IST has a fixed offset and no daylight saving. The browser's local zone is irrelevant.
const day = 86400000, hour = 3600000, offset = 5.5 * hour;
const date = ms => new Date(ms + offset).toISOString().slice(0, 10);
const midnight = d => Date.parse(d + "T00:00:00+05:30");
export function targets(now) {
  const today = date(now);
  return now >= midnight(today) + 22 * hour ? [today, date(now + day)] : [today];
}

export function valid(doc, target, now) {
  const t = midnight(target);
  const number = n => Number.isFinite(n) && n >= 0;
  const hash = s => typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
  const time = (s, expected) => typeof s === "string" && s.endsWith("+05:30") && Date.parse(s) === expected;
  const pm = doc?.pm25, aqi = doc?.aqi;
  if (doc && typeof doc === "object" &&
      ["generated_at","scheduled_issue_at","published_at"].some(k => k in doc)) {
    const generated = Date.parse(doc.generated_at);
    if (doc.scheduled_issue_at !== doc.issue || doc.published_at !== null ||
        typeof doc.generated_at !== "string" || !doc.generated_at.endsWith("+05:30") ||
        !(generated >= t - 2 * hour && generated <= now && generated < t)) return false;
  }
  if (!targets(now).includes(target) || doc?.schema !== "delhi-forecast/2" ||
      doc.target !== target || doc.experimental !== true || doc.timezone !== "Asia/Kolkata" ||
      doc.delay_hours !== 3 || !hash(doc.source_sha256) || !hash(doc.model_sha256) ||
      !time(doc.issue, t - 2 * hour) || !time(doc.expires, t + day) ||
      !time(aqi?.start, t - 8 * hour) || !time(aqi?.end, t + 16 * hour) ||
      !number(aqi?.value) || aqi.value > 500 || !time(pm?.start, t) ||
      pm.unit !== "µg/m³" || pm.step_hours !== 1 || !pm.stations || !pm.names) return false;
  const sites = Object.keys(pm.stations);
  return doc.trained_stations === 39 && sites.length > 0 && sites.length <= 39 &&
    sites.every(id => /^site_\d+$/.test(id) && typeof pm.names[id] === "string" &&
      pm.names[id].trim() && Array.isArray(pm.stations[id]) &&
      pm.stations[id].length === 24 && pm.stations[id].every(number));
}
