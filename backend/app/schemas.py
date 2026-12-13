"""Pydantic request/response schemas for the public API."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

# Lahore, Pakistan — the default location used throughout the app.
DEFAULT_LAT = 31.5204
DEFAULT_LON = 74.3587


class SystemConfig(BaseModel):
    """A rooftop PV system and its location."""

    location_name: str = Field("Lahore, Pakistan", max_length=120)
    latitude: float = Field(DEFAULT_LAT, ge=-90, le=90, description="Decimal degrees, north positive")
    longitude: float = Field(DEFAULT_LON, ge=-180, le=180, description="Decimal degrees, east positive")
    capacity_kwp: float = Field(4.0, gt=0, le=1000, description="DC nameplate capacity in kWp")
    tilt_deg: float = Field(20.0, ge=0, le=90, description="Panel tilt from horizontal")
    azimuth_deg: float = Field(
        180.0, ge=0, le=360, description="Panel azimuth, degrees clockwise from north (180 = south)"
    )
    losses_pct: float = Field(
        14.0, ge=0, le=50, description="DC system losses: soiling, wiring, mismatch, shading, ageing"
    )
    inverter_efficiency_pct: float = Field(96.0, ge=80, le=100, description="Nominal inverter efficiency")


# --------------------------------------------------------------------------- geocoding
class GeocodeResult(BaseModel):
    name: str
    country: str | None = None
    admin1: str | None = None
    latitude: float
    longitude: float
    timezone: str | None = None


# --------------------------------------------------------------------------- forecast
WeatherIcon = Literal["sunny", "partly_cloudy", "cloudy", "overcast", "rain"]


class ForecastDay(BaseModel):
    date: dt.date
    predicted_kwh: float = Field(description="ML median (p50) prediction")
    lower_kwh: float = Field(description="ML 10th percentile")
    upper_kwh: float = Field(description="ML 90th percentile")
    physics_kwh: float = Field(description="pvlib physics baseline")
    ghi_kwh_m2: float
    cloud_cover_pct: float
    temp_max_c: float
    temp_min_c: float
    precipitation_mm: float
    icon: WeatherIcon


class ForecastRequest(BaseModel):
    system: SystemConfig = Field(default_factory=SystemConfig)
    model_id: str = "sample"


class ForecastResponse(BaseModel):
    system: SystemConfig
    model_id: str
    timezone: str
    generated_at: dt.datetime
    days: list[ForecastDay]
    total_kwh: float


# --------------------------------------------------------------------------- model
class Metrics(BaseModel):
    mae: float
    rmse: float
    r2: float


class FeatureImportance(BaseModel):
    feature: str
    label: str
    importance: float = Field(description="Gini (impurity-based) importance, sums to 1")
    permutation: float = Field(description="Mean drop in test R² when the feature is shuffled")


class TestPoint(BaseModel):
    date: dt.date
    actual_kwh: float
    predicted_kwh: float
    physics_kwh: float


class ModelInfo(BaseModel):
    model_id: str
    source: Literal["sample", "user"]
    mode: Literal["trained", "calibrated"]
    trained_at: dt.datetime
    n_train: int
    n_test: int
    train_start: dt.date
    train_end: dt.date
    test_start: dt.date
    test_end: dt.date
    rows_dropped: int = Field(description="Days removed as likely outages before training")
    calibration_factor: float | None = None
    ml_metrics: Metrics
    physics_metrics: Metrics
    interval_coverage: float = Field(description="Share of test days inside the p10–p90 band")
    feature_importance: list[FeatureImportance]
    test_points: list[TestPoint]
    notes: list[str] = []


# --------------------------------------------------------------------------- performance
Severity = Literal["ok", "weather", "warning", "fault"]


class PerformanceDay(BaseModel):
    date: dt.date
    actual_kwh: float
    expected_kwh: float
    ml_expected_kwh: float
    performance_index: float = Field(description="actual / expected (physics with actual weather)")
    performance_ratio: float = Field(description="IEC-style PR: actual / (POA insolation × kWp)")
    cloud_cover_pct: float
    clearness_index: float
    flagged: bool
    severity: Severity
    reason: str | None = None


class PerformanceSummary(BaseModel):
    n_days: int
    n_flagged: int
    n_fault_like: int
    total_actual_kwh: float
    total_expected_kwh: float
    overall_index: float
    mean_performance_ratio: float
    threshold_pct: float
    verdict: str


class PerformanceResponse(BaseModel):
    system: SystemConfig
    summary: PerformanceSummary
    days: list[PerformanceDay]
    warnings: list[str] = []


# --------------------------------------------------------------------------- savings
class SavingsRequest(BaseModel):
    system: SystemConfig = Field(default_factory=SystemConfig)
    import_rate_pkr: float = Field(60.0, ge=0, le=1000, description="PKR per kWh bought from the grid")
    export_rate_pkr: float = Field(27.0, ge=0, le=1000, description="PKR per kWh exported (net-metering buyback)")
    self_consumption_pct: float = Field(50.0, ge=0, le=100, description="Share of generation used on-site")
    system_cost_pkr: float | None = Field(None, ge=0, description="Optional installed cost, for payback")
    model_id: str = "sample"


class SavingsMonth(BaseModel):
    month: int = Field(ge=1, le=12)
    label: str
    generation_kwh: float
    self_consumed_kwh: float
    exported_kwh: float
    savings_pkr: float


class SavingsResponse(BaseModel):
    system: SystemConfig
    weather_year: str = Field(description="Which historical weather the estimate is based on")
    months: list[SavingsMonth]
    annual_generation_kwh: float
    annual_savings_pkr: float
    specific_yield_kwh_per_kwp: float
    payback_years: float | None
    calibration_factor: float


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    models_loaded: int
