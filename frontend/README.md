# Frontend: React + Vite + TypeScript + Tailwind + Recharts

The UI of the Solar Energy Forecaster. See the [root README](../README.md) for the full picture.

## Run

```bash
npm install
cp .env.example .env     # VITE_API_URL=http://localhost:8000
npm run dev              # http://localhost:5173
```

`npm run build` type-checks with `tsc` and writes a production build to `dist/`.

## Structure

| File | What it does |
|---|---|
| `src/api.ts` | typed fetch client; types mirror `backend/app/schemas.py`; turns HTTP errors into readable messages |
| `src/App.tsx` | layout, tabs, system state (persisted in `localStorage`), active model id |
| `src/components/SystemForm.tsx` | city search (debounced geocoding), coordinates, PV parameters, validation |
| `src/components/ForecastPanel.tsx` | 7-day bars with p10–p90 whiskers, physics line, weather outlook cards |
| `src/components/ModelPanel.tsx` | metric table (ML vs physics), test-period lines, predicted-vs-actual scatter, feature importance, upload-to-retrain |
| `src/components/PerformancePanel.tsx` | CSV upload, threshold slider, status-coloured performance-index chart, actual vs expected, flagged-day table |
| `src/components/SavingsPanel.tsx` | tariff inputs, stacked monthly chart, breakdown table |
| `src/components/ui.tsx` | cards, stats, file drop, tooltips, formatters |

Chart colours are fixed per entity across the app (ML = blue, actual = orange, physics = aqua). The palette passes colour-blind separation checks, and status colours always come with an icon and a label.

## Deploy (Vercel)

Import the repo, set **Root Directory** to `frontend`, and add `VITE_API_URL` pointing at the deployed backend.
