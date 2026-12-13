"""Glue between weather, physics and ML: shared helpers used by the API routers."""

from __future__ import annotations

import datetime as dt
import threading

import pandas as pd

from . import weather
from .config import DATA_DIR
from .ml_model import ForecastModel, ModelRegistry, train_model
from .pv_model import daily_summary
from .schemas import SystemConfig

SAMPLE_GENERATION_FILE = DATA_DIR / "sample_generation_lahore_4kwp.csv"
SAMPLE_UPLOAD_FILE = DATA_DIR / "sample_upload.csv"
MAX_HISTORY_DAYS = 3 * 366

registry = ModelRegistry()
_sample_lock = threading.Lock()


class ModelNotFoundError(KeyError):
    """Raised when a ``model_id`` is unknown (e.g. the server restarted)."""


def history_daily(system: SystemConfig, start: dt.date, end: dt.date) -> pd.DataFrame:
    """Observed daily weather features + physics kWh for ``system`` between two dates."""
    if (end - start).days + 1 > MAX_HISTORY_DAYS:
        raise ValueError(f"Date range too long: at most {MAX_HISTORY_DAYS} days per upload.")
    hourly = weather.fetch_history(system.latitude, system.longitude, start, end)
    if hourly.empty:
        raise ValueError("No weather data is available for the uploaded date range.")
    return daily_summary(hourly, system)


def load_sample_generation() -> pd.DataFrame:
    """The bundled synthetic generation history, indexed by date (``actual_kwh``)."""
    frame = pd.read_csv(SAMPLE_GENERATION_FILE, parse_dates=["date"])
    frame["date"] = frame["date"].dt.date
    return frame.set_index("date").rename(columns={"kwh": "actual_kwh"})


def get_sample_model() -> ForecastModel:
    """Return the model trained on the bundled sample dataset, training it on first use."""
    model = registry.get("sample")
    if model is not None:
        return model
    with _sample_lock:
        model = registry.get("sample")
        if model is None:
            system = SystemConfig()  # the sample data was generated with the defaults
            generation = load_sample_generation()
            hourly = weather.load_bundled_weather()
            daily = daily_summary(hourly, system).join(generation[["actual_kwh"]], how="inner")
            model = train_model(daily, system, source="sample", model_id="sample")
            registry.add(model)
    return model


def get_model(model_id: str) -> ForecastModel:
    """Look up a model by id (``"sample"`` is always available)."""
    if model_id == "sample":
        return get_sample_model()
    model = registry.get(model_id)
    if model is None:
        raise ModelNotFoundError(
            f"Model '{model_id}' was not found (the server may have restarted). "
            "Upload your history again or use the sample model."
        )
    return model
