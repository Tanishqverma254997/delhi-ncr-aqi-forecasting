// Original illustrative values. This file contains no measured or model-generated data.
export const sites = Object.freeze([
  { id: "central", label: "Central Delhi · illustrative" },
  { id: "east", label: "East Delhi · illustrative" },
  { id: "west", label: "West Delhi · illustrative" },
]);

export const dates = Object.freeze([
  { target: "2025-01-15", issue: "2025-01-14", forecast: 278, observed: 294 },
  { target: "2025-07-15", issue: "2025-07-14", forecast: 81, observed: 75 },
]);

export function example(target, site) {
  const day = dates.find(item => item.target === target);
  const index = sites.findIndex(item => item.id === site);
  if (!day || index < 0) throw new RangeError("Unknown demonstration selection");
  const winter = target === dates[0].target;
  const hourly = Array.from({ length: 24 }, (_, hour) => {
    const rush = 0.54 * Math.cos((hour - 7) / 3) + 0.46 * Math.cos((hour - 21) / 2.5);
    const forecast = Math.round((winter ? 149 : 39) + index * (winter ? 13 : 4) + rush * (winter ? 41 : 12));
    const observed = forecast + Math.round(Math.sin(hour / 1.7 + index) * (winter ? 24 : 8)) + (winter ? 8 : -3);
    return { hour, forecast, observed };
  });
  return { day, hourly };
}
