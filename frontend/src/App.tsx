import { Activity, BarChart3, BrainCircuit, Sun, Wallet, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { DEFAULT_SYSTEM, type SystemConfig } from "./api";
import { ForecastPanel } from "./components/ForecastPanel";
import { ModelPanel } from "./components/ModelPanel";
import { PerformancePanel } from "./components/PerformancePanel";
import { SavingsPanel } from "./components/SavingsPanel";
import { SystemForm } from "./components/SystemForm";

type Tab = "forecast" | "model" | "performance" | "savings";

const TABS: { id: Tab; label: string; icon: LucideIcon }[] = [
  { id: "forecast", label: "7-day forecast", icon: BarChart3 },
  { id: "model", label: "Model", icon: BrainCircuit },
  { id: "performance", label: "Performance check", icon: Activity },
  { id: "savings", label: "Savings", icon: Wallet },
];

const STORAGE_KEY = "solar-forecaster:system";

function loadSystem(): SystemConfig {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? { ...DEFAULT_SYSTEM, ...JSON.parse(raw) } : DEFAULT_SYSTEM;
  } catch {
    return DEFAULT_SYSTEM;
  }
}

export default function App() {
  const [system, setSystem] = useState<SystemConfig>(loadSystem);
  const [modelId, setModelId] = useState("sample");
  const [tab, setTab] = useState<Tab>("forecast");

  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(system)), [system]);

  return (
    <div className="min-h-screen">
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-100">
              <Sun className="h-6 w-6 text-amber-500" aria-hidden />
            </div>
            <div>
              <h1 className="text-lg font-semibold leading-tight">Solar Energy Forecaster</h1>
              <p className="text-xs text-stone-500">pvlib physics + gradient boosting · residential solar in Pakistan</p>
            </div>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-xs font-medium ${modelId === "sample" ? "bg-stone-100 text-stone-600" : "bg-amber-100 text-amber-800"}`}
          >
            {modelId === "sample" ? "Model: sample dataset" : `Model: your data (${modelId})`}
          </span>
        </div>
      </header>

      <main className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-6 lg:self-start">
          <SystemForm system={system} onApply={setSystem} />
          <p className="mt-3 px-1 text-xs text-stone-500">
            Weather: Open-Meteo (forecast and historical archive). The bundled training data is synthetic; see the README.
          </p>
        </aside>

        <div className="min-w-0">
          <nav className="mb-5 flex gap-1 overflow-x-auto rounded-xl border border-stone-200 bg-white p-1" aria-label="Sections">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                aria-current={tab === id ? "page" : undefined}
                className={`flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  tab === id ? "bg-stone-900 text-white" : "text-stone-600 hover:bg-stone-100"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden /> {label}
              </button>
            ))}
          </nav>

          {tab === "forecast" && <ForecastPanel system={system} modelId={modelId} />}
          {tab === "model" && <ModelPanel system={system} modelId={modelId} onModelChange={setModelId} />}
          {tab === "performance" && <PerformancePanel system={system} modelId={modelId} />}
          {tab === "savings" && <SavingsPanel system={system} modelId={modelId} />}
        </div>
      </main>

      <footer className="mx-auto max-w-7xl px-4 pb-8 text-xs text-stone-400 sm:px-6">
        University data science project · MIT licence · Forecasts are estimates, not guarantees.
      </footer>
    </div>
  );
}
