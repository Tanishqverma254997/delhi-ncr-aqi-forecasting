"""Build calendar-only predictors for both next-day Delhi products."""

import csv
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOLIDAYS = ROOT / "delhi_holidays.csv"
IST = timezone(timedelta(hours=5, minutes=30), "IST")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
FIRST = date(2023, 1, 1)
LAST = date(2025, 12, 31)
SEASONS = ("winter",) * 2 + ("pre_monsoon",) * 3 + ("monsoon",) * 4 + ("post_monsoon",) * 2 + ("winter",)
EXPOSURES = ("weekend", "public_holiday", "diwali", "diwali_evening", "rush_am", "rush_pm")


def load_holidays():
    holidays = {}
    diwali = {}
    with HOLIDAYS.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            day = date.fromisoformat(row["date"])
            # Date-only evidence enters the replay at the next local midnight.
            eligible = date.fromisoformat(row["document_date"]) + DAY
            if day in holidays or eligible > day or not row["source"].startswith("https://"):
                raise ValueError(f"Invalid holiday entry for {day}")
            holidays[day] = eligible
            if row["name"] == "Diwali":
                if day.year in diwali:
                    raise ValueError(f"Duplicate Diwali for {day.year}")
                diwali[day.year] = day
    if set(diwali) != {2023, 2024, 2025}:
        raise ValueError("Missing Diwali year")
    return holidays, diwali


def hour_features(start, issue, holidays, diwali):
    local = start.astimezone(IST)
    day = local.date()
    issue_day = issue.astimezone(IST).date()
    holiday = day in holidays and holidays[day] <= issue_day
    festival = diwali.get(day.year)
    relative = (day - festival).days if festival and holidays[festival] <= issue_day else None
    weekday = local.weekday()
    commute_day = weekday < 5 and not holiday
    return {
        "hour": local.hour,
        "day_of_week": weekday,
        "month": local.month,
        "season": SEASONS[local.month - 1],
        "saturday": int(weekday == 5),
        "sunday": int(weekday == 6),
        "weekend": int(weekday >= 5),
        "public_holiday": int(holiday) if FIRST <= day <= LAST else None,
        "diwali": int(relative == 0) if relative is not None else None,
        "days_from_diwali": relative,
        "diwali_evening": int(relative == 0 and local.hour >= 18) if relative is not None else None,
        "rush_am": int(commute_day and 8 <= local.hour < 11),
        "rush_pm": int(commute_day and 17 <= local.hour < 21),
    }


def target_features(target_date, holidays, diwali):
    """Return a daily bulletin row and 24 station-independent hourly rows."""
    if not FIRST <= target_date <= LAST:
        raise ValueError("Target date must be in 2023–2025")
    issue = datetime.combine(target_date - DAY, time(22), IST)
    midnight = datetime.combine(target_date, time(), IST)
    bulletin_end = midnight + 16 * HOUR
    bulletin_start = bulletin_end - DAY
    common = {"issue_time_utc": issue.astimezone(timezone.utc).isoformat()}
    hourly = []
    for hour in range(24):
        start = midnight + hour * HOUR
        hourly.append({
            **common,
            "interval_start_ist": start.isoformat(),
            "interval_end_ist": (start + HOUR).isoformat(),
            **hour_features(start, issue, holidays, diwali),
        })
    bulletin = {
        **common,
        "bulletin_date_ist": target_date.isoformat(),
        "window_start_ist": bulletin_start.isoformat(),
        "window_end_ist": bulletin_end.isoformat(),
        **{
            f"bulletin_{name}": hourly[0][name]
            for name in ("day_of_week", "month", "season", "saturday", "sunday", "days_from_diwali")
        },
    }
    window_hours = [
        hour_features(bulletin_start + hour * HOUR, issue, holidays, diwali)
        for hour in range(24)
    ]
    for feature in EXPOSURES:
        values = [row[feature] for row in window_hours]
        bulletin[f"{feature}_hours"] = None if None in values else sum(values)
    return bulletin, hourly


def write_release(output):
    holidays, diwali = load_holidays()
    daily_rows = []
    hourly_rows = []
    for day in range((LAST - FIRST).days + 1):
        daily, hours = target_features(FIRST + day * DAY, holidays, diwali)
        daily_rows.append(daily)
        hourly_rows.extend(hours)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"holiday_ledger_sha256": hashlib.sha256(HOLIDAYS.read_bytes()).hexdigest(), "files": {}}
    for name, rows in (("daily_aqi.csv", daily_rows), ("hourly_pm25.csv", hourly_rows)):
        path = output / name
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        manifest["files"][name] = {"rows": len(rows), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_release(ROOT / "data" / "calendar")
