"""Tests for the pvlib physics baseline."""

from __future__ import annotations

import pytest

from app.pv_model import daily_summary, simulate_hourly
from app.schemas import SystemConfig

from .conftest import LAHORE, make_clear_sky_weather


def test_no_generation_at_night() -> None:
    weather = make_clear_sky_weather(days=2)
    sim = simulate_hourly(weather, LAHORE)
    night = sim[sim["zenith"] > 95]
    assert len(night) > 0
    assert night["energy_kwh"].max() == pytest.approx(0.0, abs=1e-9)


def test_clear_june_day_in_plausible_range() -> None:
    """A clear June day in Lahore yields roughly 4.5–7 kWh/kWp for a south-facing array."""
    daily = daily_summary(make_clear_sky_weather("2025-06-10", days=3), LAHORE)
    per_kwp = daily["physics_kwh"] / LAHORE.capacity_kwp
    assert ((per_kwp > 4.5) & (per_kwp < 7.0)).all(), per_kwp.tolist()


def test_ac_power_never_exceeds_inverter_rating() -> None:
    sim = simulate_hourly(make_clear_sky_weather(days=2), LAHORE)
    max_ac = LAHORE.capacity_kwp * 1000 * LAHORE.inverter_efficiency_pct / 100
    assert sim["ac_w"].max() <= max_ac + 1e-6


def test_energy_scales_with_capacity() -> None:
    weather = make_clear_sky_weather(days=3)
    small = daily_summary(weather, LAHORE)["physics_kwh"].sum()
    big = daily_summary(weather, LAHORE.model_copy(update={"capacity_kwp": 8.0}))["physics_kwh"].sum()
    assert big / small == pytest.approx(2.0, rel=0.01)


def test_higher_losses_reduce_output() -> None:
    weather = make_clear_sky_weather(days=3)
    base = daily_summary(weather, LAHORE)["physics_kwh"].sum()
    lossy = daily_summary(weather, LAHORE.model_copy(update={"losses_pct": 30.0}))["physics_kwh"].sum()
    assert lossy < base * 0.85


def test_north_facing_array_produces_less_in_winter() -> None:
    weather = make_clear_sky_weather("2025-12-15", days=3)
    south = daily_summary(weather, LAHORE.model_copy(update={"tilt_deg": 30}))["physics_kwh"].sum()
    north = daily_summary(weather, LAHORE.model_copy(update={"tilt_deg": 30, "azimuth_deg": 0}))["physics_kwh"].sum()
    assert north < 0.6 * south


def test_daily_summary_drops_partial_days_and_has_features() -> None:
    weather = make_clear_sky_weather(days=3).iloc[5:]  # first day is incomplete
    daily = daily_summary(weather, LAHORE)
    assert len(daily) == 2
    for col in ("physics_kwh", "poa_kwh_m2", "clearness_index", "cloud_cover_pct", "temp_max_c"):
        assert col in daily.columns
    assert daily["clearness_index"].between(0.5, 1.2).all()


def test_missing_columns_raise() -> None:
    weather = make_clear_sky_weather(days=1).drop(columns=["dni"])
    with pytest.raises(ValueError, match="missing columns"):
        simulate_hourly(weather, LAHORE)


def test_naive_index_raises() -> None:
    weather = make_clear_sky_weather(days=1)
    weather.index = weather.index.tz_localize(None)
    with pytest.raises(ValueError, match="timezone-aware"):
        simulate_hourly(weather, LAHORE)


def test_system_config_validation() -> None:
    with pytest.raises(ValueError):
        SystemConfig(capacity_kwp=-1)
    with pytest.raises(ValueError):
        SystemConfig(tilt_deg=120)
