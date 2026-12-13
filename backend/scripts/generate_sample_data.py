"""Generate the bundled **synthetic** sample dataset for a 4 kWp system in Lahore.

Pipeline:

1. Download *real* hourly historical weather for Lahore (2024-01-01 → 2025-12-31)
   from the Open-Meteo archive API and save it to ``data/lahore_hourly_weather.csv.gz``.
2. Run the pvlib physics model (``app.pv_model``) with the default system
   (4 kWp, 20° tilt, south-facing, 14 % losses, 96 % inverter).
3. Make it look like a real meter reading by adding:
   * day-to-day measurement/model noise (σ ≈ 3 %),
   * dust soiling that builds up ~0.2 %/day and is washed off by rain (≥ 4 mm) or a
     manual clean roughly every 2–4 weeks,
   * grid load-shedding: on ~12 % of days the grid (and so the grid-tied inverter)
     is down for 1–3 daylight hours,
   * a handful of **simulated fault periods** (inverter trips, a disconnected string,
     a long dirty-panel period) labelled in the ``simulated_event`` column.
4. Write ``data/sample_generation_lahore_4kwp.csv`` (full history, with labels) and
   ``data/sample_upload.csv`` (Oct–Nov 2025, ``date,kwh`` only) for the upload demo.

Run from the ``backend`` folder::

    python -m scripts.generate_sample_data
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import weather  # noqa: E402
from app.config import DATA_DIR, get_settings  # noqa: E402
from app.pv_model import simulate_hourly  # noqa: E402
from app.schemas import SystemConfig  # noqa: E402

START, END = dt.date(2024, 1, 1), dt.date(2025, 12, 31)
UPLOAD_START, UPLOAD_END = dt.date(2025, 10, 1), dt.date(2025, 11, 30)
SEED = 42

# (start, end, label, kind, severity) — kind: "outage" (zero), "factor" (constant), "ramp" (linear decline)
EVENTS: list[tuple[str, str, str, str, float]] = [
    ("2024-03-12", "2024-03-13", "inverter_trip", "outage", 0.0),
    ("2024-06-08", "2024-06-27", "dirty_panels", "ramp", 0.68),
    ("2024-09-14", "2024-10-04", "string_fault", "factor", 0.52),
    ("2025-01-20", "2025-01-21", "inverter_trip", "outage", 0.0),
    ("2025-05-03", "2025-05-24", "dirty_panels", "ramp", 0.70),
    ("2025-10-18", "2025-10-19", "inverter_trip", "outage", 0.0),
    ("2025-11-04", "2025-11-19", "dirty_panels", "ramp", 0.72),
]


def download_weather() -> pd.DataFrame:
    """Fetch hourly archive weather for Lahore directly from Open-Meteo."""
    settings = get_settings()
    params = weather._base_params(weather.BUNDLED_LAT, weather.BUNDLED_LON) | {
        "start_date": START.isoformat(),
        "end_date": END.isoformat(),
    }
    data = weather._get_json(settings.open_meteo_archive_url, params, settings.archive_cache_ttl_seconds)
    frame = weather._clean(weather._hourly_frame(data))
    frame.attrs["timezone"] = weather.BUNDLED_TZ
    return frame


def main() -> None:
    rng = np.random.default_rng(SEED)
    hourly_weather = download_weather()
    print(f"Weather: {len(hourly_weather)} hours, {hourly_weather.index[0]} -> {hourly_weather.index[-1]}")

    out = hourly_weather.copy()
    out.index = out.index.tz_localize(None)
    out.round(2).to_csv(DATA_DIR / "lahore_hourly_weather.csv.gz", index_label="time", compression="gzip")

    system = SystemConfig()  # defaults: Lahore, 4 kWp
    sim = simulate_hourly(hourly_weather, system)
    hourly = sim[["energy_kwh", "zenith"]].copy()
    hourly["date"] = hourly.index.date

    # Load-shedding: drop 1–3 consecutive daylight hours on ~12 % of days.
    for date, day in hourly.groupby("date"):
        if rng.random() < 0.12:
            daylight = day.index[day["zenith"] < 75]
            if len(daylight) > 3:
                n = int(rng.integers(1, 4))
                start = int(rng.integers(0, len(daylight) - n))
                hourly.loc[daylight[start : start + n], "energy_kwh"] = 0.0

    daily_energy = hourly.groupby("date")["energy_kwh"].sum()
    rain = hourly_weather["precipitation"].groupby(hourly_weather.index.date).sum()

    # Soiling: accumulates, reset by rain or a manual clean.
    soiling, level, days_since_clean = [], 0.0, 0
    clean_every = int(rng.integers(14, 29))
    for date in daily_energy.index:
        level += rng.uniform(0.0012, 0.0028)
        days_since_clean += 1
        if rain.get(date, 0.0) >= 4.0 or days_since_clean >= clean_every:
            level, days_since_clean, clean_every = 0.0, 0, int(rng.integers(14, 29))
        soiling.append(min(level, 0.12))
    factor = (1.0 - np.array(soiling)) * rng.normal(1.0, 0.03, len(daily_energy))

    labels = pd.Series("", index=daily_energy.index, dtype=object)
    for start_s, end_s, label, kind, severity in EVENTS:
        days = [d for d in daily_energy.index if dt.date.fromisoformat(start_s) <= d <= dt.date.fromisoformat(end_s)]
        for i, d in enumerate(days):
            pos = daily_energy.index.get_loc(d)
            if kind == "outage":
                factor[pos] = rng.uniform(0.0, 0.05)
            elif kind == "factor":
                factor[pos] *= severity
            else:  # ramp: panels get steadily dirtier until a clean on the last day
                factor[pos] *= 1.0 - (1.0 - severity) * (i + 1) / len(days)
            labels[d] = label

    kwh = (daily_energy.to_numpy() * factor).clip(min=0).round(2)
    sample = pd.DataFrame({"date": daily_energy.index, "kwh": kwh, "simulated_event": labels.to_numpy()})
    sample.to_csv(DATA_DIR / "sample_generation_lahore_4kwp.csv", index=False)

    upload = sample[(sample["date"] >= UPLOAD_START) & (sample["date"] <= UPLOAD_END)][["date", "kwh"]]
    upload.to_csv(DATA_DIR / "sample_upload.csv", index=False)

    print(f"Sample: {len(sample)} days, mean {sample['kwh'].mean():.2f} kWh/day, "
          f"total {sample['kwh'].sum():.0f} kWh; {int((labels != '').sum())} labelled fault days")
    print(f"Upload sample: {len(upload)} days ({UPLOAD_START} to {UPLOAD_END})")


if __name__ == "__main__":
    main()
