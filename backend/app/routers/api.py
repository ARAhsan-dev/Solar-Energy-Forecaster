"""All HTTP endpoints, mounted under ``/api``."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from .. import __version__, weather
from ..ml_model import fit_user_model
from ..performance import analyze_performance
from ..pv_model import daily_summary
from ..savings import estimate_savings, reference_year
from ..schemas import (
    ForecastDay,
    ForecastRequest,
    ForecastResponse,
    GeocodeResult,
    HealthResponse,
    ModelInfo,
    PerformanceResponse,
    SavingsRequest,
    SavingsResponse,
)
from ..services import SAMPLE_GENERATION_FILE, SAMPLE_UPLOAD_FILE, get_model, get_sample_model, history_daily, registry
from .common import parse_system_field, read_generation_upload

router = APIRouter(prefix="/api")


def _icon(cloud_cover: float, precipitation: float) -> str:
    if precipitation >= 2.0:
        return "rain"
    if cloud_cover < 20:
        return "sunny"
    if cloud_cover < 50:
        return "partly_cloudy"
    if cloud_cover < 80:
        return "cloudy"
    return "overcast"


@router.get("/health", response_model=HealthResponse, tags=["meta"])
def health() -> HealthResponse:
    """Liveness check (also used by Render's health check)."""
    return HealthResponse(status="ok", version=__version__, models_loaded=len(registry))


@router.get("/geocode", response_model=list[GeocodeResult], tags=["meta"])
def geocode(q: str = Query(..., min_length=2, max_length=100, description="City or place name")) -> list[GeocodeResult]:
    """Search for a city (Open-Meteo geocoding)."""
    return weather.geocode(q)


@router.get("/sample/upload-csv", tags=["meta"], response_class=FileResponse)
def sample_upload_csv() -> FileResponse:
    """Download the sample generation CSV used for the performance-check demo."""
    return FileResponse(SAMPLE_UPLOAD_FILE, media_type="text/csv", filename="sample_upload.csv")


@router.get("/sample/history-csv", tags=["meta"], response_class=FileResponse)
def sample_history_csv() -> FileResponse:
    """Download the full 2-year synthetic history (for the "train on your data" demo)."""
    return FileResponse(SAMPLE_GENERATION_FILE, media_type="text/csv", filename="sample_generation_lahore_4kwp.csv")


@router.post("/forecast", response_model=ForecastResponse, tags=["forecast"])
def forecast(request: ForecastRequest) -> ForecastResponse:
    """7-day daily kWh forecast: ML median with a p10–p90 band, plus the pvlib baseline."""
    system = request.system
    model = get_model(request.model_id)
    hourly = weather.fetch_forecast(system.latitude, system.longitude, days=7)
    tz = hourly.attrs.get("timezone", "UTC")
    daily = daily_summary(hourly, system)
    preds = model.predict(daily, system.capacity_kwp)
    days = [
        ForecastDay(
            date=date,
            predicted_kwh=round(float(preds.at[date, "p50"]), 2),
            lower_kwh=round(float(preds.at[date, "p10"]), 2),
            upper_kwh=round(float(preds.at[date, "p90"]), 2),
            physics_kwh=round(float(row["physics_kwh"]), 2),
            ghi_kwh_m2=round(float(row["ghi_kwh_m2"]), 2),
            cloud_cover_pct=round(float(row["cloud_cover_pct"]), 0),
            temp_max_c=round(float(row["temp_max_c"]), 1),
            temp_min_c=round(float(row["temp_min_c"]), 1),
            precipitation_mm=round(float(row["precipitation_mm"]), 1),
            icon=_icon(float(row["cloud_cover_pct"]), float(row["precipitation_mm"])),  # type: ignore[arg-type]
        )
        for date, row in daily.iterrows()
    ]
    return ForecastResponse(
        system=system,
        model_id=model.model_id,
        timezone=tz,
        generated_at=dt.datetime.now(dt.timezone.utc),
        days=days,
        total_kwh=round(sum(d.predicted_kwh for d in days), 1),
    )


@router.get("/model/{model_id}", response_model=ModelInfo, tags=["model"])
def model_info(model_id: str) -> ModelInfo:
    """Metrics, feature importance and test-set predictions of a model (``sample`` by default)."""
    return get_model(model_id).info


@router.post("/model/train", response_model=ModelInfo, tags=["model"])
async def train(
    file: UploadFile = File(..., description="CSV with columns date,kwh"),
    system: str | None = Form(None, description="JSON-encoded SystemConfig"),
) -> ModelInfo:
    """Retrain (≥ 90 days) or calibrate (14–89 days) the model on the user's own history."""
    config = parse_system_field(system)
    parsed = await read_generation_upload(file)
    daily = history_daily(config, parsed.start, parsed.end).join(parsed.frame, how="inner")
    model = fit_user_model(get_sample_model(), daily, config)
    if parsed.warnings:
        model.info.notes = parsed.warnings + model.info.notes
    registry.add(model)
    return model.info


@router.post("/performance", response_model=PerformanceResponse, tags=["performance"])
async def performance(
    file: UploadFile = File(..., description="CSV with columns date,kwh"),
    system: str | None = Form(None, description="JSON-encoded SystemConfig"),
    threshold_pct: float = Form(80.0, ge=10, le=100, description="Flag days below this % of expected"),
    model_id: str = Form("sample"),
) -> PerformanceResponse:
    """Compare uploaded generation with weather-based expectations and flag underperformance."""
    config = parse_system_field(system)
    parsed = await read_generation_upload(file)
    daily = history_daily(config, parsed.start, parsed.end)
    result = analyze_performance(parsed.frame, daily, get_model(model_id), config, threshold_pct)
    result.warnings = parsed.warnings + result.warnings
    return result


@router.post("/savings", response_model=SavingsResponse, tags=["savings"])
def savings(request: SavingsRequest) -> SavingsResponse:
    """Monthly generation and PKR savings for a typical (last complete) year."""
    system = request.system
    year = reference_year()
    daily = history_daily(system, dt.date(year, 1, 1), dt.date(year, 12, 31))
    return estimate_savings(request, daily, get_model(request.model_id), year)
