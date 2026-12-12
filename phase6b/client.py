"""HTTP client and presentation data for the Phase 6A API."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DAILY = "daily_aqi"
HOURLY = "hourly_pm25"
ROUTES = {DAILY: "daily-aqi", HOURLY: "hourly-pm25"}
DEVELOPMENT_START = date(2024, 1, 1)
DEVELOPMENT_END = date(2024, 12, 31)
IST = ZoneInfo("Asia/Kolkata")

ERROR_GUIDANCE = {
    "replay_not_found": "The archive has no rows for this selection. Choose another station or date.",
    "station_not_found": "This station is outside the loaded model’s inventory. Choose another station.",
    "insufficient_features": "The available inputs are too sparse. Try another date or station.",
    "outside_replay_period": "Choose a date in the loaded model’s displayed replay window.",
    "policy_unavailable": "This artifact has no classifier. Try the point-threshold warning policy.",
    "replay_unavailable": "The backend could not load the matching Phase 3A feature archive.",
    "model_unavailable": "The backend has no usable artifact for this product. Check the Phase 6A configuration.",
    "live_unavailable": "A verified issue-time feed is required. Live forecasts are unavailable.",
    "invalid_request": "The backend rejected this request. Check the selection and the running API version.",
}


class ApiError(Exception):
    def __init__(self, message, request_id=None):
        super().__init__(message)
        self.request_id = request_id


@dataclass(frozen=True)
class ForecastRow:
    start: datetime
    end: datetime
    lead: int
    value: float
    severe: bool
    threshold: float
    warning_score: float
    missing: tuple[str, ...]


@dataclass(frozen=True)
class Forecast:
    rows: tuple[ForecastRow, ...]
    issue: datetime
    version: str
    family: str
    feature_schema: str
    policy: str
    delay: int
    unit: str
    source: str
    latest: datetime | None = None
    cutoff: datetime | None = None


def ist_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Expected a timezone-aware forecast time")
    return parsed.astimezone(IST)


def replay_window(model):
    """Intersect the advertised artifact window with the authorized targets for the schema."""
    if model.get("status") != "loaded":
        return None
    final = model.get("artifact", {}).get("feature_schema") == "frozen-weather-v1"
    year = 2025 if final else 2024
    try:
        first = max(date.fromisoformat(model["target_start_inclusive"]), date(year, 1, 1))
        last = min(date.fromisoformat(model["target_end_exclusive"]) - timedelta(days=1), date(year, 12, 31))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return (first, last) if first <= last else None


def synthetic_features(artifact, pm25, station=None):
    """Send a small, explicitly synthetic pollution snapshot in the advertised schema."""
    available = {item["name"] for item in artifact.get("features", [])}
    candidates = {
        "pm25_at_cutoff": pm25, "pm25_mean_24h": round(pm25 * 0.88, 2),
        "pm25_mean_168h": round(pm25 * 0.77, 2), "pm25_lag_24h": round(pm25 * 0.91, 2),
        "pm25_lag_168h": round(pm25 * 0.78, 2), "pm25_valid_hours_24h": 24,
        "pm25_valid_hours_168h": 168, "pm25_age_hours": artifact.get("station_delay_hours"),
    }
    if station:
        candidates.update(latitude=station.get("latitude"), longitude=station.get("longitude"))
    return {key: value for key, value in candidates.items() if key in available and value is not None}


class ApiClient:
    def __init__(self, base_url, timeout=6):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def fetch(self, path, body=None):
        data = json.dumps(body, allow_nan=False).encode() if body is not None else None
        parsed_url = urlsplit(self.base_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise ApiError("Set PHASE6B_API_URL to the HTTP address of the Phase 6A service.")
        request = Request(self.base_url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.load(response)
        except HTTPError as exc:
            try:
                payload = json.load(exc)
                message = ERROR_GUIDANCE.get(payload["error"]["code"], f"Forecast service returned HTTP {exc.code}.")
                request_id = payload.get("request_id")
            except (KeyError, ValueError, TypeError, AttributeError):
                message, request_id = f"Forecast service returned HTTP {exc.code}.", None
            raise ApiError(message, request_id) from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise ApiError("The forecast API could not be reached. Start Phase 6A and try again.") from exc
        except (UnicodeError, ValueError) as exc:
            raise ApiError("The forecast API returned an unreadable response.") from exc
        if not isinstance(payload, dict):
            raise ApiError("The forecast API returned an unexpected response.")
        return payload

    def models(self):
        payload = self.fetch("/models")
        if not isinstance(payload.get("models"), dict) or any(
                not isinstance(model, dict) for model in payload["models"].values()):
            raise ApiError("Model information is unavailable from the forecast API.")
        if any(not isinstance(model.get("artifact"), dict) or not model["artifact"].get("version")
               for model in payload["models"].values() if model.get("status") == "loaded"):
            raise ApiError("The forecast API returned incomplete model metadata.")
        return payload

    def forecast(self, product, mode, day, policy, station=None, features=None):
        final = policy == "dedicated_regression"
        if final and (mode != "historical_replay" or day.year != 2025):
            raise ApiError("Final replay requires 2025 archived inputs.")
        if not final and mode != "live" and not DEVELOPMENT_START <= day <= DEVELOPMENT_END:
            raise ApiError("Forecast replay and demonstrations are restricted to 2024 development dates.")
        body = {"mode": mode, "target_date": day.isoformat(), "warning_policy": policy}
        if station is not None:
            body["station_id"] = station
        if mode == "demonstration":
            body["features"] = features if features is not None else {}
        payload = self.fetch(f"/forecasts/{ROUTES[product]}", body)
        expected_source = {"demonstration": "caller_supplied_synthetic", "live": "verified_live"}
        try:
            source = payload["input_source"]
            if (payload["mode"] != mode or payload["target_date"] != day.isoformat()
                    or payload["product"] != product or payload["station_id"] != station
                    or not isinstance(source, str) or not source
                    or (mode in expected_source and source != expected_source[mode])
                    or (mode == "historical_replay" and source in expected_source.values())):
                raise ValueError("Forecast identity does not match request")
            if final and source != "frozen_weather_archive":
                raise ValueError("Wrong archive")
            rows = tuple(ForecastRow(
                start=ist_time(row["start_ist"]), end=ist_time(row["end_ist"]), lead=row["lead_hours"],
                value=float(row["value"]), severe=row["warning"]["severe"],
                threshold=float(row["warning"]["threshold"]), warning_score=float(row["warning"]["score"]),
                missing=tuple(row["missing_features"]),
            ) for row in payload["forecasts"])
            leads = [18] if product == DAILY else list(range(2, 26))
            if (list(row.lead for row in rows) != leads
                    or any(not isfinite(row.value) or row.start >= row.end for row in rows)
                    or any(point["warning"]["policy"] != policy for point in payload["forecasts"])):
                raise ValueError("Incomplete forecast or mismatched warning policy")
            if final:
                midnight = datetime.combine(day, datetime.min.time(), IST)
                issue = midnight - timedelta(hours=2)
                delay = payload["assumed_station_delay_hours"]
                cutoff = ist_time(payload["observation_cutoff_utc"])
                latest = payload.get("latest_observation_utc")
                if (delay not in (3, 6) or payload["feature_schema"] != "frozen-weather-v1"
                        or ist_time(payload["issue_time_utc"]) != issue
                        or cutoff != issue - timedelta(hours=delay) or (latest and ist_time(latest) > cutoff)):
                    raise ValueError("Invalid observation clock")
                for i, row in enumerate(rows):
                    daily = product == DAILY
                    start = midnight + timedelta(hours=-8 if daily else i)
                    if (row.start != start or row.end != start + timedelta(hours=24 if daily else 1)
                            or row.threshold != (400 if daily else 250) or not isfinite(row.warning_score)
                            or row.severe is not (row.warning_score > row.threshold)
                            or payload["forecasts"][i]["warning"]["comparison"] != ">"):
                        raise ValueError("Inconsistent final interval or warning")
            return Forecast(
                rows, ist_time(payload["issue_time_utc"]), payload["model_version"], payload["model_family"],
                payload["feature_schema"], policy, payload["assumed_station_delay_hours"], payload["unit"],
                source, ist_time(payload["latest_observation_utc"]) if payload.get("latest_observation_utc") else None,
                ist_time(payload["observation_cutoff_utc"]) if payload.get("observation_cutoff_utc") else None,
            )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ApiError("The API returned an incomplete or mismatched forecast. Refresh and try again.") from exc
