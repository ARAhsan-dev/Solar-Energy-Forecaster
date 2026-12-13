/** Small presentational building blocks shared by the panels. */

import { AlertTriangle, FileUp, Loader2 } from "lucide-react";
import { useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { ApiError } from "../api";

export const CHART = {
  ml: "var(--series-ml)",
  actual: "var(--series-actual)",
  physics: "var(--series-physics)",
  grid: "var(--grid)",
  axis: { fontSize: 12, fill: "var(--axis-text)" },
};

export function Card({ title, subtitle, actions, children, className = "" }: {
  title?: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-xl border border-stone-200 bg-white p-5 shadow-sm ${className}`}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-base font-semibold text-stone-900">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-stone-500">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-lg border border-stone-200 bg-white px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-stone-900">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-stone-500">{hint}</div>}
    </div>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-10 text-sm text-stone-500" role="status">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : String(error);
  const details = error instanceof ApiError ? error.details : [];
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
        <div className="flex-1">
          <p className="font-medium">{message}</p>
          {details.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-5 font-mono text-xs">
              {details.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
          )}
        </div>
        {onRetry && (
          <button onClick={onRetry} className="rounded-md border border-red-300 px-2 py-1 text-xs font-medium hover:bg-red-100">
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function Button({ children, variant = "primary", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary";
}) {
  const style =
    variant === "primary"
      ? "bg-amber-500 text-stone-950 hover:bg-amber-400 disabled:bg-stone-200 disabled:text-stone-400"
      : "border border-stone-300 bg-white text-stone-700 hover:bg-stone-50 disabled:text-stone-400";
  return (
    <button
      {...props}
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-500 ${style} ${props.className ?? ""}`}
    >
      {children}
    </button>
  );
}

/** A drag-and-drop / click-to-browse CSV picker. */
export function FileDrop({ onFile, file, hint }: { onFile: (f: File) => void; file: File | null; hint?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  return (
    <button
      type="button"
      onClick={() => input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      className={`flex w-full flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed px-4 py-6 text-sm transition-colors ${
        dragging ? "border-amber-500 bg-amber-50" : "border-stone-300 hover:border-stone-400 hover:bg-stone-50"
      }`}
    >
      <FileUp className="h-5 w-5 text-stone-400" aria-hidden />
      <span className="font-medium text-stone-700">{file ? file.name : "Drop a CSV here or click to browse"}</span>
      <span className="text-xs text-stone-500">{hint ?? "Columns: date, kwh (one row per day)"}</span>
      <input
        ref={input}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = "";
        }}
      />
    </button>
  );
}

/** Legend swatch + label (identity is never colour alone: the label is always present). */
export function LegendItem({ color, label, shape = "square" }: { color: string; label: string; shape?: "square" | "line" }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-stone-600">
      {shape === "square" ? (
        <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} aria-hidden />
      ) : (
        <span className="h-0.5 w-4 rounded" style={{ background: color }} aria-hidden />
      )}
      {label}
    </span>
  );
}

/** Wrapper for Recharts tooltips. */
export function TooltipBox({ title, rows }: { title: string; rows: { label: string; value: string; color?: string }[] }) {
  return (
    <div className="min-w-44 rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-semibold text-stone-900">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-1.5 text-stone-600">
            {r.color && <span className="h-2 w-2 rounded-sm" style={{ background: r.color }} aria-hidden />}
            {r.label}
          </span>
          <span className="font-medium tabular-nums text-stone-900">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

export const fmt = {
  kwh: (v: number, digits = 1) => `${v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits })} kWh`,
  num: (v: number, digits = 0) => v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits }),
  pkr: (v: number) => `Rs ${Math.round(v).toLocaleString("en-PK")}`,
  pct: (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`,
  day: (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }),
  shortDate: (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
};
