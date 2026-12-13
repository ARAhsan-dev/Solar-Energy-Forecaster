"""Application settings, loaded from environment variables (or a ``.env`` file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with an env var of the same name."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Comma-separated list of allowed CORS origins for the frontend.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Open-Meteo endpoints (free, no API key required).
    open_meteo_forecast_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_archive_url: str = "https://archive-api.open-meteo.com/v1/archive"
    open_meteo_geocoding_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    http_timeout_seconds: float = 20.0

    # On-disk cache for weather API responses.
    cache_dir: Path = BACKEND_DIR / ".cache"
    forecast_cache_ttl_seconds: int = 60 * 60  # forecasts change hourly
    archive_cache_ttl_seconds: int = 60 * 60 * 24 * 30  # history barely changes
    geocode_cache_ttl_seconds: int = 60 * 60 * 24 * 30

    # Upload limits.
    max_upload_bytes: int = 2 * 1024 * 1024
    max_upload_rows: int = 3700

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
