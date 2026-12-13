"""Monthly generation and PKR savings under net metering.

Monthly generation is the ML model's median prediction applied to the location's
weather from the most recent complete calendar year (a "typical year" proxy). Savings:

    savings = self_consumed_kWh × import_rate + exported_kWh × export_rate

Self-consumed units avoid buying from the grid at the import tariff; exported units are
credited at the net-metering buyback rate. Tariffs in Pakistan change often, so the
defaults are illustrative only: check your DISCO bill and current NEPRA rules.
"""

from __future__ import annotations

import calendar
import datetime as dt

import pandas as pd

from .ml_model import ForecastModel
from .schemas import SavingsMonth, SavingsRequest, SavingsResponse


def estimate_savings(request: SavingsRequest, daily: pd.DataFrame, model: ForecastModel, year: int) -> SavingsResponse:
    """Build the savings report from a year of daily weather features (``daily``)."""
    if daily.empty:
        raise ValueError("No weather data available to estimate savings.")
    system = request.system
    pred = model.predict(daily, system.capacity_kwp)["p50"]
    months = pd.Series(pred.to_numpy(), index=[d.month for d in daily.index]).groupby(level=0).sum()

    self_share = request.self_consumption_pct / 100.0
    rows: list[SavingsMonth] = []
    for month in range(1, 13):
        gen = float(months.get(month, 0.0))
        self_kwh = gen * self_share
        export_kwh = gen - self_kwh
        rows.append(
            SavingsMonth(
                month=month,
                label=calendar.month_abbr[month],
                generation_kwh=round(gen, 1),
                self_consumed_kwh=round(self_kwh, 1),
                exported_kwh=round(export_kwh, 1),
                savings_pkr=round(self_kwh * request.import_rate_pkr + export_kwh * request.export_rate_pkr, 0),
            )
        )
    annual_gen = sum(r.generation_kwh for r in rows)
    annual_savings = sum(r.savings_pkr for r in rows)
    payback = (
        round(request.system_cost_pkr / annual_savings, 1)
        if request.system_cost_pkr and annual_savings > 0
        else None
    )
    return SavingsResponse(
        system=system,
        weather_year=f"{year} observed weather (Open-Meteo archive)",
        months=rows,
        annual_generation_kwh=round(annual_gen, 0),
        annual_savings_pkr=round(annual_savings, 0),
        specific_yield_kwh_per_kwp=round(annual_gen / system.capacity_kwp, 0),
        payback_years=payback,
        calibration_factor=round(model.calibration_factor, 3),
    )


def reference_year(today: dt.date | None = None) -> int:
    """The most recent complete calendar year."""
    return (today or dt.date.today()).year - 1
