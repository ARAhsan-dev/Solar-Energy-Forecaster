import { CheckCircle2, CloudFog, Download, OctagonAlert, TriangleAlert, type LucideIcon } from "lucide-react";
import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { API_URL, api, type PerformanceDay, type PerformanceResponse, type Severity, type SystemConfig } from "../api";
import { Button, CHART, Card, ErrorBox, FileDrop, LegendItem, Stat, TooltipBox, fmt } from "./ui";

const SEVERITY: Record<Severity, { label: string; color: string; icon: LucideIcon; text: string }> = {
  ok: { label: "OK", color: "var(--status-good)", icon: CheckCircle2, text: "text-green-700" },
  weather: { label: "Weather", color: "var(--status-neutral)", icon: CloudFog, text: "text-stone-600" },
  warning: { label: "Warning", color: "var(--status-warning)", icon: TriangleAlert, text: "text-amber-700" },
  fault: { label: "Likely fault", color: "var(--status-critical)", icon: OctagonAlert, text: "text-red-700" },
};

function DayTooltip({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: PerformanceDay }> }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <TooltipBox
      title={`${fmt.day(d.date)} · ${SEVERITY[d.severity].label}`}
      rows={[
        { label: "Actual", value: fmt.kwh(d.actual_kwh), color: CHART.actual },
        { label: "Expected (physics)", value: fmt.kwh(d.expected_kwh), color: CHART.physics },
        { label: "Performance index", value: fmt.pct(d.performance_index) },
        { label: "Performance ratio", value: d.performance_ratio.toFixed(2) },
        { label: "Cloud cover", value: `${d.cloud_cover_pct.toFixed(0)}%` },
      ]}
    />
  );
}

