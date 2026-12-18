import { dates, sites, example } from "./fixtures.mjs";

const date = document.querySelector("#date-picker");
const site = document.querySelector("#site-picker");
const canvas = document.querySelector("#trend");

for (const item of dates) date.add(new Option(item.target, item.target));
for (const item of sites) site.add(new Option(item.label, item.id));
date.disabled = site.disabled = false;

function draw(hourly) {
  const { width, height } = canvas.getBoundingClientRect();
  if (width < 1 || height < 1) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(ratio, ratio);
  const left = 37, right = width - 16, top = 15, bottom = height - 33;
  const max = Math.ceil(Math.max(...hourly.flatMap(row => [row.forecast, row.observed])) / 20) * 20;
  const x = hour => left + hour * (right - left) / 23;
  const y = value => bottom - value * (bottom - top) / max;
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#405e60";
  for (let i = 0; i <= 4; i++) {
    const value = max * i / 4;
    ctx.strokeStyle = "#cbdcd7";
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.stroke();
    ctx.fillText(String(value), 2, y(value) + 4);
  }
  ctx.textAlign = "center";
  for (const hour of [0, 6, 12, 18, 23]) ctx.fillText(String(hour).padStart(2,"0"), x(hour), bottom + 21);
  for (const [field,color,dash] of [["forecast","#00665e",[]],["observed","#a54422",[7,4]]]) {
    ctx.strokeStyle = color;
    ctx.setLineDash(dash);
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    hourly.forEach((row, i) => i ? ctx.lineTo(x(i), y(row[field])) : ctx.moveTo(x(i), y(row[field])));
    ctx.stroke();
  }
}

function render() {
  const {day, hourly} = example(date.value, site.value);
  document.querySelector("#timing").textContent =
    `Example target ${day.target} · Illustrative issue ${day.issue} 22:00 IST · No model generation time`;
  document.querySelector("#aqi-forecast").textContent = day.forecast;
  document.querySelector("#aqi-observed").textContent = day.observed;
  document.querySelector("#aqi-window").textContent = `24-hour window ending ${day.target} at 16:00 IST`;
  document.querySelector("#hour-values").replaceChildren(...hourly.map(row => {
    const tr = document.createElement("tr");
    for (const [i,value] of [`${String(row.hour).padStart(2,"0")}:00`,row.forecast,row.observed].entries()) {
      const cell = document.createElement(i === 0 ? "th" : "td");
      if (i === 0) cell.scope = "row";
      cell.textContent = value;
      tr.append(cell);
    }
    return tr;
  }));
  draw(hourly);
}
date.addEventListener("change", render);
site.addEventListener("change", render);
new ResizeObserver(() => draw(example(date.value, site.value).hourly)).observe(canvas);
render();
