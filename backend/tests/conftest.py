"""Shared fixtures. Tests never touch the network: weather calls are faked or served
from the bundled Lahore dataset."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib
import pytest
from fastapi.testclient import TestClient

from app import weather
from app.config import get_settings
from app.schemas import SystemConfig

LAHORE = SystemConfig()


def make_clear_sky_weather(
    start: str = "2025-06-01", days: int = 7, lat: float = LAHORE.latitude, lon: float = LAHORE.longitude,
    tz: str = "Asia/Karachi", cloud_cover: float = 5.0,
) -> pd.DataFrame:
    """Synthetic hourly weather (Ineichen clear sky) in the same shape as :mod:`app.weather` returns."""
    index = pd.date_range(start, periods=24 * days, freq="h", tz=tz)
    location = pvlib.location.Location(lat, lon, tz=tz)
    clear = location.get_clearsky(index - pd.Timedelta(minutes=30), model="ineichen")
    clear.index = index
    frame = pd.DataFrame(
        {
            "ghi": clear["ghi"].to_numpy(),
            "dni": clear["dni"].to_numpy(),
            "dhi": clear["dhi"].to_numpy(),
            "direct": (clear["ghi"] - clear["dhi"]).to_numpy(),
            "temp_air": 30 + 6 * np.sin(np.linspace(0, 2 * np.pi * days, len(index))),
            "cloud_cover": cloud_cover,
            "wind_speed": 2.0,
            "precipitation": 0.0,
        },
        index=index,
    )
    frame.attrs["timezone"] = tz
    return frame


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the weather cache at a temp dir so tests never read a developer's cache."""
    monkeypatch.setattr(get_settings(), "cache_dir", tmp_path / "cache")
    return tmp_path / "cache"


@pytest.fixture
def fake_forecast(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the forecast API with 7 synthetic clear-sky days starting today."""
    today = dt.date.today().isoformat()
    monkeypatch.setattr(weather, "fetch_forecast", lambda lat, lon, days=7: make_clear_sky_weather(today, days))


@pytest.fixture(scope="session")
def client() -> TestClient:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def sample_upload_bytes() -> bytes:
    return (Path(__file__).resolve().parent.parent / "data" / "sample_upload.csv").read_bytes()
