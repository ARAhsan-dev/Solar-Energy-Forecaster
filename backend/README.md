# Backend: FastAPI + pvlib + scikit-learn

The API behind the Solar Energy Forecaster. See the [root README](../README.md) for the methodology.

## Run

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload   # http://localhost:8000/docs
```

## Test

```bash
pytest
```

The tests need no network: weather calls are faked, and Lahore history comes from `data/`.

## Modules

| Module | Responsibility |
|---|---|
| `app/weather.py` | Open-Meteo forecast, archive and geocoding; JSON disk cache with TTL; stale-cache fallback when the API is down; bundled Lahore data for offline use |
| `app/pv_model.py` | `simulate_hourly()` (pvlib model chain) and `daily_summary()` (daily kWh + ML features) |
| `app/ml_model.py` | training (time split, cleaning, quantile models, permutation importance), calibration, in-memory LRU model registry |
| `app/csv_utils.py` | robust `date,kwh` parsing with row-numbered errors |
| `app/performance.py` | performance index / ratio and the fault-reason rules |
| `app/savings.py` | monthly generation and PKR savings |
| `app/routers/api.py` | HTTP endpoints |

## Configuration

Copy `.env.example` to `.env`. Every setting in `app/config.py` can be overridden by an environment variable of the same name (case-insensitive). No API keys are needed.

## Deploy (Render)

Root directory `backend`, build `pip install -r requirements.txt`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Set `CORS_ORIGINS` to the frontend URL. A ready-made `render.yaml` is in the repo root.
