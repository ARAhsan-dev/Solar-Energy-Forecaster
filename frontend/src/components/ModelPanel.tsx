import { BrainCircuit, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type FeatureImportance, type ModelInfo, type SystemConfig, type TestPoint } from "../api";
import { Button, CHART, Card, ErrorBox, FileDrop, LegendItem, Spinner, TooltipBox, fmt } from "./ui";

interface Props {
  system: SystemConfig;
  modelId: string;
  onModelChange: (id: string) => void;
}

function PointTooltip({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: TestPoint }> }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <TooltipBox
      title={fmt.day(p.date)}
      rows={[
        { label: "Actual", value: fmt.kwh(p.actual_kwh), color: CHART.actual },
        { label: "ML predicted", value: fmt.kwh(p.predicted_kwh), color: CHART.ml },
        { label: "Physics", value: fmt.kwh(p.physics_kwh), color: CHART.physics },
        { label: "ML error", value: `${(p.predicted_kwh - p.actual_kwh >= 0 ? "+" : "") + (p.predicted_kwh - p.actual_kwh).toFixed(2)} kWh` },
      ]}
    />
  );
}

function ImportanceTooltip({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: FeatureImportance & { value: number } }> }) {
  if (!active || !payload?.length) return null;
  const f = payload[0].payload;
  return (
    <TooltipBox
      title={f.label}
      rows={[
        { label: "Gini importance", value: fmt.pct(f.importance, 1) },
        { label: "Permutation (ΔR²)", value: f.permutation.toFixed(3) },
      ]}
    />
  );
}