function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEVERITY[severity];
  const Icon = s.icon;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap text-xs font-medium ${s.text}`}>
      <Icon className="h-3.5 w-3.5" style={{ color: s.color }} aria-hidden /> {s.label}
    </span>
  );
}

export function PerformancePanel({ system, modelId }: { system: SystemConfig; modelId: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [threshold, setThreshold] = useState(80);
  const [result, setResult] = useState<PerformanceResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const run = async (f: File | null = file) => {
    if (!f) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await api.performance(f, system, threshold, modelId));
    } catch (e) {
      setError(e);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const useSample = async () => {
    setError(null);
    try {
      const f = await api.sampleFile("upload");
      setFile(f);
      await run(f);
    } catch (e) {
      setError(e);
    }
  };

  const tableDays = result ? (showAll ? result.days : result.days.filter((d) => d.flagged)) : [];

  return (
    <div className="space-y-5">
      <Card
        title="Performance check"
        subtitle="Upload measured daily generation. Each day is compared with what the pvlib model says the actual weather allowed."
      >
        <div className="grid gap-4 md:grid-cols-[1fr_16rem]">
          <FileDrop file={file} onFile={(f) => { setFile(f); setResult(null); }} />
          <div className="flex flex-col justify-between gap-3">
            <label className="text-xs font-medium text-stone-600">
              Flag days below <span className="tabular-nums text-stone-900">{threshold}%</span> of expected
              <input
                type="range"
                min={50}
                max={100}
                step={5}
                value={threshold}
                onChange={(e) => setThreshold(e.target.valueAsNumber)}
                className="mt-2 w-full accent-amber-500"
              />
            </label>
            <Button onClick={() => run()} disabled={!file || loading}>
              {loading ? "Analysing…" : "Analyse"}
            </Button>
            <div className="flex items-center justify-between gap-2 text-xs">
              <button onClick={useSample} className="font-medium text-amber-700 underline-offset-2 hover:underline" disabled={loading}>
                Try the sample file
              </button>
              <a href={`${API_URL}/api/sample/upload-csv`} className="inline-flex items-center gap-1 text-stone-500 hover:text-stone-800">
                <Download className="h-3.5 w-3.5" aria-hidden /> sample_upload.csv
              </a>
            </div>
          </div>
        </div>
        {error != null && (
          <div className="mt-4">
            <ErrorBox error={error} />
          </div>
        )}
        {system.location_name.startsWith("Lahore") === false && file?.name === "sample_upload.csv" && (
          <p className="mt-3 text-xs text-stone-500">Note: the sample file is from a 4 kWp system in Lahore; set the system back to the defaults for a meaningful comparison.</p>
        )}
      </Card>

      {result && (
        <>
          <div
            className={`flex items-start gap-3 rounded-xl border p-4 text-sm ${
              result.summary.n_fault_like > 0 ? "border-red-200 bg-red-50 text-red-900" : "border-green-200 bg-green-50 text-green-900"
            }`}
            role="status"
          >
            {result.summary.n_fault_like > 0 ? <OctagonAlert className="h-5 w-5 shrink-0" aria-hidden /> : <CheckCircle2 className="h-5 w-5 shrink-0" aria-hidden />}
            <p className="font-medium">{result.summary.verdict}</p>
          </div>
          {result.warnings.map((w) => (
            <p key={w} className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">{w}</p>
          ))}

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Overall index" value={fmt.pct(result.summary.overall_index)} hint="actual ÷ expected energy" />
            <Stat label="Performance ratio" value={result.summary.mean_performance_ratio.toFixed(2)} hint="mean daily PR (0.70–0.85 is typical)" />
            <Stat label="Days flagged" value={`${result.summary.n_flagged} / ${result.summary.n_days}`} hint={`below ${result.summary.threshold_pct}%`} />
            <Stat label="Fault-like days" value={result.summary.n_fault_like} hint={`${fmt.kwh(result.summary.total_actual_kwh, 0)} of ${fmt.kwh(result.summary.total_expected_kwh, 0)} expected`} />
          </div>

          <Card
            title="Daily performance index"
            subtitle="Actual ÷ expected for each day; the dashed line is your threshold."
            actions={
              <div className="flex flex-wrap gap-3">
                {(Object.keys(SEVERITY) as Severity[]).map((s) => (
                  <span key={s} className="inline-flex items-center gap-1.5 text-xs text-stone-600">
                    {(() => { const Icon = SEVERITY[s].icon; return <Icon className="h-3.5 w-3.5" style={{ color: SEVERITY[s].color }} aria-hidden />; })()}
                    {SEVERITY[s].label}
                  </span>
                ))}
              </div>
            }
          >
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={result.days} margin={{ top: 8, right: 8, bottom: 0, left: -8 }} barCategoryGap={2}>
                  <CartesianGrid vertical={false} stroke={CHART.grid} />
                  <XAxis dataKey="date" tickFormatter={fmt.shortDate} tick={CHART.axis} tickLine={false} minTickGap={30} axisLine={{ stroke: CHART.grid }} />
                  <YAxis tick={CHART.axis} tickLine={false} axisLine={false} width={52} domain={[0, (max: number) => Math.max(1.2, Math.ceil(max * 10) / 10)]}
                    tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
                  <Tooltip content={<DayTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
                  <ReferenceLine y={result.summary.threshold_pct / 100} stroke="#57534e" strokeDasharray="5 4"
                    label={{ value: `${result.summary.threshold_pct}%`, position: "right", fontSize: 11, fill: "#57534e" }} />
                  <Bar dataKey="performance_index" radius={[3, 3, 0, 0]} maxBarSize={24} isAnimationActive={false}>
                    {result.days.map((d) => (
                      <Cell key={d.date} fill={SEVERITY[d.severity].color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card
            title="Actual vs expected generation"
            actions={
              <div className="flex gap-4">
                <LegendItem color={CHART.actual} label="Actual" />
                <LegendItem color={CHART.physics} label="Expected (physics, actual weather)" shape="line" />
              </div>
            }
          >
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={result.days} margin={{ top: 8, right: 8, bottom: 0, left: -8 }} barCategoryGap={2}>
                  <CartesianGrid vertical={false} stroke={CHART.grid} />
                  <XAxis dataKey="date" tickFormatter={fmt.shortDate} tick={CHART.axis} tickLine={false} minTickGap={30} axisLine={{ stroke: CHART.grid }} />
                  <YAxis tick={CHART.axis} tickLine={false} axisLine={false} unit=" kWh" width={64} />
                  <Tooltip content={<DayTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
                  <Bar dataKey="actual_kwh" fill={CHART.actual} radius={[3, 3, 0, 0]} maxBarSize={24} isAnimationActive={false} />
                  <Line dataKey="expected_kwh" stroke={CHART.physics} strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card
            title={showAll ? "All days" : "Flagged days"}
            subtitle="Likely reasons are rule-based: near-zero output, cloud/haze, multi-day clear-sky episodes (soiling, string faults) and isolated dips (load-shedding)."
            actions={
              <Button variant="secondary" onClick={() => setShowAll((v) => !v)} className="text-xs">
                {showAll ? "Show flagged only" : "Show all days"}
              </Button>
            }
          >
            {tableDays.length === 0 ? (
              <p className="text-sm text-stone-500">No days below the threshold. 🎉</p>
            ) : (
              <div className="max-h-[28rem] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-white">
                    <tr className="border-b border-stone-200 text-left text-xs uppercase tracking-wide text-stone-500">
                      <th className="py-2 pr-3 font-medium">Date</th>
                      <th className="py-2 pr-3 text-right font-medium">Actual</th>
                      <th className="py-2 pr-3 text-right font-medium">Expected</th>
                      <th className="py-2 pr-3 text-right font-medium">Index</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 font-medium">Likely reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tableDays.map((d) => (
                      <tr key={d.date} className="border-b border-stone-100 align-top">
                        <td className="whitespace-nowrap py-2 pr-3 text-stone-700">{fmt.day(d.date)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{d.actual_kwh.toFixed(1)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums text-stone-500">{d.expected_kwh.toFixed(1)}</td>
                        <td className="py-2 pr-3 text-right font-medium tabular-nums">{fmt.pct(d.performance_index)}</td>
                        <td className="py-2 pr-3"><SeverityBadge severity={d.severity} /></td>
                        <td className="py-2 text-xs text-stone-600">{d.reason ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
