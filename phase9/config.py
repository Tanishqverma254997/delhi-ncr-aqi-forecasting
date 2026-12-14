"""Frozen Phase 8A model definitions, feature groups, and Phase 9 bounds."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import json

from phase3a.sources import read_json
from phase4.design import DAILY, HOURLY

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
MANIFEST_PATH = REPO_ROOT / "phase8/frozen_models.json"
FREEZE_SHA_PATH = REPO_ROOT / "phase8/freeze.sha256"
HISTORICAL_DIR = REPO_ROOT / "phase8/historical_results"
STATIONS_PATH = REPO_ROOT / "phase3a/stations.json"
RESULTS_DIR = ROOT / "results"
TABLES_DIR = RESULTS_DIR / "tables"
FIGURES_DIR = RESULTS_DIR / "figures"

SEED = 42
PRIMARY_DELAY_HOURS = 3
SENSITIVITY_DELAY_HOURS = 6
N_THREADS = 2

DEFAULT_SAMPLE_LIMITS = {DAILY: 366, HOURLY: 4000}
SMOKE_SAMPLE_LIMITS = {DAILY: 64, HOURLY: 200}

GROUP_LABELS = {
    "pollution_history": "Pollution history",
    "meteorological": "Meteorological",
    "calendar": "Calendar & clock",
    "station_related": "Station & network",
}
GROUP_ORDER = ("pollution_history", "meteorological", "calendar", "station_related")

POLLUTION_HISTORY_FEATURES = frozenset({
    "aqi_lag_2d",
    "aqi_lag_7d",
    "pm25_at_cutoff",
    "pm25_lag_24h",
    "pm25_lag_168h",
    "pm25_mean_24h",
    "pm25_min_24h",
    "pm25_max_24h",
    "pm25_std_24h",
    "pm25_mean_168h",
    "pm25_trend_6h_per_hour",
    "pm25_valid_hours_24h",
    "pm25_valid_hours_168h",
    "pm25_pm10_ratio_at_cutoff",
    "pm10_mean_24h",
    "no2_mean_24h",
    "so2_mean_24h",
    "nh3_mean_24h",
    "co_mean_24h",
    "ozone_mean_24h",
    "pm25_age_hours",
})

CALENDAR_FEATURES = frozenset({
    "bulletin_day_of_week",
    "bulletin_season",
    "bulletin_days_from_diwali",
    "public_holiday_hours",
    "diwali_hours",
    "diwali_evening_hours",
    "rush_am_hours",
    "rush_pm_hours",
    "day_of_week",
    "season",
    "public_holiday",
    "days_from_diwali",
    "diwali_evening",
    "rush_am",
    "rush_pm",
    "lead_hours",
})

STATION_FEATURES = frozenset({
    "network_pm25_station_count_at_cutoff",
    "station_id",
    "latitude",
    "longitude",
})

PRODUCT_UNITS = {DAILY: "AQI points", HOURLY: "ug/m3"}


@dataclass(frozen=True)
class FrozenModelSpec:
    """Configuration for one frozen Phase 8A model."""

    model_key: str
    product: str
    slot: str
    display_name: str
    short_name: str
    family: str
    feature_set: str
    features: tuple[str, ...]
    params: dict
    severe_weight: float
    threshold: float
    prediction_bounds: tuple[float | None, float | None]


MODEL_METADATA = (
    ("daily_point", DAILY, "point", "Daily AQI Point (Optuna Weather XGBoost, Trial 11)", "Daily Point XGBoost"),
    ("daily_warning", DAILY, "warning", "Daily AQI Warning (Weather Ridge)", "Daily Warning Ridge"),
    ("hourly_point", HOURLY, "point", "Hourly PM2.5 Point (Fixed Full-Weather XGBoost)", "Hourly Point XGBoost"),
    ("hourly_warning", HOURLY, "warning", "Hourly PM2.5 Warning (Weighted XGBoost, No Mixing)", "Hourly Warning XGBoost"),
)


def text_digest_lf(path: Path) -> str:
    """Compute SHA-256 of UTF-8 text normalized to LF line endings, matching phase8.evaluate."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def verify_phase8_freeze() -> dict:
    """Verify the Phase 8 freeze digest, frozen source hashes, and historical record integrity."""
    expected_manifest_sha = FREEZE_SHA_PATH.read_text(encoding="utf-8").strip()
    actual_manifest_sha = hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest()
    if actual_manifest_sha != expected_manifest_sha:
        raise ValueError(
            f"Phase 8 freeze manifest digest mismatch: expected {expected_manifest_sha}, got {actual_manifest_sha}"
        )
    frozen = read_json(MANIFEST_PATH)
    for rel_path, expected_sha in frozen["text_sha256_lf"].items():
        actual_sha = text_digest_lf(REPO_ROOT / rel_path)
        if actual_sha != expected_sha:
            raise ValueError(f"Frozen Phase 8 source changed: {rel_path}")
    hist_freeze = HISTORICAL_DIR / "freeze.sha256"
    if hist_freeze.exists() and hist_freeze.read_text(encoding="utf-8").strip() != expected_manifest_sha:
        raise ValueError("Phase 8 historical_results/freeze.sha256 differs from phase8/freeze.sha256")
    return frozen


def load_frozen_models(*, verify_freeze: bool = True) -> dict[str, FrozenModelSpec]:
    """Load the four frozen model configurations from phase8/frozen_models.json."""
    frozen = verify_phase8_freeze() if verify_freeze else read_json(MANIFEST_PATH)
    specs: dict[str, FrozenModelSpec] = {}
    for model_key, product, slot, display_name, short_name in MODEL_METADATA:
        prod_cfg = frozen["products"][product]
        raw_spec = prod_cfg["models"][slot]
        bounds = tuple(frozen["prediction_bounds"][product])
        specs[model_key] = FrozenModelSpec(
            model_key=model_key,
            product=product,
            slot=slot,
            display_name=display_name,
            short_name=short_name,
            family=raw_spec["family"],
            feature_set=raw_spec["feature_set"],
            features=tuple(raw_spec["features"]),
            params=dict(raw_spec["params"]),
            severe_weight=float(raw_spec["severe_weight"]),
            threshold=float(prod_cfg["threshold"]),
            prediction_bounds=(bounds[0], bounds[1]),
        )
    return specs


def classify_feature(feature: str) -> str:
    """Assign each predictor to a unique, mutually exclusive feature group."""
    if feature.startswith("wx_"):
        return "meteorological"
    if feature in POLLUTION_HISTORY_FEATURES:
        return "pollution_history"
    if feature in CALENDAR_FEATURES:
        return "calendar"
    if feature in STATION_FEATURES:
        return "station_related"
    raise ValueError(f"Unmapped feature in Phase 9 group taxonomy: {feature!r}")


def feature_group_map(features: tuple[str, ...] | list[str]) -> dict[str, str]:
    """Build an ordered feature -> group mapping and confirm completeness."""
    mapping = {feature: classify_feature(feature) for feature in features}
    if len(mapping) != len(features):
        raise ValueError("Duplicate feature names encountered")
    return mapping


def load_station_lookup() -> dict[str, str]:
    """Return station_id -> human-readable station label from the Phase 3A station snapshot."""
    if not STATIONS_PATH.exists():
        return {}
    data = json.loads(STATIONS_PATH.read_text(encoding="utf-8"))
    return {
        row["id"]: f"{row['name']} ({row['agency']})"
        for row in data.get("stations", [])
    }
