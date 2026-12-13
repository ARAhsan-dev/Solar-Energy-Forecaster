"""Open-Meteo weather client with an on-disk response cache.

All functions return *hourly* weather as a :class:`pandas.DataFrame` indexed by a
timezone-aware ``DatetimeIndex`` in the location's local time, with columns:

========== ===================================================== =====
column     Open-Meteo variable                                    unit
========== ===================================================== =====
ghi        shortwave_radiation (global horizontal irradiance)     W/m²
dni        direct_normal_irradiance                               W/m²
dhi        diffuse_radiation (diffuse horizontal irradiance)      W/m²
direct     direct_radiation (beam on the horizontal plane)        W/m²
temp_air   temperature_2m                                         °C
cloud_cover cloud_cover                                           %
wind_speed wind_speed_10m                                         m/s
precipitation precipitation                                       mm
========== ===================================================== =====

Open-Meteo radiation values are the *mean over the preceding hour*, so the value
stamped 13:00 describes 12:00–13:00. :mod:`app.pv_model` accounts for that.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import time
from functools import lru_cache
from typing import Any

import httpx
import pandas as pd

from .config import DATA_DIR, get_settings
from .schemas import GeocodeResult

logger = logging.getLogger(__name__)

HOURLY_VARS: dict[str, str] = {
    "shortwave_radiation": "ghi",
    "direct_normal_irradiance": "dni",
    "diffuse_radiation": "dhi",
    "direct_radiation": "direct",
    "temperature_2m": "temp_air",
    "cloud_cover": "cloud_cover",
    "wind_speed_10m": "wind_speed",
    "precipitation": "precipitation",
}
WEATHER_COLUMNS = list(HOURLY_VARS.values())

# The bundled dataset covers this location; requests close to it are served offline.
BUNDLED_WEATHER_FILE = DATA_DIR / "lahore_hourly_weather.csv.gz"
BUNDLED_LAT, BUNDLED_LON, BUNDLED_TZ = 31.5204, 74.3587, "Asia/Karachi"
BUNDLED_RADIUS_DEG = 0.25

# The archive (ERA5-based) lags real time by a few days; newer dates come from the forecast API.
ARCHIVE_LAG_DAYS = 6


class WeatherAPIError(RuntimeError):
    """Raised when Open-Meteo cannot be reached or returns an unusable response."""


# --------------------------------------------------------------------------- caching + HTTP
def _cache_key(url: str, params: dict[str, Any]) -> str:
    raw = url + "?" + json.dumps(params, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _get_json(url: str, params: dict[str, Any], ttl_seconds: int) -> dict[str, Any]:
    """GET ``url`` and return its JSON body, using a file cache valid for ``ttl_seconds``.

    If the network call fails but a stale cached copy exists, the stale copy is returned
    (logged as a warning) so a demo keeps working when Open-Meteo is briefly unreachable.
    """
    settings = get_settings()
    cache_dir = settings.cache_dir
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{_cache_key(url, params)}.json"

    if path.exists() and time.time() - path.stat().st_mtime < ttl_seconds:
        return json.loads(path.read_text(encoding="utf-8"))

    try:
        response = httpx.get(url, params=params, timeout=settings.http_timeout_seconds)
    except httpx.HTTPError as exc:
        if path.exists():
            logger.warning("Open-Meteo unreachable (%s); serving stale cache %s", exc, path.name)
            return json.loads(path.read_text(encoding="utf-8"))
        raise WeatherAPIError(
            f"Could not reach the weather service ({url.split('/')[2]}). "
            "Check your internet connection and try again."
        ) from exc

    if response.status_code != 200:
        reason = ""
        try:
            reason = response.json().get("reason", "")
        except ValueError:
            pass
        if path.exists() and response.status_code >= 500:
            return json.loads(path.read_text(encoding="utf-8"))
        raise WeatherAPIError(
            f"Weather service returned HTTP {response.status_code}" + (f": {reason}" if reason else "")
        )

    data = response.json()
    if data.get("error"):
        raise WeatherAPIError(f"Weather service error: {data.get('reason', 'unknown error')}")
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


# --------------------------------------------------------------------------- parsing
def _hourly_frame(data: dict[str, Any]) -> pd.DataFrame:
    """Convert an Open-Meteo ``hourly`` payload into a tz-aware DataFrame."""
    hourly = data.get("hourly")
    if not hourly or "time" not in hourly:
        raise WeatherAPIError("Weather service response had no hourly data.")
    tz = data.get("timezone") or "UTC"
    frame = pd.DataFrame({HOURLY_VARS[k]: hourly.get(k) for k in HOURLY_VARS})
    index = pd.DatetimeIndex(pd.to_datetime(hourly["time"]))
    index = index.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
    frame.index = index
    frame.index.name = "time"
    frame = frame[frame.index.notna()].apply(pd.to_numeric, errors="coerce")
    frame.attrs["timezone"] = tz
    return frame


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    """Drop hours without irradiance and fill small gaps in secondary variables."""
    frame = frame.dropna(subset=["ghi"]).copy()
    frame[["dni", "dhi", "direct"]] = frame[["dni", "dhi", "direct"]].fillna(0.0)
    frame["temp_air"] = frame["temp_air"].interpolate(limit_direction="both")
    frame["cloud_cover"] = frame["cloud_cover"].fillna(frame["cloud_cover"].mean())
    frame["wind_speed"] = frame["wind_speed"].fillna(1.0)
    frame["precipitation"] = frame["precipitation"].fillna(0.0)
    return frame


def _base_params(lat: float, lon: float) -> dict[str, Any]:
    return {
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "auto",
        "wind_speed_unit": "ms",
    }


# --------------------------------------------------------------------------- public API
def geocode(query: str, count: int = 6) -> list[GeocodeResult]:
    """Search for a place by name using the Open-Meteo geocoding API."""
    settings = get_settings()
    query = query.strip()
    if len(query) < 2:
        return []
    data = _get_json(
        settings.open_meteo_geocoding_url,
        {"name": query, "count": count, "language": "en", "format": "json"},
        settings.geocode_cache_ttl_seconds,
    )
    return [
        GeocodeResult(
            name=r["name"],
            country=r.get("country"),
            admin1=r.get("admin1"),
            latitude=r["latitude"],
            longitude=r["longitude"],
            timezone=r.get("timezone"),
        )
        for r in data.get("results", []) or []
    ]


def fetch_forecast(lat: float, lon: float, days: int = 7) -> pd.DataFrame:
    """Hourly weather forecast for the next ``days`` days (starting today, local time)."""
    settings = get_settings()
    params = _base_params(lat, lon) | {"forecast_days": days}
    data = _get_json(settings.open_meteo_forecast_url, params, settings.forecast_cache_ttl_seconds)
    frame = _hourly_frame(data)
    tz = frame.attrs["timezone"]
    frame = _clean(frame)
    frame.attrs["timezone"] = tz
    return frame


@lru_cache(maxsize=1)
def load_bundled_weather() -> pd.DataFrame:
    """Hourly Open-Meteo archive weather for Lahore bundled with the repo (offline use)."""
    if not BUNDLED_WEATHER_FILE.exists():
        raise FileNotFoundError(f"Bundled weather file missing: {BUNDLED_WEATHER_FILE}")
    frame = pd.read_csv(BUNDLED_WEATHER_FILE)
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.pop("time"))).tz_localize(BUNDLED_TZ)
    frame.index.name = "time"
    frame.attrs["timezone"] = BUNDLED_TZ
    return frame


def _bundled_covers(lat: float, lon: float, start: dt.date, end: dt.date) -> bool:
    if abs(lat - BUNDLED_LAT) > BUNDLED_RADIUS_DEG or abs(lon - BUNDLED_LON) > BUNDLED_RADIUS_DEG:
        return False
    if not BUNDLED_WEATHER_FILE.exists():
        return False
    bundled = load_bundled_weather()
    return bundled.index[0].date() <= start and bundled.index[-1].date() >= end


def fetch_history(lat: float, lon: float, start: dt.date, end: dt.date) -> pd.DataFrame:
    """Hourly *observed* weather between ``start`` and ``end`` (inclusive, local dates).

    Uses the bundled Lahore file when it covers the request, the Open-Meteo archive for
    dates older than ~6 days, and the forecast API's recent-past data for newer dates.
    """
    if end < start:
        raise ValueError("end date is before start date")
    today = dt.date.today()
    if start > today:
        raise ValueError("Cannot fetch observed weather for future dates.")
    end = min(end, today)

    if _bundled_covers(lat, lon, start, end):
        bundled = load_bundled_weather()
        mask = (bundled.index.date >= start) & (bundled.index.date <= end)
        frame = bundled.loc[mask].copy()
        frame.attrs["timezone"] = BUNDLED_TZ
        return frame

    settings = get_settings()
    archive_end = min(end, today - dt.timedelta(days=ARCHIVE_LAG_DAYS))
    parts: list[pd.DataFrame] = []
    tz = "UTC"
    if start <= archive_end:
        params = _base_params(lat, lon) | {"start_date": start.isoformat(), "end_date": archive_end.isoformat()}
        data = _get_json(settings.open_meteo_archive_url, params, settings.archive_cache_ttl_seconds)
        part = _hourly_frame(data)
        tz = part.attrs["timezone"]
        parts.append(part)
    recent_start = max(start, archive_end + dt.timedelta(days=1))
    if recent_start <= end:
        params = _base_params(lat, lon) | {"start_date": recent_start.isoformat(), "end_date": end.isoformat()}
        data = _get_json(settings.open_meteo_forecast_url, params, settings.forecast_cache_ttl_seconds)
        part = _hourly_frame(data)
        tz = part.attrs["timezone"]
        parts.append(part)

    frame = pd.concat(parts).sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]
    frame = _clean(frame)
    frame.attrs["timezone"] = tz
    return frame
