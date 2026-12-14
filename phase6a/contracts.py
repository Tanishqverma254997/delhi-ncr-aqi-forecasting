"""Serving requests, artifact metadata and the two forecast clocks."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr,
    field_validator, model_validator,
)

from phase4.design import DAILY, HOURLY

IST = ZoneInfo("Asia/Kolkata")
HOUR = timedelta(hours=1)
Product = Literal["daily_aqi", "hourly_pm25"]
Family = Literal["ridge", "xgboost", "weighted_xgboost"]
ForecastFamily = Literal["ridge", "xgboost", "weighted_xgboost", "synthetic_fixture"]
Policy = Literal["point_threshold", "classifier_threshold", "dedicated_regression"]
FeatureValue = StrictInt | StrictFloat | StrictStr | None
VERSION_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$"
UNITS = {DAILY: "AQI points", HOURLY: "µg/m³"}


class ForecastError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


class ForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: Literal["historical_replay", "demonstration", "live"]
    target_date: date
    warning_policy: Policy | None = None
    features: dict[str, FeatureValue] | None = Field(
        default=None, max_length=128,
        description="Synthetic feature values for demonstration mode.",
    )

    @field_validator("target_date", mode="before")
    @classmethod
    def iso_date(cls, value):
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Use an ISO date in YYYY-MM-DD format")
        return value

    @model_validator(mode="after")
    def validate_source(self):
        if (self.mode == "demonstration") != (self.features is not None):
            raise ValueError("Provide features only in demonstration mode")
        return self


class HourlyRequest(ForecastRequest):
    station_id: str = Field(pattern=r"^site_[0-9]+$", max_length=32)


class WarningResult(BaseModel):
    policy: Policy
    severe: bool
    threshold: float
    comparison: Literal[">", ">="]
    score: float


class ForecastValue(BaseModel):
    start_ist: AwareDatetime
    end_ist: AwareDatetime
    lead_hours: int
    value: float
    missing_features: list[str]
    warning: WarningResult


class ForecastResponse(BaseModel):
    product: Product
    mode: Literal["historical_replay", "demonstration"]
    input_source: Literal["phase3a_archive", "caller_supplied_synthetic", "frozen_weather_archive"]
    model_version: str
    model_family: ForecastFamily
    feature_schema: str
    target_date: date
    station_id: str | None
    issue_time_utc: AwareDatetime
    assumed_station_delay_hours: int
    unit: str
    observation_cutoff_utc: AwareDatetime | None = None
    latest_observation_utc: AwareDatetime | None = None
    warning_limitation: str | None = None
    forecasts: list[ForecastValue]


@dataclass(frozen=True)
class Schedule:
    issue: datetime
    starts: tuple[datetime, ...]
    ends: tuple[datetime, ...]


def schedule_for(product: Product, target: date) -> Schedule:
    midnight = datetime.combine(target, time(0), IST)
    issue = (midnight - 2 * HOUR).astimezone(timezone.utc)
    if product == DAILY:
        return Schedule(issue, (midnight - 8 * HOUR,), (midnight + 16 * HOUR,))
    starts = tuple(midnight + lead * HOUR for lead in range(24))
    return Schedule(issue, starts, tuple(start + HOUR for start in starts))


class ArtifactRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Feature(ArtifactRecord):
    name: str
    kind: Literal["number", "integer", "text"]
    categories: list[StrictInt | StrictStr] | None = None


class TrainingReceipt(ArtifactRecord):
    quarter: Literal[1, 2, 3, 4]
    first_validation_issue_utc: AwareDatetime
    first_validation_start: AwareDatetime
    last_train_end: AwareDatetime
    last_train_available: AwareDatetime
    training_issues: int = Field(gt=0)
    purged_issues: int = Field(ge=0)
    training_labels: int = Field(gt=0)
    validation_issues: int = Field(gt=0)
    validation_rows: int = Field(gt=0)


class ModelSchema(ArtifactRecord):
    format_version: Literal[1]
    version: str = Field(pattern=VERSION_PATTERN)
    product: Product
    feature_schema: str
    features: list[Feature] = Field(min_length=1)
    signal_features: list[str] = Field(min_length=1)
    station_delay_hours: Literal[3, 6]
    station_ids: list[str]

    @model_validator(mode="after")
    def validate_features(self):
        names = {feature.name for feature in self.features}
        if len(names) != len(self.features) or not set(self.signal_features) <= names:
            raise ValueError("Invalid feature schema")
        if self.product == HOURLY and not {"station_id", "lead_hours"} <= names:
            raise ValueError("Hourly schemas require station_id and lead_hours")
        return self


class DemoManifest(ModelSchema):
    family: Literal["synthetic_fixture"] = "synthetic_fixture"
    source: Literal["handwritten_synthetic_fixture"] = "handwritten_synthetic_fixture"

    @property
    def replay_dates(self):
        # Demo requests use the same bounded 2024 calendar as the example artifacts.
        return date(2024, 10, 1), date(2025, 1, 1)


class Manifest(ModelSchema):
    family: Family
    release_manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    release_product_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    estimator_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    training: TrainingReceipt
    created_at_utc: AwareDatetime
    versions: dict[str, str]
    regression_config: dict
    classifier_config: dict | None

    @property
    def replay_dates(self):
        month = 3 * self.training.quarter - 2
        start = date(2024, month, 1)
        stop = date(2025, 1, 1) if month == 10 else date(2024, month + 3, 1)
        return start, stop

    @model_validator(mode="after")
    def validate_training(self):
        first = schedule_for(self.product, self.replay_dates[0])
        delay = 24 if self.product == DAILY else self.station_delay_hours
        fit = self.training
        if (fit.first_validation_issue_utc != first.issue
                or fit.first_validation_start != first.starts[0]
                or fit.last_train_end > first.starts[0]
                or fit.last_train_available != fit.last_train_end + delay * HOUR
                or fit.last_train_available > first.issue):
            raise ValueError("Invalid training cutoff")
        return self