export function ModelPanel({ system, modelId, onModelChange }: Props) {
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [file, setFile] = useState<File | null>(null);
  const [training, setTraining] = useState(false);
  const [trainError, setTrainError] = useState<unknown>(null);
  const [metric, setMetric] = useState<"importance" | "permutation">("importance");

  const load = useCallback(async () => {
    setError(null);
    try {
      setInfo(await api.modelInfo(modelId));
    } catch (e) {
      setError(e);
    }
  }, [modelId]);

  useEffect(() => {
    void load();
  }, [load]);

  const train = async (f: File | null = file) => {
    if (!f) return;
    setTraining(true);
    setTrainError(null);
    try {
      const result = await api.train(f, system);
      setInfo(result);
      onModelChange(result.model_id);
    } catch (e) {
      setTrainError(e);
    } finally {
      setTraining(false);
    }
  };

  const trainOnSample = async () => {
    setTrainError(null);
    try {
      const f = await api.sampleFile("history");
      setFile(f);
      await train(f);
    } catch (e) {
      setTrainError(e);
    }
  };

  const uploader = (
    <Card
      title="Train on your own data"
      subtitle="Upload your inverter's daily history. 90+ days → full retrain; 14–89 days → the sample model is calibrated to your system."
    >
      <div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-center">
        <FileDrop file={file} onFile={setFile} />
        <div className="flex flex-col gap-2">
          <Button onClick={() => train()} disabled={!file || training}>
            <BrainCircuit className="h-4 w-4" aria-hidden /> {training ? "Training…" : "Train model"}
          </Button>
          <button onClick={trainOnSample} disabled={training} className="text-xs font-medium text-amber-700 underline-offset-2 hover:underline">
            Try the 2-year sample history
          </button>
          {modelId !== "sample" && (
            <Button variant="secondary" onClick={() => onModelChange("sample")}>
              <Undo2 className="h-4 w-4" aria-hidden /> Use sample model
            </Button>
          )}
        </div>
      </div>
      {trainError != null && (
        <div className="mt-3">
          <ErrorBox error={trainError} />
        </div>
      )}
    </Card>
  );

  if (error) return <div className="space-y-5"><ErrorBox error={error} onRetry={load} />{uploader}</div>;
  if (!info) return <Spinner label="Loading model (first start trains it, ~10 s)…" />;

  const importance = [...info.feature_importance]
    .map((f) => ({ ...f, value: Math.max(metric === "importance" ? f.importance : f.permutation, 0) }))
    .sort((a, b) => b.value - a.value);
  const maxKwh = Math.ceil(Math.max(...info.test_points.flatMap((p) => [p.actual_kwh, p.predicted_kwh])));
  const metricRows: { key: keyof ModelInfo["ml_metrics"]; label: string; better: "lower" | "higher"; unit: string }[] = [
    { key: "mae", label: "MAE", better: "lower", unit: " kWh" },
    { key: "rmse", label: "RMSE", better: "lower", unit: " kWh" },
    { key: "r2", label: "R²", better: "higher", unit: "" },
  ];

  return (
    <div className="space-y-5">
      <Card
        title="Model evaluation"
        subtitle={
          <>
            {info.source === "sample" ? "Trained on the bundled synthetic Lahore dataset" : "Fitted to your uploaded history"} ·{" "}
            {info.mode === "calibrated" ? `calibrated (×${info.calibration_factor?.toFixed(3)})` : "GradientBoostingRegressor"} · time-based
            split: train {fmt.shortDate(info.train_start)} {info.train_start.slice(0, 4)} → {fmt.shortDate(info.train_end)} {info.train_end.slice(0, 4)} ({info.n_train} days),
            test {fmt.shortDate(info.test_start)} → {fmt.shortDate(info.test_end)} {info.test_end.slice(0, 4)} ({info.n_test} days)
          </>
        }
      >
        <div className="grid gap-5 lg:grid-cols-[minmax(0,18rem)_1fr]">
          <div>
            <table className="w-full text-sm">
              <caption className="sr-only">Test-set metrics, ML versus physics baseline</caption>
              <thead>
                <tr className="border-b border-stone-200 text-left text-xs uppercase tracking-wide text-stone-500">
                  <th className="py-2 font-medium">Metric</th>
                  <th className="py-2 text-right font-medium">ML</th>
                  <th className="py-2 text-right font-medium">Physics</th>
                </tr>
              </thead>
              <tbody>
                {metricRows.map((m) => {
                  const ml = info.ml_metrics[m.key];
                  const ph = info.physics_metrics[m.key];
                  const mlWins = m.better === "lower" ? ml < ph : ml > ph;
                  return (
                    <tr key={m.key} className="border-b border-stone-100">
                      <td className="py-2 text-stone-600">{m.label}</td>
                      <td className={`py-2 text-right tabular-nums ${mlWins ? "font-semibold text-stone-900" : "text-stone-600"}`}>
                        {ml.toFixed(m.key === "r2" ? 3 : 2)}{m.unit}
                      </td>
                      <td className={`py-2 text-right tabular-nums ${!mlWins ? "font-semibold text-stone-900" : "text-stone-600"}`}>
                        {ph.toFixed(m.key === "r2" ? 3 : 2)}{m.unit}
                      </td>
                    </tr>
                  );
                })}
                <tr>
                  <td className="py-2 text-stone-600">p10–p90 coverage</td>
                  <td className="py-2 text-right tabular-nums text-stone-900">{fmt.pct(info.interval_coverage)}</td>
                  <td className="py-2 text-right text-stone-400">target 80%</td>
                </tr>
              </tbody>
            </table>
            <ul className="mt-3 space-y-1.5 text-xs text-stone-500">
              {info.notes.map((n) => (
                <li key={n}>• {n}</li>
              ))}
            </ul>
          </div>

          <div>
            <div className="mb-2 flex flex-wrap gap-4">
              <LegendItem color={CHART.actual} label="Actual" shape="line" />
              <LegendItem color={CHART.ml} label="ML predicted" shape="line" />
              <LegendItem color={CHART.physics} label="Physics baseline" shape="line" />
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={info.test_points} margin={{ top: 5, right: 8, bottom: 0, left: -8 }}>
                  <CartesianGrid vertical={false} stroke={CHART.grid} />
                  <XAxis dataKey="date" tickFormatter={fmt.shortDate} tick={CHART.axis} tickLine={false} minTickGap={40} axisLine={{ stroke: CHART.grid }} />
                  <YAxis tick={CHART.axis} tickLine={false} axisLine={false} unit=" kWh" width={64} />
                  <Tooltip content={<PointTooltip />} />
                  <Line dataKey="actual_kwh" stroke={CHART.actual} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                  <Line dataKey="predicted_kwh" stroke={CHART.ml} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                  <Line dataKey="physics_kwh" stroke={CHART.physics} strokeWidth={1.5} strokeDasharray="4 3" dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Predicted vs actual (test set)" subtitle="Each dot is one held-out day. Dots on the diagonal are perfect predictions.">
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 5, right: 12, bottom: 18, left: -4 }}>
                <CartesianGrid stroke={CHART.grid} />
                <XAxis type="number" dataKey="actual_kwh" name="Actual" domain={[0, maxKwh]} tick={CHART.axis} tickLine={false}
                  label={{ value: "Actual kWh", position: "insideBottom", offset: -10, ...CHART.axis }} />
                <YAxis type="number" dataKey="predicted_kwh" name="Predicted" domain={[0, maxKwh]} tick={CHART.axis} tickLine={false} width={48}
                  label={{ value: "Predicted kWh", angle: -90, position: "insideLeft", offset: 14, ...CHART.axis }} />
                <ReferenceLine segment={[{ x: 0, y: 0 }, { x: maxKwh, y: maxKwh }]} stroke="#a8a29e" strokeDasharray="4 4" />
                <Tooltip content={<PointTooltip />} />
                <Scatter data={info.test_points} fill={CHART.ml} fillOpacity={0.75} stroke="#fff" strokeWidth={1} isAnimationActive={false} />
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card
          title="Feature importance"
          subtitle={metric === "importance" ? "Share of tree splits' error reduction (Gini)" : "Drop in test R² when the feature is shuffled"}
          actions={
            <div className="inline-flex rounded-lg border border-stone-200 p-0.5 text-xs" role="group" aria-label="Importance metric">
              {(["importance", "permutation"] as const).map((m) => (
                <button
                  key={m}
                  onClick={() => setMetric(m)}
                  aria-pressed={metric === m}
                  className={`rounded-md px-2.5 py-1 font-medium ${metric === m ? "bg-stone-900 text-white" : "text-stone-600 hover:bg-stone-100"}`}
                >
                  {m === "importance" ? "Gini" : "Permutation"}
                </button>
              ))}
            </div>
          }
        >
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={importance} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
                <CartesianGrid horizontal={false} stroke={CHART.grid} />
                <XAxis type="number" tick={CHART.axis} tickLine={false} axisLine={false}
                  tickFormatter={(v: number) => (metric === "importance" ? `${Math.round(v * 100)}%` : v.toFixed(2))} />
                <YAxis type="category" dataKey="label" width={190} tick={CHART.axis} tickLine={false} axisLine={false} interval={0} />
                <Tooltip content={<ImportanceTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
                <Bar dataKey="value" fill={CHART.ml} radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {uploader}
    </div>
  );
}
