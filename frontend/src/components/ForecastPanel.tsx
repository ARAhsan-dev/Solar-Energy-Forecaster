import { Cloud, CloudRain, CloudSun, Cloudy, Sun, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Bar, CartesianGrid, ComposedChart, ErrorBar, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type ForecastDay, type ForecastResponse, type SystemConfig, type WeatherIcon } from "../api";
import { CHART, Card, ErrorBox, LegendItem, Spinner, Stat, TooltipBox, fmt } from "./ui";

const ICONS: Record<WeatherIcon, { icon: LucideIcon; label: string; className: string }> = {
  sunny: { icon: Sun, label: "Sunny", className: "text-amber-500" },
  partly_cloudy: { icon: CloudSun, label: "Partly cloudy", className: "text-amber-600" },
  cloudy: { icon: Cloud, label: "Cloudy", className: "text-stone-500" },
  overcast: { icon: Cloudy, label: "Overcast", className: "text-stone-600" },
  rain: { icon: CloudRain, label: "Rain", className: "text-sky-600" },
};

type Row = ForecastDay & { label: string; err: [number, number] };

function ForecastTooltip({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: Row }> }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <TooltipBox
      title={fmt.day(d.date)}
      rows={[
        { label: "ML forecast (p50)", value: fmt.kwh(d.predicted_kwh), color: CHART.ml },
        { label: "80% range", value: `${d.lower_kwh.toFixed(1)}–${d.upper_kwh.toFixed(1)} kWh` },
        { label: "Physics baseline", value: fmt.kwh(d.physics_kwh), color: CHART.physics },
        { label: "Cloud cover", value: `${d.cloud_cover_pct.toFixed(0)}%` },
        { label: "Irradiation (GHI)", value: `${d.ghi_kwh_m2.toFixed(2)} kWh/m²` },
      ]}
    />
  );
}

export function ForecastPanel({ system, modelId }: { system: SystemConfig; modelId: string }) {
  const [data, setData] = useState<ForecastResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.forecast(system, modelId));
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [system, modelId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <ErrorBox error={error} onRetry={load} />;
  if (!data) return <Spinner label="Fetching the 7-day weather forecast…" />;

  const rows: Row[] = data.days.map((d) => ({
    ...d,
    label: fmt.day(d.date),
    err: [d.predicted_kwh - d.lower_kwh, d.upper_kwh - d.predicted_kwh],
  }));
  const best = data.days.reduce((a, b) => (b.predicted_kwh > a.predicted_kwh ? b : a));
  const worst = data.days.reduce((a, b) => (b.predicted_kwh < a.predicted_kwh ? b : a));

  return (
    <div className={`space-y-5 transition-opacity ${loading ? "opacity-60" : ""}`}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Next 7 days" value={fmt.kwh(data.total_kwh, 0)} hint={`${system.capacity_kwp} kWp · ${system.location_name}`} />
        <Stat label="Daily average" value={fmt.kwh(data.total_kwh / data.days.length)} hint={`${(data.total_kwh / data.days.length / system.capacity_kwp).toFixed(2)} kWh/kWp`} />
        <Stat label="Best day" value={fmt.kwh(best.predicted_kwh)} hint={fmt.day(best.date)} />
        <Stat label="Weakest day" value={fmt.kwh(worst.predicted_kwh)} hint={`${fmt.day(worst.date)} · ${ICONS[worst.icon].label.toLowerCase()}`} />
      </div>

      <Card
        title="7-day generation forecast"
        subtitle={`Daily AC energy. Whiskers show the 80% prediction interval (p10–p90 quantile regression). Model: ${
          modelId === "sample" ? "sample dataset" : "your uploaded history"
        }.`}
        actions={
          <div className="flex gap-4">
            <LegendItem color={CHART.ml} label="ML forecast" />
            <LegendItem color={CHART.physics} label="Physics baseline (pvlib)" shape="line" />
          </div>
        }
      >
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 10, right: 8, bottom: 0, left: -8 }}>
              <CartesianGrid vertical={false} stroke={CHART.grid} />
              <XAxis dataKey="label" tick={CHART.axis} tickLine={false} axisLine={{ stroke: CHART.grid }} />
              <YAxis tick={CHART.axis} tickLine={false} axisLine={false} unit=" kWh" width={64} />
              <Tooltip content={<ForecastTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
              <Bar dataKey="predicted_kwh" name="ML forecast" fill={CHART.ml} radius={[4, 4, 0, 0]} maxBarSize={24}>
                <ErrorBar dataKey="err" width={10} strokeWidth={1.5} stroke="#44403c" direction="y" />
              </Bar>
              <Line
                dataKey="physics_kwh"
                name="Physics baseline"
                stroke={CHART.physics}
                strokeWidth={2}
                dot={{ r: 4, fill: CHART.physics, stroke: "#fff", strokeWidth: 2 }}
                activeDot={{ r: 5 }}
                type="monotone"
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Card>

      <Card title="Weather outlook" subtitle={`Open-Meteo forecast, ${data.timezone} time`}>
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
          {data.days.map((d) => {
            const { icon: Icon, label, className } = ICONS[d.icon];
            return (
              <li key={d.date} className="rounded-lg border border-stone-200 px-3 py-3 text-center">
                <div className="text-xs font-medium text-stone-500">{fmt.day(d.date)}</div>
                <Icon className={`mx-auto my-2 h-8 w-8 ${className}`} aria-hidden />
                <div className="text-xs text-stone-700">{label}</div>
                <div className="mt-1 text-xs tabular-nums text-stone-500">
                  {d.temp_min_c.toFixed(0)}° / {d.temp_max_c.toFixed(0)}°C
                </div>
                <div className="text-xs tabular-nums text-stone-500">☁ {d.cloud_cover_pct.toFixed(0)}%</div>
                <div className="mt-1.5 text-sm font-semibold tabular-nums text-stone-900">{d.predicted_kwh.toFixed(1)} kWh</div>
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
}
