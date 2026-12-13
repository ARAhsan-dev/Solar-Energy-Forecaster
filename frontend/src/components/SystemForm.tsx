import { MapPin, RotateCcw, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { api, DEFAULT_SYSTEM, type GeocodeResult, type SystemConfig } from "../api";
import { Button, Card } from "./ui";

interface Props {
  system: SystemConfig;
  onApply: (system: SystemConfig) => void;
}

type NumericField = Exclude<keyof SystemConfig, "location_name">;

const FIELDS: { key: NumericField; label: string; unit: string; min: number; max: number; step: number; help: string }[] = [
  { key: "capacity_kwp", label: "System size", unit: "kWp", min: 0.5, max: 1000, step: 0.1, help: "DC nameplate of all panels" },
  { key: "tilt_deg", label: "Panel tilt", unit: "°", min: 0, max: 90, step: 1, help: "0 = flat, 90 = vertical" },
  { key: "azimuth_deg", label: "Azimuth", unit: "°", min: 0, max: 360, step: 1, help: "180 = facing south" },
  { key: "losses_pct", label: "System losses", unit: "%", min: 0, max: 50, step: 0.5, help: "Dust, wiring, mismatch" },
  { key: "inverter_efficiency_pct", label: "Inverter efficiency", unit: "%", min: 80, max: 100, step: 0.5, help: "From the datasheet" },
];

/** Location search + PV system parameters. Changes apply on "Update forecast". */
export function SystemForm({ system, onApply }: Props) {
  const [draft, setDraft] = useState<SystemConfig>(system);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);

  useEffect(() => setDraft(system), [system]);

  // Debounced city search.
  useEffect(() => {
    if (query.trim().length < 2) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setSearching(true);
      setSearchError(null);
      try {
        const found = await api.geocode(query.trim());
        setResults(found);
        if (found.length === 0) setSearchError("No places found.");
      } catch (e) {
        setSearchError(e instanceof Error ? e.message : "Search failed");
      } finally {
        setSearching(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [query]);

  const pick = (r: GeocodeResult) => {
    setDraft({
      ...draft,
      location_name: [r.name, r.admin1, r.country].filter(Boolean).join(", "),
      latitude: Number(r.latitude.toFixed(4)),
      longitude: Number(r.longitude.toFixed(4)),
    });
    setQuery("");
    setResults([]);
  };

  const invalid = FIELDS.find((f) => !(draft[f.key] >= f.min && draft[f.key] <= f.max));
  const coordsInvalid = !(Math.abs(draft.latitude) <= 90 && Math.abs(draft.longitude) <= 180);
  const dirty = JSON.stringify(draft) !== JSON.stringify(system);

  return (
    <Card title="Your solar system" subtitle="Location and panel details">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid && !coordsInvalid) onApply(draft);
        }}
      >
        <div className="relative">
          <label htmlFor="city" className="mb-1 block text-xs font-medium text-stone-600">
            Search city
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-stone-400" aria-hidden />
            <input
              id="city"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. Karachi, Islamabad, Multan"
              autoComplete="off"
              className="w-full rounded-lg border border-stone-300 py-2 pl-8 pr-3 text-sm focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-200"
            />
          </div>
          {(results.length > 0 || searchError || searching) && query.trim().length >= 2 && (
            <ul className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded-lg border border-stone-200 bg-white py-1 text-sm shadow-lg">
              {searching && <li className="px-3 py-2 text-stone-500">Searching…</li>}
              {!searching && searchError && <li className="px-3 py-2 text-stone-500">{searchError}</li>}
              {!searching &&
                results.map((r) => (
                  <li key={`${r.latitude},${r.longitude}`}>
                    <button
                      type="button"
                      onClick={() => pick(r)}
                      className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-amber-50"
                    >
                      <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-stone-400" aria-hidden />
                      <span>
                        <span className="font-medium">{r.name}</span>
                        <span className="text-stone-500"> {[r.admin1, r.country].filter(Boolean).join(", ")}</span>
                      </span>
                    </button>
                  </li>
                ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg bg-stone-50 px-3 py-2 text-sm">
          <div className="flex items-center gap-1.5 font-medium text-stone-800">
            <MapPin className="h-3.5 w-3.5 text-amber-600" aria-hidden /> {draft.location_name}
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {(["latitude", "longitude"] as const).map((key) => (
              <label key={key} className="text-xs text-stone-600">
                {key === "latitude" ? "Latitude" : "Longitude"}
                <input
                  type="number"
                  step="0.0001"
                  value={draft[key]}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.valueAsNumber, location_name: "Custom location" })}
                  className="mt-0.5 w-full rounded-md border border-stone-300 bg-white px-2 py-1 text-sm tabular-nums focus:border-amber-500 focus:outline-none"
                />
              </label>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          {FIELDS.map((f) => (
            <label key={f.key} className="text-xs font-medium text-stone-600" title={f.help}>
              {f.label}
              <div className="relative mt-1">
                <input
                  type="number"
                  min={f.min}
                  max={f.max}
                  step={f.step}
                  value={Number.isNaN(draft[f.key]) ? "" : draft[f.key]}
                  onChange={(e) => setDraft({ ...draft, [f.key]: e.target.valueAsNumber })}
                  className="w-full rounded-lg border border-stone-300 py-1.5 pl-2.5 pr-10 text-sm tabular-nums text-stone-900 focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-200"
                />
                <span className="pointer-events-none absolute right-2.5 top-1.5 text-sm text-stone-400">{f.unit}</span>
              </div>
              <span className="mt-0.5 block font-normal text-stone-400">{f.help}</span>
            </label>
          ))}
        </div>

        {(invalid || coordsInvalid) && (
          <p className="text-xs text-red-700" role="alert">
            {invalid ? `${invalid.label} must be between ${invalid.min} and ${invalid.max} ${invalid.unit}.` : "Coordinates are out of range."}
          </p>
        )}

        <div className="flex gap-2">
          <Button type="submit" disabled={!!invalid || coordsInvalid || !dirty} className="flex-1">
            {dirty ? "Update forecast" : "Up to date"}
          </Button>
          <Button type="button" variant="secondary" onClick={() => onApply(DEFAULT_SYSTEM)} title="Reset to Lahore, 4 kWp">
            <RotateCcw className="h-4 w-4" aria-hidden />
            <span className="sr-only">Reset to defaults</span>
          </Button>
        </div>
      </form>
    </Card>
  );
}
