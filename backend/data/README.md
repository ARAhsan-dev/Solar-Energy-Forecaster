# Data

| File | Real or synthetic | Description |
|---|---|---|
| `lahore_hourly_weather.csv.gz` | **Real** | Hourly Open-Meteo archive weather for Lahore (31.5204 N, 74.3587 E), 2024-01-01 → 2025-12-31, local time (Asia/Karachi, UTC+5). Columns: `ghi`, `dni`, `dhi`, `direct` (W/m², mean of the preceding hour), `temp_air` (°C), `cloud_cover` (%), `wind_speed` (m/s), `precipitation` (mm). |
| `sample_generation_lahore_4kwp.csv` | **Synthetic** | Daily AC energy (`kwh`) of a simulated 4 kWp, 20° tilt, south-facing system, with a `simulated_event` label (`inverter_trip`, `string_fault`, `dirty_panels`, or empty). |
| `sample_upload.csv` | **Synthetic** | 1 Oct – 30 Nov 2025 slice (`date,kwh`) for the performance-check demo. Contains an inverter trip on 18–19 Oct and dirty panels on 4–19 Nov. |

The synthetic series is the pvlib physics model run on the real weather, plus load-shedding outages, dust soiling washed off by rain or cleaning, ±3 % noise and labelled fault periods. **It is not measured data.** Regenerate it with `python -m scripts.generate_sample_data` from the `backend` folder.

Weather data: [Open-Meteo](https://open-meteo.com/), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
