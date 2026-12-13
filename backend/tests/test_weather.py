"""Tests for the Open-Meteo client: parsing, caching and failure handling (no network)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest

from app import weather


def _payload() -> dict[str, Any]:
    times = [f"2025-06-01T{h:02d}:00" for h in range(24)]
    hourly: dict[str, Any] = {"time": times}
    for key in weather.HOURLY_VARS:
        hourly[key] = [100.0 if 7 <= h <= 18 else 0.0 for h in range(24)]
    hourly["temperature_2m"] = [30.0] * 24
    return {"timezone": "Asia/Karachi", "utc_offset_seconds": 18000, "hourly": hourly}


class _Response:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> dict[str, Any]:
        return self._body


def test_hourly_frame_is_timezone_aware() -> None:
    frame = weather._hourly_frame(_payload())
    assert str(frame.index.tz) == "Asia/Karachi"
    assert list(frame.columns) == weather.WEATHER_COLUMNS
    assert frame.attrs["timezone"] == "Asia/Karachi"


def test_responses_are_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_get(url: str, params: dict[str, Any], timeout: float) -> _Response:
        calls.append(url)
        return _Response(200, _payload())

    monkeypatch.setattr(httpx, "get", fake_get)
    first = weather.fetch_forecast(10.0, 10.0)
    second = weather.fetch_forecast(10.0, 10.0)
    assert len(calls) == 1
    assert first.equals(second)


def test_network_failure_raises_friendly_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> None:
        raise httpx.ConnectError("no route to host")

    monkeypatch.setattr(httpx, "get", boom)
    with pytest.raises(weather.WeatherAPIError, match="Could not reach the weather service"):
        weather.fetch_forecast(10.0, 10.0)


def test_stale_cache_served_when_api_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Response(200, _payload()))
    weather.fetch_forecast(10.0, 10.0)

    def boom(*_: Any, **__: Any) -> None:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", boom)
    monkeypatch.setattr(weather.get_settings(), "forecast_cache_ttl_seconds", -1)  # force expiry
    frame = weather.fetch_forecast(10.0, 10.0)
    assert len(frame) == 24


def test_http_error_includes_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "get", lambda *a, **k: _Response(400, {"error": True, "reason": "bad latitude"}))
    with pytest.raises(weather.WeatherAPIError, match="bad latitude"):
        weather.fetch_forecast(10.0, 10.0)


def test_history_uses_bundled_data_for_lahore(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*_: Any, **__: Any) -> None:
        raise AssertionError("network should not be used")

    monkeypatch.setattr(httpx, "get", no_network)
    frame = weather.fetch_history(31.52, 74.36, dt.date(2025, 3, 1), dt.date(2025, 3, 31))
    assert len(frame) == 31 * 24
    assert frame.index[0].date() == dt.date(2025, 3, 1)


def test_history_rejects_future_ranges() -> None:
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    with pytest.raises(ValueError, match="future"):
        weather.fetch_history(31.52, 74.36, tomorrow, tomorrow)
