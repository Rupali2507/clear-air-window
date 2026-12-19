import { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  MapPin,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

import { compareGrounds ,compareDemo} from "../services/api";

const MAX_GROUNDS = 4;
const NEAR_KM = 3;

const formatAge = (minutes) => {
  if (minutes === null || minutes === undefined) return "unknown time";
  const m = Math.round(minutes);
  if (m < 60) return `${m} min`;
  if (m < 24 * 60) {
    const h = Math.floor(m / 60);
    const rest = m % 60;
    return rest ? `${h} h ${rest} min` : `${h} h`;
  }
  const days = Math.floor(m / (24 * 60));
  return `${days} day${days > 1 ? "s" : ""}`;
};

const formatValue = (value) =>
  value === null || value === undefined ? "N/A" : Number(value).toFixed(1);

const formatHour = (h) => {
  const hour = h % 12 === 0 ? 12 : h % 12;
  return `${hour} ${h % 24 >= 12 ? "pm" : "am"}`;
};

const freshnessColor = (status) =>
  ({
    fresh: "text-emerald-400 bg-emerald-400/10",
    aging: "text-yellow-400 bg-yellow-400/10",
    stale: "text-orange-400 bg-orange-400/10",
    very_stale: "text-red-400 bg-red-400/10",
  })[status] || "text-gray-400 bg-gray-400/10";

const toneStyles = {
  good: "border-emerald-400/20 bg-emerald-400/10 text-emerald-300",
  warn: "border-yellow-400/20 bg-yellow-400/10 text-yellow-300",
  bad: "border-red-400/20 bg-red-400/10 text-red-300",
};

// Plain-language description of the evidence behind a ground.
function describeEvidence(station) {
  if (!station) {
    return { tone: "bad", text: "No usable PM2.5 evidence for this ground." };
  }
  const age = formatAge(station.age_minutes ?? station.pm25?.age_minutes);
  const distance = formatValue(station.distance_km);
  const old = ["stale", "very_stale"].includes(station.freshness);
  const near = station.distance_km <= NEAR_KM;

  if (near && !old) {
    return {
      tone: "good",
      text: `Measured nearby: station ${distance} km away, last reported ${age} ago.`,
    };
  }
  return {
    tone: old ? "bad" : "warn",
    text: `Estimated from a station ${distance} km away, last reported ${age} ago.`,
  };
}

function LocationPicker({ onPick, disabled }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const boxRef = useRef(null);

  useEffect(() => {
    const onClickOutside = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setResults([]);
      setMessage("");
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const response = await fetch(
          `https://photon.komoot.io/api/?q=${encodeURIComponent(q)}&limit=5`,
          { signal: controller.signal }
        );
        if (!response.ok) throw new Error("Location search failed.");
        const data = await response.json();
        setResults(data.features || []);
        setMessage(data.features?.length ? "" : "No matching locations.");
      } catch (err) {
        if (err.name !== "AbortError") setMessage("Location search failed.");
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  const labelOf = (feature) => {
    const p = feature.properties;
    return (
      [p.name, p.city, p.state, p.country]
        .filter(Boolean)
        .filter((v, i, a) => a.indexOf(v) === i)
        .join(", ") || "Unnamed location"
    );
  };

  const pick = (feature) => {
    const [longitude, latitude] = feature.geometry.coordinates;
    onPick({ name: labelOf(feature), latitude, longitude });
    setQuery("");
    setResults([]);
    setOpen(false);
  };

  return (
    <div className="relative" ref={boxRef}>
      <div className="relative">
        <input
          type="text"
          value={query}
          disabled={disabled}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          autoComplete="off"
          placeholder={
            disabled
              ? `Maximum of ${MAX_GROUNDS} grounds reached`
              : "Search a ground, area or city to add..."
          }
          className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 text-white outline-none focus:border-emerald-400 disabled:opacity-50"
        />
        <div className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2">
          {searching ? (
            <RefreshCw size={18} className="animate-spin text-emerald-400" />
          ) : (
            <Search size={18} className="text-gray-400" />
          )}
        </div>
      </div>

      {open && message && (
        <p className="mt-2 text-xs text-gray-400">{message}</p>
      )}

      {open && results.length > 0 && (
        <div className="absolute z-50 mt-2 max-h-64 w-full overflow-y-auto rounded-xl border border-white/10 bg-[#171b24] shadow-2xl">
          {results.map((feature, index) => (
            <button
              key={`${feature.geometry.coordinates.join(",")}-${index}`}
              type="button"
              onClick={() => pick(feature)}
              className="flex w-full items-center gap-3 border-b border-white/5 px-4 py-3 text-left text-sm text-gray-300 last:border-0 hover:bg-white/10"
            >
              <MapPin size={17} className="shrink-0 text-emerald-400" />
              {labelOf(feature)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function WindowInfo({ window: w }) {
  if (!w || w.status === "unavailable") {
    return (
      <p className="text-sm text-gray-400">
        Time-of-day pattern is unavailable right now.
      </p>
    );
  }
  if (w.status !== "ok" || !w.best_window) {
    return (
      <p className="text-sm text-gray-400">
        Not enough stored history yet ({w.days_of_history ?? 0} day
        {w.days_of_history === 1 ? "" : "s"} collected; about 5 are needed for
        a time-of-day pattern).
      </p>
    );
  }
  const best = w.best_window;
  return (
    <div>
      <p className="text-sm text-gray-300">
        Usually lowest PM2.5 between{" "}
        <span className="font-semibold text-emerald-400">
          {formatHour(best.start_hour)} and {formatHour(best.end_hour)}
        </span>{" "}
        (typical {formatValue(best.median)} µg/m³).
      </p>
      <p className="mt-1 text-xs text-gray-500">
        Based on the past {w.days_of_history} days of readings at this
        station. A past pattern, not a forecast.
      </p>
    </div>
  );
}

function GroundResult({ ground }) {
  if (ground.status === "skipped" || ground.status === "error") {
    return (
      <div className="rounded-2xl border border-white/10 bg-[#171b24] p-5">
        <h4 className="font-semibold">{ground.ground_name}</h4>
        <p className="mt-3 text-sm text-orange-300">
          {ground.reason || "This ground could not be compared."}
        </p>
      </div>
    );
  }

  const evidence = ground.evidence_station;
  const nearest = ground.nearest_station;
  const evidenceInfo = describeEvidence(evidence);
  const differs =
    nearest && evidence && nearest.station_id !== evidence.station_id;

  return (
    <div className="rounded-2xl border border-white/10 bg-[#171b24] p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h4 className="text-lg font-semibold">{ground.ground_name}</h4>
        {ground.status === "partial" && (
          <span className="rounded-full bg-yellow-400/10 px-3 py-1 text-xs text-yellow-300">
            Partial data
          </span>
        )}
      </div>

      <p className="mt-1 text-xs text-gray-500">
        {ground.stations_found} stations found · {ground.stations_compared}{" "}
        compared
      </p>

      <div
        className={`mt-4 rounded-xl border p-4 text-sm ${toneStyles[evidenceInfo.tone]}`}
      >
        {evidenceInfo.text}
      </div>

      {evidence && (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl bg-white/5 p-4">
            <p className="text-xs text-gray-400">Evidence station</p>
            <p className="mt-1 text-sm font-medium">{evidence.station_name}</p>
            <p className="mt-2 text-2xl font-bold text-white">
              {formatValue(evidence.pm25?.value)}
              <span className="ml-1 text-xs font-normal text-gray-400">
                µg/m³ PM2.5
              </span>
            </p>
            <p
              className="mt-1 flex items-center gap-1 text-xs text-gray-400"
              title={
                evidence.pm25?.observed_at
                  ? new Date(evidence.pm25.observed_at).toLocaleString()
                  : ""
              }
            >
              <Clock size={13} />
              last reported {formatAge(evidence.age_minutes)} ago
            </p>
          </div>

          <div className="rounded-xl bg-white/5 p-4">
            <p className="text-xs text-gray-400">Best time of day</p>
            <div className="mt-2">
              <WindowInfo window={evidence.window} />
            </div>
          </div>
        </div>
      )}

      {differs && (
        <p className="mt-4 rounded-xl border border-white/10 bg-white/[0.03] p-3 text-xs leading-5 text-gray-400">
          The closest station ({nearest.station_name},{" "}
          {formatValue(nearest.distance_km)} km) is not the evidence station.{" "}
          {nearest.pm25
            ? `Its reading was reported ${formatAge(nearest.age_minutes)} ago and scored lower for reliability.`
            : "It has no PM2.5 reading."}
        </p>
      )}

      {(ground.warnings || []).map((warning, i) => (
        <p key={i} className="mt-3 text-xs text-orange-300">
          {warning}
        </p>
      ))}

      {ground.stations?.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer text-sm text-gray-400">
            All {ground.stations.length} compared stations
          </summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[480px] text-left text-xs">
              <thead className="border-b border-white/10 text-gray-500">
                <tr>
                  <th className="px-2 py-2">Station</th>
                  <th className="px-2 py-2">Distance</th>
                  <th className="px-2 py-2">PM2.5</th>
                  <th className="px-2 py-2">Last reported</th>
                </tr>
              </thead>
              <tbody>
                {ground.stations.map((s) => (
                  <tr key={s.station_id} className="border-b border-white/5">
                    <td className="px-2 py-2">{s.station_name}</td>
                    <td className="px-2 py-2">
                      {formatValue(s.distance_km)} km
                    </td>
                    <td className="px-2 py-2">{formatValue(s.pm25?.value)}</td>
                    <td className="px-2 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 ${freshnessColor(s.freshness)}`}
                      >
                        {s.freshness}
                      </span>
                      <span className="ml-2 text-gray-500">
                        {formatAge(s.age_minutes)} ago
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
const confidenceTone = {
  High: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300",
  Medium: "border-yellow-400/30 bg-yellow-400/10 text-yellow-300",
  Low: "border-red-400/30 bg-red-400/10 text-red-300",
};
const bandTone = {
  good: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300",
  satisfactory: "border-lime-400/30 bg-lime-400/10 text-lime-300",
  moderate: "border-yellow-400/30 bg-yellow-400/10 text-yellow-300",
  poor: "border-orange-400/30 bg-orange-400/10 text-orange-300",
  very_poor: "border-red-400/30 bg-red-400/10 text-red-300",
  severe: "border-purple-400/30 bg-purple-400/10 text-purple-300",
};
function DecisionCard({ decision }) {
  if (!decision) return null;

  const rec = decision.recommended;
  const ranking = (decision.ranking || []).filter((e) => e.usable);
  const raise = ranking.find(
    (e) => e.ground_name === rec?.ground_name
  )?.would_raise_confidence;

  return (
    <div className="rounded-2xl border border-emerald-400/20 bg-[#171b24] p-6">
      <p className="text-xs uppercase tracking-[0.2em] text-emerald-400">
        {decision.status === "recommended"
          ? "Recommendation"
          : decision.status === "tentative"
          ? "Tentative recommendation"
          : "No recommendation"}
      </p>

      <h3 className="mt-2 text-2xl font-bold leading-snug">
        {decision.headline}
      </h3>

      {rec && (
        <span
          className={`mt-3 inline-block rounded-full border px-3 py-1 text-xs font-semibold ${
            confidenceTone[rec.confidence]
          }`}
        >
          {rec.confidence} confidence
        </span>
      )}

      {ranking.length > 0 && (
        <ol className="mt-5 space-y-3">
          {ranking.map((e) => (
            <li
              key={e.ground_name}
              className="rounded-xl border border-white/10 bg-white/[0.03] p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-semibold">
                  {e.rank}. {e.ground_name}
                </p>
                <span
                  className={`rounded-full border px-2 py-0.5 text-xs ${
                    confidenceTone[e.confidence]
                  }`}
                >
                  {e.confidence}
                </span>
              </div>
              <p className="mt-1 text-xs text-gray-400">
                {formatValue(e.current_value)} µg/m³ now ·{" "}
                {formatValue(e.distance_km)} km, reported{" "}
                {formatAge(e.age_minutes)} ago
                {e.band && (
                  <p className="mt-2 text-xs">
                    <span
                      className={`rounded-full border px-2 py-0.5 ${
                        bandTone[e.band.key]
                      }`}
                    >
                      {e.band.label}
                    </span>
                    <span className="ml-2 text-gray-400">{e.band.note}</span>
                  </p>
              )}
                {e.station_name}, {formatValue(e.distance_km)} km, reported{" "}
                {formatAge(e.age_minutes)} ago
              </p>
              <p className="mt-1 text-xs text-gray-500">
                Evidence: {e.confidence_reasons.join("; ")}.
              </p>
              {e.note && (
                <p className="mt-2 text-xs text-orange-300">{e.note}</p>
              )}
            </li>
          ))}
        </ol>
      )}

      {raise?.length > 0 && (
        <p className="mt-4 text-xs text-gray-400">
          What would raise confidence: {raise.join("; ")}.
        </p>
      )}

      <ul className="mt-4 space-y-1">
        {(decision.caveats || []).map((c, i) => (
          <li key={i} className="text-xs text-gray-500">
            • {c}
          </li>
        ))}
      </ul>
    </div>
  );
}
export default function GroundCompare() {
  const [grounds, setGrounds] = useState([]);
  const [radius, setRadius] = useState("10000");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const nextId = useRef(1);

  const addGround = (place) => {
    setGrounds((prev) => {
      if (prev.length >= MAX_GROUNDS) return prev;
      const duplicate = prev.some(
        (g) =>
          g.latitude === place.latitude && g.longitude === place.longitude
      );
      if (duplicate) return prev;
      return [...prev, { id: nextId.current++, ...place }];
    });
    setResult(null);
  };

  const renameGround = (id, name) =>
    setGrounds((prev) => prev.map((g) => (g.id === id ? { ...g, name } : g)));

  const removeGround = (id) => {
    setGrounds((prev) => prev.filter((g) => g.id !== id));
    setResult(null);
  };

  const handleCompare = async () => {
    setLoading(true);
    setError("");
    setResult(null);

    try {
      const data = await compareGrounds(
        grounds.map((g) => ({
          ground_name: g.name.trim() || "Unnamed ground",
          latitude: Number(g.latitude),
          longitude: Number(g.longitude),
          radius: Number(radius),
        }))
      );
      setResult(data);
    } catch (err) {
      setError(
        err.response?.data?.error ||
          err.response?.data?.detail ||
          err.message ||
          "Something went wrong. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };
  const handleDemo = async () => {
    setLoading(true);
    setError("");
    setResult(null);

    try {
      setResult(await compareDemo());
    } catch (err) {
      setError(
        err.response?.data?.error ||
          err.response?.data?.detail ||
          err.message ||
          "Something went wrong. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="space-y-6">
      <div className="rounded-2xl border border-white/10 bg-[#171b24] p-5">
        <div className="mb-5 flex items-center gap-3">
          <div className="rounded-lg bg-emerald-400/10 p-2">
            <MapPin className="text-emerald-400" />
          </div>
          <div>
            <h3 className="font-semibold">Compare grounds</h3>
                     
            <p className="text-sm text-gray-400">
              Add up to {MAX_GROUNDS} grounds you could practise at. Each is
              checked against its own nearby stations.
            </p>
          </div>
        </div>

        <LocationPicker
          onPick={addGround}
          disabled={grounds.length >= MAX_GROUNDS}
        />

        {grounds.length > 0 && (
          <ul className="mt-4 space-y-2">
            {grounds.map((g) => (
              <li
                key={g.id}
                className="flex items-center gap-3 rounded-xl border border-white/10 bg-[#0c1018] px-3 py-2"
              >
                <MapPin size={16} className="shrink-0 text-emerald-400" />
                <input
                  value={g.name}
                  onChange={(e) => renameGround(g.id, e.target.value)}
                  aria-label="Ground name"
                  className="min-w-0 flex-1 bg-transparent text-sm outline-none"
                />
                <button
                  type="button"
                  onClick={() => removeGround(g.id)}
                  aria-label={`Remove ${g.name}`}
                  className="text-gray-500 hover:text-white"
                >
                  <X size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className="mt-5 flex flex-wrap items-end gap-4">
          <div>
            <label className="mb-2 block text-sm text-gray-400">
              Station search radius
            </label>
            <select
              value={radius}
              onChange={(e) => setRadius(e.target.value)}
              className="rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 outline-none focus:border-emerald-400"
            >
              <option value="5000">5 km</option>
              <option value="10000">10 km</option>
              <option value="15000">15 km</option>
              <option value="25000">25 km</option>
            </select>
          </div>

          <button
            type="button"
            onClick={handleCompare}
            disabled={loading || grounds.length === 0}
            className="flex items-center justify-center gap-2 rounded-xl bg-emerald-400 px-6 py-3 font-semibold text-[#0c1018] transition hover:bg-emerald-300 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? (
              <>
                <RefreshCw className="animate-spin" size={18} />
                Comparing grounds...
              </>
            ) : (
              <>
                <Activity size={18} />
                Compare {grounds.length || ""} ground
                {grounds.length === 1 ? "" : "s"}
              </>
            )}
          </button>
           <button
            type="button"
            onClick={handleDemo}
            disabled={loading}
            className="rounded-xl border border-white/10 px-5 py-3 text-sm text-gray-300 transition hover:text-white disabled:opacity-50"
          >
            Load demo scenario
          </button>
        </div>

        {grounds.length === 1 && (
          <p className="mt-3 text-xs text-gray-500">
            Add at least one more ground to compare them side by side.
          </p>
        )}
      </div>

      {error && (
        <div className="flex items-start gap-3 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-red-300">
          <AlertTriangle className="mt-1 shrink-0" />
          <div>
            <p className="font-semibold">Request failed</p>
            <p className="mt-1 text-sm">{error}</p>
          </div>
        </div>
      )}

      {result && (
        <>
                   {result.demo && (
            <div className="rounded-xl border border-yellow-400/30 bg-yellow-400/10 p-4 text-sm text-yellow-200">
              {result.notice}
            </div>
          )}
                      {result.demo
              ? "Demo scenario"
              : `Compared ${result.grounds.length} ground${
                  result.grounds.length === 1 ? "" : "s"
                } in ${result.request?.elapsed_seconds}s`}
          
                    <DecisionCard decision={result.decision} />
          <div className="grid gap-5 lg:grid-cols-2">
            {result.grounds.map((ground, i) => (
              <GroundResult key={`${ground.ground_name}-${i}`} ground={ground} />
            ))}
          </div>

          <p className="text-xs text-gray-500">
            Readings are raw PM2.5 concentrations in µg/m³, not AQI. Stations do
            not measure the air at the ground itself, and time-of-day patterns
            come from past readings, not a forecast.
          </p>
        </>
      )}
    </section>
  );
}