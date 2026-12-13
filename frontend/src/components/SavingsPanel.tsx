import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type SavingsMonth, type SavingsRequest, type SavingsResponse, type SystemConfig } from "../api";
import { Button, CHART, Card, ErrorBox, LegendItem, Spinner, Stat, TooltipBox, fmt } from "./ui";

const SELF_COLOR = CHART.ml;
const EXPORT_COLOR = "var(--series-export)";

const DEFAULTS: SavingsRequest = {
  import_rate_pkr: 60,
  export_rate_pkr: 27,
  self_consumption_pct: 50,
  system_cost_pkr: 1_000_000,
};

function MonthTooltip({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: SavingsMonth }> }) {
  if (!active || !payload?.length) return null;
  const m = payload[0].payload;
  return (
    <TooltipBox
      title={m.label}
      rows={[
        { label: "Generation", value: fmt.kwh(m.generation_kwh, 0) },
        { label: "Self-consumed", value: fmt.kwh(m.self_consumed_kwh, 0), color: SELF_COLOR },
        { label: "Exported", value: fmt.kwh(m.exported_kwh, 0), color: EXPORT_COLOR },
        { label: "Savings", value: fmt.pkr(m.savings_pkr) },
      ]}
    />
  );
}

const INPUTS: { key: keyof SavingsRequest; label: string; unit: string; step: number; help: string }[] = [
  { key: "import_rate_pkr", label: "Import rate", unit: "Rs/kWh", step: 1, help: "What you pay per grid unit (incl. taxes)" },
  { key: "export_rate_pkr", label: "Export (buyback) rate", unit: "Rs/kWh", step: 1, help: "Net-metering credit per exported unit" },
  { key: "self_consumption_pct", label: "Self-consumption", unit: "%", step: 5, help: "Share of solar used directly at home" },
  { key: "system_cost_pkr", label: "System cost (optional)", unit: "Rs", step: 10000, help: "Installed cost, for payback" },
];

