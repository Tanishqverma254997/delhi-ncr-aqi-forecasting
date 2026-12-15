import { targets, valid } from "./time.mjs";
const days = document.querySelector("#days");
const panels = new Map();
function render(now = Date.now()) {
  const dates = targets(now);
  for (const [date, el] of panels) {
    if (!dates.includes(date)) { el.remove(); panels.delete(date); }
  }
  if (!panels.size) days.replaceChildren();
  for (const [index, date] of dates.entries()) {
    if (!panels.has(date)) {
      const el = document.querySelector("#panel").content.firstElementChild.cloneNode(true);
      days.append(el);
      panels.set(date, el);
      el.querySelector(".status").textContent = "No verified forecast available yet.";
    }
    panels.get(date).querySelector("h2").textContent = (index ? "Tomorrow" : "Today") + " · " + date;
  }
}
async function load(date, el) {
  if (el.dataset.ready || el.dataset.loading) return;
  el.dataset.loading = "1";
  try {
    const response = await fetch("./forecasts/" + date + ".json", {
      cache:"no-store", signal:AbortSignal.timeout(10000)
    });
    if (!response.ok) return;
    const doc = await response.json();
    if (!valid(doc, date, Date.now()) || panels.get(date) !== el) return;
    const {stations, names} = doc.pm25;
    const ids = Object.keys(stations).sort((a,b) => names[a].localeCompare(names[b]));
    const generated = doc.generated_at ? doc.generated_at.slice(11,19) : "time unknown";
    el.querySelector(".status").textContent = "Scheduled " + doc.issue.slice(0,10) +
      " at 22:00 · Generated " + generated + " · " + ids.length + " of 39 stations";
    el.querySelector("strong").textContent = doc.aqi.value.toFixed(2);
    el.querySelector(".window").textContent = "24-hour window ending at 16:00 on " + date;
    const select = el.querySelector("select");
    for (const id of ids) select.add(new Option(names[id],id));
    select.onchange = () => {
      const cells = stations[select.value].map((value, i) => {
        const item = document.createElement("li"), hour = document.createElement("small");
        hour.textContent = String(i).padStart(2,"0") + ":00";
        item.append(hour,value.toFixed(2));
        return item;
      });
      el.querySelector("ol").replaceChildren(...cells);
    };
    select.onchange();
    el.querySelector("section").hidden = false;
    el.dataset.ready = "1";
  } catch { /* Keep the unavailable state. Never reuse another date. */ }
  finally { delete el.dataset.loading; }
}
function refresh() {
  render();
  for (const [date, el] of panels) load(date, el);
}
setInterval(refresh,60000);
function boundary() {
  refresh();
  setTimeout(boundary,3600000 - ((Date.now() + 1800000) % 3600000) + 10);
}
boundary();
document.addEventListener("visibilitychange",refresh);
window.addEventListener("pageshow",refresh);
