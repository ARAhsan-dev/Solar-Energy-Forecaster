# ☀️ Solar Energy Forecaster

**7-day rooftop-solar generation forecasts, underperformance detection and net-metering savings for residential systems in Pakistan.**

A full-stack data science project: a **physics model** (pvlib) and a **machine-learning model** (gradient boosting with quantile regression) turn free weather data from [Open-Meteo](https://open-meteo.com/) into daily kWh forecasts. Users can upload their own inverter data to compare it with expectations, get flagged when the system underperforms, and see what it saves them in rupees.

> ⚠️ **The bundled generation dataset is synthetic.** It is generated from *real* historical Lahore weather passed through the pvlib model, with realistic noise and simulated faults added. See [Data](#data).

<!-- Replace with a real screenshot or GIF of the app: docs/screenshots/forecast.svg -->
| 7-day forecast | Performance check |
|---|---|
| ![Forecast tab: placeholder](docs/screenshots/forecast.svg) | ![Performance check: placeholder](docs/screenshots/performance.svg) |
| **Model evaluation** | **Savings** |
| ![Model tab: placeholder](docs/screenshots/model.svg) | ![Savings tab: placeholder](docs/screenshots/savings.svg) |

<!-- Demo video / GIF: docs/screenshots/demo.gif -->

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Methodology](#methodology)
- [Data](#data)
- [Getting started](#getting-started)
- [API](#api)
- [Testing](#testing)
- [Deployment](#deployment)
- [Project structure](#project-structure)
- [Limitations and future work](#limitations-and-future-work)

## Features

| # | Feature | Where |
|---|---|---|
| 1 | **System setup**: city search (Open-Meteo geocoding) or lat/lon, size (kWp), tilt, azimuth, losses, inverter efficiency. Defaults to Lahore, 4 kWp. | sidebar |
| 2 | **Physics baseline**: pvlib converts hourly weather into AC energy, aggregated to daily kWh. | every tab |
| 3 | **ML model**: gradient boosting on daily weather features. Retrains (≥ 90 days) or calibrates (14–89 days) on uploaded history. Reports MAE / RMSE / R² against the physics baseline on a **time-based** hold-out, with a predicted-vs-actual chart. | Model |
| 4 | **7-day forecast**: daily kWh bars with an 80 % uncertainty band (p10–p90 quantile regression) and a weather outlook with cloud icons. | 7-day forecast |
| 5 | **Performance check**: upload `date,kwh`; each day is compared with the expected output under *that day's actual weather*, and days below a threshold (default 80 %) are flagged with a likely reason (weather, outage, soiling, string fault, load-shedding). | Performance check |
| 6 | **Savings**: monthly generation and PKR savings with configurable import/export rates, self-consumption share and payback. | Savings |
| 7 | **Feature importance**: Gini and permutation importance of the weather variables. | Model |

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Frontend · React + Vite + TS (Vercel)"]
        UI["System form · Forecast · Model<br/>Performance · Savings"]
    end

    subgraph API["Backend · FastAPI (Render)"]
        R["/api routers<br/>(pydantic schemas)"]
        W["weather.py<br/>Open-Meteo client"]
        C[("Disk cache<br/>.cache/*.json")]
        PV["pv_model.py<br/>pvlib physics"]
        ML["ml_model.py<br/>GBR + quantile HGB"]
        PERF["performance.py<br/>flagging rules"]
        SAV["savings.py<br/>PKR maths"]
        D[("data/<br/>bundled weather +<br/>synthetic generation")]
    end

    OM["Open-Meteo<br/>forecast · archive · geocoding"]

    UI -- "JSON / multipart CSV" --> R
    R --> W
    W <--> C
    W -- "HTTPS (no key)" --> OM
    W -. "offline fallback<br/>(Lahore 2024–25)" .-> D
    R --> PV --> ML
    D -- "trains sample model<br/>at startup" --> ML
    R --> PERF
    R --> SAV
```

**Request flow for a forecast:** browser → `POST /api/forecast` → hourly 7-day weather from Open-Meteo (cached for 1 h) → pvlib simulates hourly AC power → aggregated to daily kWh and daily weather features → the ML model predicts p10/p50/p90 → JSON back to the chart.

## Methodology

### 1. Physics baseline (pvlib)

For every hour (`backend/app/pv_model.py`):

1. **Solar position** at the middle of the hour. Open-Meteo radiation is the mean over the *preceding* hour, so the 13:00 value is evaluated at 12:30.
2. **Transposition** of GHI, DNI and DHI onto the tilted panel with the **Hay–Davies** model gives the plane-of-array irradiance (POA).
3. **Cell temperature** comes from the **Sandia (SAPM)** model (open-rack glass/polymer), using air temperature and wind speed.
4. **DC power** uses **PVWatts**: `P_dc = P_kWp · POA/1000 · (1 + γ(T_cell − 25 °C))`, γ = −0.37 %/°C.
5. **System losses** (soiling, wiring, mismatch, shading) are applied as one derate (default 14 %).
6. **AC power** uses the PVWatts inverter model (part-load efficiency curve, clipping at the AC rating).

Hourly energy is summed to local calendar days. Incomplete days are dropped so they can't look like faults.

### 2. Machine-learning model

| | |
|---|---|
| **Target** | specific yield, kWh / kWp / day (so one model serves any system size) |
| **Features** | POA insolation (physics-informed, depends on tilt/azimuth), GHI, DNI, DHI, clearness index, diffuse fraction, cloud cover, daytime and max temperature, wind, precipitation |
| **Point model** | `GradientBoostingRegressor` (300 trees, depth 3, lr 0.05, subsample 0.8) |
| **Uncertainty** | two `HistGradientBoostingRegressor`s with quantile loss (α = 0.1 and 0.9), giving an 80 % prediction interval |
| **Split** | **time-based**: the first 80 % of days train, the last 20 % test. Never random, which would leak tomorrow's weather into training. |
| **Cleaning** | days with actual < 60 % or > 160 % of the physics estimate are dropped as outages or data errors before training |
| **Deployment** | after evaluation the models are refit on all clean days |
| **User data** | ≥ 90 usable days: full retrain. 14–89 days: the sample model is **calibrated** with a single scale factor (median actual/predicted). Fewer: rejected with a clear message. |

**A design decision worth knowing about.** An early version had day-of-year (sin/cos) features. It scored worse on the test set than the physics model (R² 0.29 vs 0.69) because, with only two years of data, it used the date to memorise *when past faults happened* (a string fault in September 2024 taught it that September runs at half output). Removing the calendar features and tightening the outage cleaning fixed it. Seasonality is still captured through irradiance and temperature.

### 3. Evaluation (sample dataset)

Held-out test period: 9 Aug → 31 Dec 2025 (139 days, after cleaning).

| Model | MAE (kWh) | RMSE (kWh) | R² |
|---|---|---|---|
| Physics baseline (pvlib) | **0.94** | 1.54 | 0.770 |
| ML (gradient boosting) | 1.00 | **1.44** | **0.798** |

- The ML model has lower RMSE and higher R²: it handles the large errors better, especially hazy and cloudy days. The physics model has a slightly lower MAE on typical days. Because the synthetic data was *generated* with the same physics model, the physics baseline is unusually strong here; with real meter data its systematic errors (soiling, shading, haze) are larger, and that is where the ML correction helps.
- **Interval coverage**: 68 % of test days fall inside the nominal 80 % p10–p90 band, so the band is somewhat too narrow (common for quantile GBMs on small data). Conformal calibration is listed under future work.
- **Feature importance**: POA insolation dominates (~75 % of Gini importance), followed by DNI and diffuse irradiance. Cloud cover matters less than you might expect once irradiance is known, because irradiance already contains the cloud effect.

### 4. Performance check

For each uploaded day:

- **Performance index** `PI = actual / expected`, where *expected* is the physics output under the **observed** weather of that day. Days below the threshold (default 80 %) are flagged.
- **Performance ratio** `PR = actual / (H_POA × P_kWp)` (IEC 61724 style) is shown for reference; 0.70–0.85 is typical for healthy residential systems.

Likely-reason rules, in order:

| Rule | Severity | Reason shown |
|---|---|---|
| PI < 5 % on a day the weather allowed > 0.5 kWh | fault | inverter trip, isolator/breaker off, all-day outage |
| clearness index < 0.45 or cloud cover ≥ 75 % | weather | cloudy/hazy day; the model is least reliable then |
| ≥ 3 low clear days at most 3 days apart, with a falling PI trend over the window | fault | dust / soiling build-up: clean the panels |
| same episode, PI flat around 35–70 % | fault | string/MPPT fault, blown fuse, loose connector |
| isolated low clear day | warning | a few hours of **load-shedding** (grid-tied inverters shut down when the grid does), brief trip, temporary shading |

### 5. Savings

Monthly generation is the ML median applied to the location's weather from the **most recent complete calendar year** (a typical-year proxy). Then:

```
savings = self_consumed_kWh × import_rate + exported_kWh × export_rate
payback = system_cost / annual_savings
```

Default rates (Rs 60/kWh import, Rs 27/kWh export, 50 % self-consumption) are **illustrative**. Net-metering and buyback rules in Pakistan have changed several times, so enter the numbers from your own DISCO bill.

## Data

| File | What it is |
|---|---|
| `backend/data/lahore_hourly_weather.csv.gz` | **Real** hourly weather for Lahore (31.52 N, 74.36 E), 2024-01-01 → 2025-12-31, from the Open-Meteo historical archive (ERA5-based). Used offline for training and as a fallback. |
| `backend/data/sample_generation_lahore_4kwp.csv` | **Synthetic** daily generation for a 4 kWp, 20° tilt, south-facing system (731 days). Has a `simulated_event` label column. |
| `backend/data/sample_upload.csv` | Oct–Nov 2025 slice (`date,kwh`) for the performance-check demo. Contains a 2-day inverter trip (18–19 Oct) and a dirty-panel period (4–19 Nov). |

How the synthetic data is made (`backend/scripts/generate_sample_data.py`, seed 42):

1. Real hourly archive weather goes through the pvlib model with default settings.
2. **Load-shedding**: on about 12 % of days, 1–3 daylight hours are zeroed.
3. **Soiling**: dust builds up at 0.12–0.28 %/day and is reset by rain (≥ 4 mm) or a manual clean every 2–4 weeks.
4. **Noise**: ±3 % (1σ) daily multiplicative noise.
5. **Seven fault periods**: inverter trips (near-zero output), a 3-week string fault (~52 %), and three dirty-panel ramps (down to ~70 %).

**Synthetic data cannot validate real-world accuracy.** It is there so the full pipeline can be demonstrated and tested reproducibly. Upload real inverter exports for real conclusions.

## Getting started

### Prerequisites

- Python **3.11+** (developed on 3.14)
- Node.js **20+** (developed on 26)
- Internet access for live forecasts. Lahore history works offline from the bundled data.

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # optional, defaults work locally
uvicorn app.main:app --reload   # http://localhost:8000, docs at /docs
```

At startup the sample model trains in the background (about 10 s); the first Model-tab request waits for it.

### Frontend

```bash
cd frontend
npm install
cp .env.example .env            # VITE_API_URL=http://localhost:8000
npm run dev                     # http://localhost:5173
```

### Environment variables

`backend/.env` (all optional, no API keys needed):

```ini
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173   # add your Vercel URL in production
# CACHE_DIR=.cache
# FORECAST_CACHE_TTL_SECONDS=3600
# ARCHIVE_CACHE_TTL_SECONDS=2592000
# HTTP_TIMEOUT_SECONDS=20
```

`frontend/.env`:

```ini
VITE_API_URL=http://localhost:8000
```

### Regenerating the sample data

```bash
cd backend
python -m scripts.generate_sample_data
```

## API

Interactive docs: `http://localhost:8000/docs`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | liveness check |
| `GET` | `/api/geocode?q=Karachi` | city search |
| `POST` | `/api/forecast` | 7-day forecast `{system, model_id}` |
| `GET` | `/api/model/{model_id}` | metrics, importance, test predictions (`sample` always exists) |
| `POST` | `/api/model/train` | multipart `file` (+ `system` JSON): retrain or calibrate, returns a new `model_id` |
| `POST` | `/api/performance` | multipart `file`, `system`, `threshold_pct`, `model_id` |
| `POST` | `/api/savings` | `{system, import_rate_pkr, export_rate_pkr, self_consumption_pct, system_cost_pkr, model_id}` |
| `GET` | `/api/sample/upload-csv` | the sample upload file |
| `GET` | `/api/sample/history-csv` | the full 2-year synthetic history |

Errors are JSON `{"detail": "...", "errors": [...]}`:

| Status | When |
|---|---|
| 400 | invalid date range |
| 404 | unknown model |
| 413 / 415 | file too large / not a CSV |
| 422 | bad CSV (with row numbers), invalid settings, too little data |
| 503 | weather service unreachable. A stale cached response is served instead when one exists. |

## Testing

```bash
cd backend
pytest            # 50 tests, ~20 s, no network needed
```

| File | Covers |
|---|---|
| `test_pv_model.py` | night = 0, plausible clear-day yield, inverter clipping, linear scaling with kWp, losses, north- vs south-facing, partial-day handling, input validation |
| `test_csv_utils.py` | aliases, BOM, `;` + decimal comma, day-first dates, intraday aggregation, row-numbered errors, duplicates, empty files, future dates, row limits |
| `test_weather.py` | parsing, caching, friendly errors, stale-cache fallback, bundled offline data |
| `test_api.py` | every endpoint, including fault detection on the sample file, retrain vs calibrate, 404/415/422/503 paths |

The frontend is type-checked as part of the build: `cd frontend && npm run build`.

## Deployment

### Backend on Render

The repo includes a `render.yaml` blueprint: **New → Blueprint** and pick the repo. To set it up by hand instead:

| Setting | Value |
|---|---|
| Root directory | `backend` |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check | `/api/health` |
| Env vars | `PYTHON_VERSION=3.12.8`, `CORS_ORIGINS=https://<your-app>.vercel.app` |

Notes:

- `*.vercel.app` preview URLs are already allowed by a CORS regex.
- The free plan sleeps after inactivity, so the first request after a sleep takes 30–60 s (cold start plus model training). Open the app once before recording a demo.
- Trained user models and the weather cache live in memory and on ephemeral disk, so they disappear on restart. The sample model retrains automatically.

### Frontend on Vercel

1. **Add New → Project**, import the repo, set **Root Directory** to `frontend` (Vite is auto-detected; `vercel.json` pins the build).
2. Add the env var `VITE_API_URL=https://<your-backend>.onrender.com`.
3. Deploy, then put the Vercel URL into the backend's `CORS_ORIGINS`.

## Project structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, CORS, error handlers
│   │   ├── config.py          # settings from env / .env
│   │   ├── schemas.py         # pydantic request/response models
│   │   ├── weather.py         # Open-Meteo client + disk cache + bundled fallback
│   │   ├── pv_model.py        # pvlib physics baseline, daily features
│   │   ├── ml_model.py        # GBR + quantile models, training, calibration, registry
│   │   ├── csv_utils.py       # upload parsing & validation
│   │   ├── performance.py     # underperformance flags and reasons
│   │   ├── savings.py         # PKR savings
│   │   ├── services.py        # glue: sample model, history features
│   │   └── routers/           # HTTP endpoints
│   ├── data/                  # bundled weather + synthetic generation (see Data)
│   ├── scripts/generate_sample_data.py
│   ├── tests/                 # pytest suite
│   └── requirements*.txt
├── frontend/
│   ├── src/
│   │   ├── api.ts             # typed API client
│   │   ├── App.tsx            # layout + tabs
│   │   └── components/        # SystemForm, ForecastPanel, ModelPanel, PerformancePanel, SavingsPanel, ui
│   └── vercel.json
├── docs/screenshots/          # add screenshots / demo GIF here
├── render.yaml
└── LICENSE (MIT)
```

## Limitations and future work

- **Synthetic training data.** The headline metrics describe how well the model recovers a simulated system, not real-world accuracy.
- **Reanalysis and forecast weather** are gridded (~10–25 km) and miss local haze, smog and dust events. Lahore's winter smog is the biggest source of forecast error.
- **The fault rules are heuristic.** They have no access to inverter logs, string-level data or shading geometry. The flags are hints, not diagnoses.
- **Uncertainty band**: the nominal 80 % interval covers about 68 % of test days. Conformalised quantile regression would calibrate it.
- **Single-orientation systems only.** East/west split arrays and bifacial gain are not modelled.
- **Models live in memory.** A database or object store would be needed for multi-user persistence.
- **Ideas**: hourly forecasts, battery and self-consumption modelling from load profiles, automatic soiling-loss estimation, and SHAP explanations per forecast day.

## Licence

[MIT](LICENSE). Weather data © [Open-Meteo](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