export function SavingsPanel({ system, modelId }: { system: SystemConfig; modelId: string }) {
  const [params, setParams] = useState<SavingsRequest>(DEFAULTS);
  const [applied, setApplied] = useState<SavingsRequest>(DEFAULTS);
  const [data, setData] = useState<SavingsResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.savings(system, modelId, applied));
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [system, modelId, applied]);

  useEffect(() => {
    void load();
  }, [load]);

  const valid = params.import_rate_pkr >= 0 && params.export_rate_pkr >= 0 && params.self_consumption_pct >= 0 && params.self_consumption_pct <= 100;

  return (
    <div className="space-y-5">
      <Card title="Net-metering savings" subtitle="Tariffs change often. These defaults are illustrative, so enter the rates from your own DISCO bill.">
        <form
          className="grid grid-cols-2 gap-3 lg:grid-cols-[repeat(4,minmax(0,1fr))_auto] lg:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            if (valid) setApplied({ ...params, system_cost_pkr: params.system_cost_pkr || null });
          }}
        >
          {INPUTS.map((input) => (
            <label key={input.key} className="text-xs font-medium text-stone-600" title={input.help}>
              {input.label}
              <div className="relative mt-1">
                <input
                  type="number"
                  min={0}
                  max={input.key === "self_consumption_pct" ? 100 : undefined}
                  step={input.step}
                  value={params[input.key] ?? ""}
                  onChange={(e) => setParams({ ...params, [input.key]: Number.isNaN(e.target.valueAsNumber) ? null : e.target.valueAsNumber })}
                  className="w-full rounded-lg border border-stone-300 py-1.5 pl-2.5 pr-14 text-sm tabular-nums focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-200"
                />
                <span className="pointer-events-none absolute right-2.5 top-1.5 text-xs leading-5 text-stone-400">{input.unit}</span>
              </div>
            </label>
          ))}
          <Button type="submit" disabled={!valid || loading} className="col-span-2 lg:col-span-1">
            {loading ? "Calculating…" : "Recalculate"}
          </Button>
        </form>
      </Card>

      {error != null && <ErrorBox error={error} onRetry={load} />}
      {!data && !error && <Spinner label="Estimating a typical year…" />}

      {data && (
        <div className={`space-y-5 transition-opacity ${loading ? "opacity-60" : ""}`}>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Annual generation" value={fmt.kwh(data.annual_generation_kwh, 0)} hint={`${fmt.num(data.specific_yield_kwh_per_kwp)} kWh/kWp/year`} />
            <Stat label="Annual savings" value={fmt.pkr(data.annual_savings_pkr)} hint={`≈ ${fmt.pkr(data.annual_savings_pkr / 12)} per month`} />
            <Stat label="Simple payback" value={data.payback_years ? `${data.payback_years} yrs` : "—"} hint={applied.system_cost_pkr ? `on ${fmt.pkr(applied.system_cost_pkr)}` : "enter a system cost"} />
            <Stat label="Best month" value={[...data.months].sort((a, b) => b.savings_pkr - a.savings_pkr)[0].label} hint={fmt.pkr(Math.max(...data.months.map((m) => m.savings_pkr)))} />
          </div>

          <Card
            title="Monthly generation"
            subtitle={`ML estimate for ${system.capacity_kwp} kWp using ${data.weather_year}.`}
            actions={
              <div className="flex gap-4">
                <LegendItem color={SELF_COLOR} label="Self-consumed" />
                <LegendItem color={EXPORT_COLOR} label="Exported to grid" />
              </div>
            }
          >
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.months} margin={{ top: 8, right: 8, bottom: 0, left: -4 }}>
                  <CartesianGrid vertical={false} stroke={CHART.grid} />
                  <XAxis dataKey="label" tick={CHART.axis} tickLine={false} axisLine={{ stroke: CHART.grid }} />
                  <YAxis tick={CHART.axis} tickLine={false} axisLine={false} unit=" kWh" width={68} />
                  <Tooltip content={<MonthTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
                  <Bar dataKey="self_consumed_kwh" stackId="g" fill={SELF_COLOR} maxBarSize={24} stroke="#fff" strokeWidth={2} isAnimationActive={false} />
                  <Bar dataKey="exported_kwh" stackId="g" fill={EXPORT_COLOR} radius={[4, 4, 0, 0]} maxBarSize={24} stroke="#fff" strokeWidth={2} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card title="Monthly breakdown">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-stone-200 text-left text-xs uppercase tracking-wide text-stone-500">
                    <th className="py-2 font-medium">Month</th>
                    <th className="py-2 text-right font-medium">Generation</th>
                    <th className="py-2 text-right font-medium">Self-consumed</th>
                    <th className="py-2 text-right font-medium">Exported</th>
                    <th className="py-2 text-right font-medium">Savings</th>
                  </tr>
                </thead>
                <tbody>
                  {data.months.map((m) => (
                    <tr key={m.month} className="border-b border-stone-100">
                      <td className="py-1.5 text-stone-700">{m.label}</td>
                      <td className="py-1.5 text-right tabular-nums">{fmt.num(m.generation_kwh)} kWh</td>
                      <td className="py-1.5 text-right tabular-nums text-stone-600">{fmt.num(m.self_consumed_kwh)}</td>
                      <td className="py-1.5 text-right tabular-nums text-stone-600">{fmt.num(m.exported_kwh)}</td>
                      <td className="py-1.5 text-right font-medium tabular-nums">{fmt.pkr(m.savings_pkr)}</td>
                    </tr>
                  ))}
                  <tr className="font-semibold">
                    <td className="py-2">Year</td>
                    <td className="py-2 text-right tabular-nums">{fmt.num(data.annual_generation_kwh)} kWh</td>
                    <td colSpan={2} />
                    <td className="py-2 text-right tabular-nums">{fmt.pkr(data.annual_savings_pkr)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
