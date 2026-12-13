/** Typed client for the FastAPI backend. Types mirror backend/app/schemas.py. */

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "http://localhost:8000";

export interface SystemConfig {
  location_name: string;
  latitude: number;
  longitude: number;
  capacity_kwp: number;
  tilt_deg: number;
  azimuth_deg: number;
  losses_pct: number;
  inverter_efficiency_pct: number;
}

export const DEFAULT_SYSTEM: SystemConfig = {
  location_name: "Lahore, Pakistan",
  latitude: 31.5204,
  longitude: 74.3587,
  capacity_kwp: 4,
  tilt_deg: 20,
  azimuth_deg: 180,
  losses_pct: 14,
  inverter_efficiency_pct: 96,
};

export interface GeocodeResult {
  name: string;
  country: string | null;
  admin1: string | null;
  latitude: number;
  longitude: number;
  timezone: string | null;
}

export type WeatherIcon = "sunny" | "partly_cloudy" | "cloudy" | "overcast" | "rain";

export interface ForecastDay {
  date: string;
  predicted_kwh: number;
  lower_kwh: number;
  upper_kwh: number;
  physics_kwh: number;
  ghi_kwh_m2: number;
  cloud_cover_pct: number;
  temp_max_c: number;
  temp_min_c: number;
  precipitation_mm: number;
  icon: WeatherIcon;
}

export interface ForecastResponse {
  system: SystemConfig;
  model_id: string;
  timezone: string;
  generated_at: string;
  days: ForecastDay[];
  total_kwh: number;
}

export interface Metrics {
  mae: number;
  rmse: number;
  r2: number;
}

export interface FeatureImportance {
  feature: string;
  label: string;
  importance: number;
  permutation: number;
}

export interface TestPoint {
  date: string;
  actual_kwh: number;
  predicted_kwh: number;
  physics_kwh: number;
}

export interface ModelInfo {
  model_id: string;
  source: "sample" | "user";
  mode: "trained" | "calibrated";
  trained_at: string;
  n_train: number;
  n_test: number;
  train_start: string;
  train_end: string;
  test_start: string;
  test_end: string;
  rows_dropped: number;
  calibration_factor: number | null;
  ml_metrics: Metrics;
  physics_metrics: Metrics;
  interval_coverage: number;
  feature_importance: FeatureImportance[];
  test_points: TestPoint[];
  notes: string[];
}

export type Severity = "ok" | "weather" | "warning" | "fault";

export interface PerformanceDay {
  date: string;
  actual_kwh: number;
  expected_kwh: number;
  ml_expected_kwh: number;
  performance_index: number;
  performance_ratio: number;
  cloud_cover_pct: number;
  clearness_index: number;
  flagged: boolean;
  severity: Severity;
  reason: string | null;
}

export interface PerformanceResponse {
  system: SystemConfig;
  summary: {
    n_days: number;
    n_flagged: number;
    n_fault_like: number;
    total_actual_kwh: number;
    total_expected_kwh: number;
    overall_index: number;
    mean_performance_ratio: number;
    threshold_pct: number;
    verdict: string;
  };
  days: PerformanceDay[];
  warnings: string[];
}

export interface SavingsMonth {
  month: number;
  label: string;
  generation_kwh: number;
  self_consumed_kwh: number;
  exported_kwh: number;
  savings_pkr: number;
}

export interface SavingsRequest {
  import_rate_pkr: number;
  export_rate_pkr: number;
  self_consumption_pct: number;
  system_cost_pkr: number | null;
}

export interface SavingsResponse {
  system: SystemConfig;
  weather_year: string;
  months: SavingsMonth[];
  annual_generation_kwh: number;
  annual_savings_pkr: number;
  specific_yield_kwh_per_kwp: number;
  payback_years: number | null;
  calibration_factor: number;
}

/** An error with a user-facing message (and optional row-level details). */
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public details: string[] = [],
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(
      `Cannot reach the backend at ${API_URL}. Is it running? (cd backend && uvicorn app.main:app --reload)`,
      0,
    );
  }
  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status})`;
    let details: string[] = [];
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail))
        message = body.detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(1).join(".")}: ${d.msg}`).join("; ");
      if (Array.isArray(body.errors)) details = body.errors;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, response.status, details);
  }
  return (await response.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function uploadForm(file: File, system: SystemConfig, extra: Record<string, string> = {}): RequestInit {
  const form = new FormData();
  form.append("file", file);
  form.append("system", JSON.stringify(system));
  Object.entries(extra).forEach(([k, v]) => form.append(k, v));
  return { method: "POST", body: form };
}

export const api = {
  geocode: (q: string) => request<GeocodeResult[]>(`/api/geocode?q=${encodeURIComponent(q)}`),
  forecast: (system: SystemConfig, modelId: string) =>
    request<ForecastResponse>("/api/forecast", json({ system, model_id: modelId })),
  modelInfo: (modelId: string) => request<ModelInfo>(`/api/model/${encodeURIComponent(modelId)}`),
  train: (file: File, system: SystemConfig) => request<ModelInfo>("/api/model/train", uploadForm(file, system)),
  performance: (file: File, system: SystemConfig, thresholdPct: number, modelId: string) =>
    request<PerformanceResponse>(
      "/api/performance",
      uploadForm(file, system, { threshold_pct: String(thresholdPct), model_id: modelId }),
    ),
  savings: (system: SystemConfig, modelId: string, params: SavingsRequest) =>
    request<SavingsResponse>("/api/savings", json({ system, model_id: modelId, ...params })),
  /** Fetch a bundled sample CSV as a File, so the demo needs no local file. */
  sampleFile: async (kind: "upload" | "history"): Promise<File> => {
    const response = await fetch(`${API_URL}/api/sample/${kind}-csv`).catch(() => {
      throw new ApiError(`Cannot reach the backend at ${API_URL}.`, 0);
    });
    if (!response.ok) throw new ApiError("Could not download the sample CSV.", response.status);
    const name = kind === "upload" ? "sample_upload.csv" : "sample_generation_lahore_4kwp.csv";
    return new File([await response.blob()], name, { type: "text/csv" });
  },
};
