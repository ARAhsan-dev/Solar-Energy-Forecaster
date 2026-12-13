"""Physics baseline: hourly weather → AC energy, using pvlib.

Model chain (one step per hour):

1. **Solar position** at the *middle* of each hour (Open-Meteo radiation is the mean of
   the preceding hour, so the 13:00 value is evaluated at 12:30).
2. **Transposition** of GHI/DNI/DHI onto the tilted plane with the Hay–Davies model
   → plane-of-array irradiance (POA).
3. **Cell temperature** with the Sandia (SAPM) model, open-rack glass/polymer modules.
4. **DC power** with PVWatts: ``P_dc = P_dc0 · POA/1000 · (1 + γ·(T_cell − 25))``,
   γ = −0.37 %/°C (typical mono-PERC).
5. **System losses** (soiling, wiring, mismatch, …) as a single derate factor.
6. **AC power** with the PVWatts inverter model (part-load efficiency curve,
   clipping at the AC rating, assumed equal to the DC nameplate).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pvlib

from .schemas import SystemConfig

GAMMA_PDC = -0.0037  # power temperature coefficient, 1/°C
TEMP_PARAMS = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["open_rack_glass_polymer"]
REQUIRED_COLUMNS = ("ghi", "dni", "dhi", "temp_air")


def simulate_hourly(weather: pd.DataFrame, system: SystemConfig) -> pd.DataFrame:
    """Simulate hourly PV output for ``system`` under ``weather``.

    Args:
        weather: Hourly weather from :mod:`app.weather` (tz-aware index, W/m², °C, m/s).
        system: The PV system configuration.

    Returns:
        DataFrame on the same index with ``zenith``, ``clearsky_ghi``, ``poa_global``,
        ``temp_cell``, ``dc_w``, ``ac_w`` and ``energy_kwh`` (energy in that hour).
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in weather.columns]
    if missing:
        raise ValueError(f"Weather data is missing columns: {', '.join(missing)}")
    if weather.empty:
        raise ValueError("Weather data is empty.")
    if weather.index.tz is None:
        raise ValueError("Weather index must be timezone-aware.")

    mid_times = weather.index - pd.Timedelta(minutes=30)
    solpos = pvlib.solarposition.get_solarposition(mid_times, system.latitude, system.longitude)
    zenith = solpos["apparent_zenith"].to_numpy()
    sun_azimuth = solpos["azimuth"].to_numpy()
    dni_extra = pvlib.irradiance.get_extra_radiation(mid_times).to_numpy()

    ghi = weather["ghi"].clip(lower=0).to_numpy(dtype=float)
    dhi = weather["dhi"].clip(lower=0).to_numpy(dtype=float)
    dni = weather["dni"].clip(lower=0).to_numpy(dtype=float)
    # Beam irradiance is meaningless with the sun at/below the horizon.
    dni = np.where(zenith < 88.0, dni, 0.0)

    irradiance = pvlib.irradiance.get_total_irradiance(
        surface_tilt=system.tilt_deg,
        surface_azimuth=system.azimuth_deg,
        solar_zenith=zenith,
        solar_azimuth=sun_azimuth,
        dni=dni,
        ghi=ghi,
        dhi=dhi,
        dni_extra=dni_extra,
        model="haydavies",
    )
    poa = np.nan_to_num(np.asarray(irradiance["poa_global"], dtype=float), nan=0.0).clip(min=0)

    wind = weather["wind_speed"].to_numpy(dtype=float) if "wind_speed" in weather else np.ones(len(weather))
    temp_cell = pvlib.temperature.sapm_cell(poa, weather["temp_air"].to_numpy(dtype=float), wind, **TEMP_PARAMS)

    pdc0 = system.capacity_kwp * 1000.0
    dc = pvlib.pvsystem.pvwatts_dc(poa, temp_cell, pdc0, GAMMA_PDC)
    dc = np.asarray(dc, dtype=float) * (1.0 - system.losses_pct / 100.0)
    eta = system.inverter_efficiency_pct / 100.0
    ac = pvlib.inverter.pvwatts(dc, pdc0, eta_inv_nom=eta)
    ac = np.nan_to_num(np.asarray(ac, dtype=float), nan=0.0).clip(min=0)

    clearsky = pvlib.clearsky.haurwitz(pd.Series(zenith, index=weather.index))["ghi"].to_numpy()

    return pd.DataFrame(
        {
            "zenith": zenith,
            "clearsky_ghi": clearsky,
            "poa_global": poa,
            "temp_cell": np.asarray(temp_cell, dtype=float),
            "dc_w": dc,
            "ac_w": ac,
            "energy_kwh": ac / 1000.0,  # hourly steps: W × 1 h / 1000
        },
        index=weather.index,
    )


def daily_summary(weather: pd.DataFrame, system: SystemConfig) -> pd.DataFrame:
    """Run :func:`simulate_hourly` and aggregate to local calendar days.

    Returns a DataFrame indexed by ``datetime.date`` with the physics energy
    (``physics_kwh``) and the daily weather features used by the ML model.
    """
    sim = simulate_hourly(weather, system)
    frame = weather.join(sim)
    frame["date"] = frame.index.date
    daylight = frame["zenith"] < 85.0
    day_frame = frame[daylight]

    grouped = frame.groupby("date")
    daily = pd.DataFrame(
        {
            "physics_kwh": grouped["energy_kwh"].sum(),
            "ghi_kwh_m2": grouped["ghi"].sum() / 1000.0,
            "dni_kwh_m2": grouped["dni"].sum() / 1000.0,
            "dhi_kwh_m2": grouped["dhi"].sum() / 1000.0,
            "poa_kwh_m2": grouped["poa_global"].sum() / 1000.0,
            "clearsky_ghi_kwh_m2": grouped["clearsky_ghi"].sum() / 1000.0,
            "temp_max_c": grouped["temp_air"].max(),
            "temp_min_c": grouped["temp_air"].min(),
            "precipitation_mm": grouped["precipitation"].sum() if "precipitation" in frame else 0.0,
            "hours": grouped.size(),
        }
    )
    day_grouped = day_frame.groupby("date")
    daily["cloud_cover_pct"] = day_grouped["cloud_cover"].mean() if "cloud_cover" in frame else np.nan
    daily["temp_day_mean_c"] = day_grouped["temp_air"].mean()
    daily["wind_mean_ms"] = day_grouped["wind_speed"].mean() if "wind_speed" in frame else 1.0
    daily["cloud_cover_pct"] = daily["cloud_cover_pct"].fillna(frame["cloud_cover"].mean())
    daily["temp_day_mean_c"] = daily["temp_day_mean_c"].fillna(daily["temp_max_c"])
    daily["wind_mean_ms"] = daily["wind_mean_ms"].fillna(1.0)
    daily["clearness_index"] = (daily["ghi_kwh_m2"] / daily["clearsky_ghi_kwh_m2"].replace(0, np.nan)).clip(0, 1.2)
    daily["clearness_index"] = daily["clearness_index"].fillna(0.0)
    daily["diffuse_fraction"] = (daily["dhi_kwh_m2"] / daily["ghi_kwh_m2"].replace(0, np.nan)).clip(0, 1).fillna(1.0)
    daily.index = pd.Index(daily.index, name="date")
    # Only keep complete days (partial days at range edges would look like faults).
    return daily[daily["hours"] >= 23].drop(columns="hours")
