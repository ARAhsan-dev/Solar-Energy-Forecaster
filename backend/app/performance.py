"""Performance check: compare measured generation with what the weather allowed.

For every uploaded day we compute

* **Performance index** ``PI = actual / expected``, where *expected* is the pvlib
  physics output for the **observed** weather of that day. This is what gets flagged.
* **Performance ratio** ``PR = actual / (H_poa · P_kWp)`` (IEC 61724 style, with
  ``H_poa`` the plane-of-array insolation in kWh/m²) for reference; healthy residential
  systems typically sit at 0.70–0.85.

Days with ``PI`` below the threshold are flagged and given a likely reason:

==========  =========================================================================
severity    rule
==========  =========================================================================
fault       near-zero output (< 5 % of expected): inverter trip / isolator / outage
weather     cloudy or hazy day (clearness index < 0.45 or cloud cover ≥ 75 %): the
            physics model is least reliable then, so low output is most likely weather
fault       ≥ 3 low clear days at most 3 days apart (an "episode"): steady decline
            over the episode → soiling; flat ~50 % → string/MPPT fault; otherwise
            persistent loss (shading, degradation)
warning     an isolated low clear day: often a few hours of load-shedding (grid-tied
            inverters switch off when the grid is down), or a brief trip
==========  =========================================================================
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .ml_model import ForecastModel
from .schemas import PerformanceDay, PerformanceResponse, PerformanceSummary, SystemConfig

NEAR_ZERO_INDEX = 0.05
CLOUDY_KT = 0.45
CLOUDY_COVER_PCT = 75.0
MIN_STREAK = 3  # low clear days needed to call it an episode
MAX_GAP_DAYS = 3  # low days this close together belong to the same episode
SOILING_SLOPE = -0.006  # PI change per day that indicates gradual soiling


def _is_cloudy(row: pd.Series) -> bool:
    return bool(row["clearness_index"] < CLOUDY_KT or row["cloud_cover_pct"] >= CLOUDY_COVER_PCT)


def _episode_reason(low: np.ndarray, window: np.ndarray, offsets: np.ndarray, group: list[object]) -> str:
    """Explain an episode of repeated low, clear days.

    Args:
        low: PI values of the flagged days in the episode.
        window: PI values of every clear day in the episode window.
        offsets: Day offsets of ``window`` values (for the trend fit).
        group: The flagged dates.
    """
    span = f"{group[0]} to {group[-1]}"
    slope = float(np.polyfit(offsets, window, 1)[0]) if len(window) >= 4 else 0.0
    mean = float(np.mean(low))
    if slope <= SOILING_SLOPE:
        return (
            f"Output declined steadily on clear days ({slope * 100:+.1f} %/day, {span}): classic dust/soiling "
            "build-up, common in Lahore's dry months. Clean the panels."
        )
    if 0.35 <= mean <= 0.7 and float(np.std(low)) < 0.08:
        return (
            f"Output stuck near {mean:.0%} of expected on clear days ({span}): possible string/MPPT fault, "
            "blown string fuse or a disconnected connector."
        )
    return (
        f"Repeated low output on clear days ({len(group)} days, {span}): possible soiling, new shading "
        "or module degradation. Inspect the array."
    )


def analyze_performance(
    actual: pd.DataFrame,
    daily: pd.DataFrame,
    model: ForecastModel,
    system: SystemConfig,
    threshold_pct: float = 80.0,
) -> PerformanceResponse:
    """Compare uploaded ``actual`` (``actual_kwh`` by date) with physics expectations.

    Args:
        actual: Parsed upload, indexed by date.
        daily: Output of :func:`pv_model.daily_summary` for the same dates.
        model: ML model, used for a second ("ML expected") reference line.
        system: The PV system.
        threshold_pct: Days with PI below this percentage are flagged.
    """
    warnings: list[str] = []
    joined = actual.join(daily, how="inner")
    missing = len(actual) - len(joined)
    if missing:
        warnings.append(f"{missing} day(s) had no complete weather data and were skipped.")
    if joined.empty:
        raise ValueError("None of the uploaded dates have weather data available.")

    max_plausible = system.capacity_kwp * 9.0
    implausible = int((joined["actual_kwh"] > max_plausible).sum())
    if implausible:
        warnings.append(
            f"{implausible} day(s) exceed {max_plausible:.0f} kWh, which is physically unlikely for a "
            f"{system.capacity_kwp:g} kWp system. Check the system size or the CSV units (kWh, not Wh)."
        )

    joined = joined.sort_index()
    joined["ml_expected"] = model.predict(joined, system.capacity_kwp)["p50"]
    expected = joined["physics_kwh"].replace(0, np.nan)
    joined["pi"] = (joined["actual_kwh"] / expected).fillna(1.0)
    joined["pr"] = (joined["actual_kwh"] / (joined["poa_kwh_m2"] * system.capacity_kwp).replace(0, np.nan)).fillna(0)
    threshold = threshold_pct / 100.0

    severity: dict[object, str] = {}
    reason: dict[object, str | None] = {}
    clear_low: list[object] = []
    for date, row in joined.iterrows():
        if row["pi"] >= threshold:
            severity[date], reason[date] = "ok", None
        elif row["pi"] < NEAR_ZERO_INDEX and row["physics_kwh"] > 0.5:
            severity[date] = "fault"
            reason[date] = (
                f"Near-zero output on a day the weather allowed {row['physics_kwh']:.1f} kWh: inverter trip, "
                "isolator/breaker off, or an all-day grid outage."
            )
        elif _is_cloudy(row):
            severity[date] = "weather"
            reason[date] = (
                f"Cloudy/hazy day (clearness {row['clearness_index']:.2f}, cloud cover {row['cloud_cover_pct']:.0f} %). "
                "Low output is expected and the model is least accurate in these conditions, so this is most likely weather."
            )
        else:
            clear_low.append(date)

    # Group clear-but-low days that are at most MAX_GAP_DAYS apart into episodes, so a
    # soiling ramp still counts as one episode when noise lifts a day above the threshold.
    episodes: list[list[object]] = []
    for date in clear_low:
        if episodes and (pd.Timestamp(date) - pd.Timestamp(episodes[-1][-1])).days <= MAX_GAP_DAYS:
            episodes[-1].append(date)
        else:
            episodes.append([date])
    clear_mask = ~joined.apply(_is_cloudy, axis=1)
    for group in episodes:
        if len(group) >= MIN_STREAK:
            # Trend over *all* clear days in the episode (plus a week before it), not just the low ones.
            window_start = pd.Timestamp(group[0]) - pd.Timedelta(days=7)
            in_window = [
                d for d in joined.index if window_start <= pd.Timestamp(d) <= pd.Timestamp(group[-1]) and clear_mask[d]
            ]
            offsets = np.array([(pd.Timestamp(d) - window_start).days for d in in_window], dtype=float)
            text = _episode_reason(joined.loc[group, "pi"].to_numpy(), joined.loc[in_window, "pi"].to_numpy(), offsets, group)
            for date in group:
                severity[date], reason[date] = "fault", text
        else:
            for date in group:
                severity[date] = "warning"
                reason[date] = (
                    f"Clear day but only {joined.at[date, 'pi']:.0%} of expected: likely a few hours of "
                    "load-shedding (grid-tied inverters shut down with the grid), a brief inverter trip or "
                    "temporary shading. Check the inverter log."
                )

    days = [
        PerformanceDay(
            date=date,
            actual_kwh=round(float(row["actual_kwh"]), 2),
            expected_kwh=round(float(row["physics_kwh"]), 2),
            ml_expected_kwh=round(float(row["ml_expected"]), 2),
            performance_index=round(float(row["pi"]), 3),
            performance_ratio=round(float(row["pr"]), 3),
            cloud_cover_pct=round(float(row["cloud_cover_pct"]), 1),
            clearness_index=round(float(row["clearness_index"]), 3),
            flagged=severity[date] != "ok",
            severity=severity[date],  # type: ignore[arg-type]
            reason=reason[date],
        )
        for date, row in joined.iterrows()
    ]

    n_flagged = sum(d.flagged for d in days)
    n_fault = sum(d.severity == "fault" for d in days)
    n_warning = sum(d.severity == "warning" for d in days)
    total_actual = float(joined["actual_kwh"].sum())
    total_expected = float(joined["physics_kwh"].sum())
    overall = total_actual / total_expected if total_expected else 0.0
    lost = sum(max(d.expected_kwh - d.actual_kwh, 0) for d in days if d.severity in ("fault", "warning"))
    if n_fault:
        verdict = (
            f"{n_fault} day(s) look like equipment or soiling problems (~{lost:.0f} kWh lost). "
            "Review the flagged periods below."
        )
    elif n_warning:
        verdict = f"Mostly healthy; {n_warning} isolated low day(s), probably load-shedding or brief trips."
    else:
        verdict = "System looks healthy: every low day is explained by weather."

    return PerformanceResponse(
        system=system,
        summary=PerformanceSummary(
            n_days=len(days),
            n_flagged=n_flagged,
            n_fault_like=n_fault,
            total_actual_kwh=round(total_actual, 1),
            total_expected_kwh=round(total_expected, 1),
            overall_index=round(overall, 3),
            mean_performance_ratio=round(float(joined["pr"].mean()), 3),
            threshold_pct=threshold_pct,
            verdict=verdict,
        ),
        days=days,
        warnings=warnings,
    )
