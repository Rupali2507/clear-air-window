import { useState } from "react";
import {
  MapPin,
  Wind,
  Activity,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Database,
  Gauge,
} from "lucide-react";

import { compareGround } from "./services/api";
import StationMap from "./components/StationMap";

function App() {
  const [form, setForm] = useState({
    ground_name: "Test Cricket Ground",
    latitude: "25.615",
    longitude: "85.142",
    radius: "25000",
  });

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
  };

  const handleCompare = async (e) => {
    e.preventDefault();

    setLoading(true);
    setError("");
    setResult(null);

    try {
      const response = await compareGround({
        ground_name: form.ground_name,
        latitude: Number(form.latitude),
        longitude: Number(form.longitude),
        radius: Number(form.radius),
      });

      let data = response;

      if (response?.body) {
        data =
          typeof response.body === "string"
            ? JSON.parse(response.body)
            : response.body;
      }

      if (response?.statusCode >= 400) {
        throw new Error(data?.error || "Unable to compare stations.");
      }

      setResult(data);
    } catch (err) {
      setError(
        err.response?.data?.message ||
          err.message ||
          "Something went wrong. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  const pollutionRanking = result?.pollution_ranking || [];
  const reliabilityRanking = result?.reliability_ranking || [];

  const getFreshnessColor = (status) => {
    switch (status) {
      case "fresh":
        return "text-emerald-400 bg-emerald-400/10";
      case "aging":
        return "text-yellow-400 bg-yellow-400/10";
      case "stale":
        return "text-orange-400 bg-orange-400/10";
      default:
        return "text-red-400 bg-red-400/10";
    }
  };

  const formatValue = (value) =>
    value === null || value === undefined
      ? "N/A"
      : Number(value).toFixed(1);

  const Card = ({ children, className = "" }) => (
    <div
      className={`rounded-2xl border border-white/10 bg-[#171b24] p-5 ${className}`}
    >
      {children}
    </div>
  );

  return (
    <div className="min-h-screen bg-[#0c1018] text-white">

      {/* Navbar */}
      <nav className="border-b border-white/10 px-6 py-5">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="rounded-xl bg-emerald-400/10 p-2">
              <Wind className="text-emerald-400" size={25} />
            </div>

            <div>
              <h1 className="text-xl font-bold tracking-tight">
                Clear Air Window
              </h1>
              <p className="text-xs text-gray-400">
                Evidence-based outdoor activity intelligence
              </p>
            </div>
          </div>

          <span className="rounded-full border border-emerald-400/20 bg-emerald-400/10 px-3 py-1 text-xs text-emerald-400">
            LIVE DATA INTEGRATION
          </span>
        </div>
      </nav>

      <main className="mx-auto max-w-7xl space-y-8 px-6 py-10">

        {/* Hero */}
        <section>
          <p className="mb-3 text-sm font-medium uppercase tracking-[0.2em] text-emerald-400">
            Make informed outdoor decisions
          </p>

          <h2 className="max-w-3xl text-4xl font-bold leading-tight md:text-5xl">
            Find a better
            <span className="text-emerald-400"> air window.</span>
          </h2>

          <p className="mt-4 max-w-2xl leading-7 text-gray-400">
            Compare nearby air quality monitoring stations, understand
            pollution levels and evaluate the reliability of available evidence
            before planning outdoor activities.
          </p>
        </section>

        {/* Ground Configuration */}
        <Card>
          <div className="mb-6 flex items-center gap-3">
            <div className="rounded-lg bg-emerald-400/10 p-2">
              <MapPin className="text-emerald-400" />
            </div>

            <div>
              <h3 className="font-semibold">Ground Configuration</h3>
              <p className="text-sm text-gray-400">
                Enter the location you want to evaluate.
              </p>
            </div>
          </div>

          <form onSubmit={handleCompare}>
            <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">

              <div className="lg:col-span-2">
                <label className="mb-2 block text-sm text-gray-400">
                  Ground name
                </label>

                <input
                  required
                  name="ground_name"
                  value={form.ground_name}
                  onChange={handleChange}
                  className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 outline-none focus:border-emerald-400"
                  placeholder="Enter ground name"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">
                  Latitude
                </label>

                <input
                  required
                  type="number"
                  step="any"
                  name="latitude"
                  value={form.latitude}
                  onChange={handleChange}
                  className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 outline-none focus:border-emerald-400"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">
                  Longitude
                </label>

                <input
                  required
                  type="number"
                  step="any"
                  name="longitude"
                  value={form.longitude}
                  onChange={handleChange}
                  className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 outline-none focus:border-emerald-400"
                />
              </div>

              <div>
                <label className="mb-2 block text-sm text-gray-400">
                  Search radius
                </label>

                <select
                  name="radius"
                  value={form.radius}
                  onChange={handleChange}
                  className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 outline-none focus:border-emerald-400"
                >
                  <option value="5000">5 km</option>
                  <option value="10000">10 km</option>
                  <option value="15000">15 km</option>
                  <option value="25000">25 km</option>
                  <option value="50000">50 km</option>
                </select>
              </div>

            </div>

            <button
              type="submit"
              disabled={loading}
              className="mt-6 flex items-center justify-center gap-2 rounded-xl bg-emerald-400 px-6 py-3 font-semibold text-[#0c1018] transition hover:bg-emerald-300 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {loading ? (
                <>
                  <RefreshCw className="animate-spin" size={18} />
                  Comparing stations...
                </>
              ) : (
                <>
                  <Activity size={18} />
                  Compare Air Quality
                </>
              )}
            </button>
          </form>
        </Card>

        {/* Error */}
        {error && (
          <div className="flex items-start gap-3 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-red-300">
            <AlertTriangle className="mt-1 shrink-0" />

            <div>
              <p className="font-semibold">Comparison failed</p>
              <p className="mt-1 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* Results */}
        {result && (
          <section className="space-y-6">

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">
                  Comparison Results
                </h3>

                <p className="mt-1 text-sm text-gray-400">
                  {result.ground_name} · {result.stations_found} stations found
                </p>
              </div>

              <span className="flex items-center gap-2 rounded-full bg-emerald-400/10 px-3 py-2 text-sm text-emerald-400">
                <CheckCircle2 size={16} />
                Analysis completed
              </span>
            </div>

            {/* Summary Cards */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">

              <Card>
                <div className="flex items-center justify-between">
                  <p className="text-sm text-gray-400">Stations found</p>
                  <Database className="text-emerald-400" />
                </div>

                <p className="mt-4 text-3xl font-bold">
                  {result.stations_found ?? 0}
                </p>

                <p className="mt-1 text-xs text-gray-500">
                  Nearby monitoring stations
                </p>
              </Card>

              <Card>
                <div className="flex items-center justify-between">
                  <p className="text-sm text-gray-400">Stations compared</p>
                  <Activity className="text-blue-400" />
                </div>

                <p className="mt-4 text-3xl font-bold">
                  {result.stations_compared ?? 0}
                </p>

                <p className="mt-1 text-xs text-gray-500">
                  Successfully evaluated
                </p>
              </Card>

              <Card>
                <div className="flex items-center justify-between">
                  <p className="text-sm text-gray-400">Search radius</p>
                  <Gauge className="text-purple-400" />
                </div>

                <p className="mt-4 text-3xl font-bold">
                  {Number(form.radius) / 1000} km
                </p>

                <p className="mt-1 text-xs text-gray-500">
                  Around selected ground
                </p>
              </Card>

            </div>

            {/* FULL WIDTH MAP - OUTSIDE SUMMARY GRID */}
            <Card className="w-full">
              <h3 className="mb-2 text-lg font-semibold">
                Monitoring Station Map
              </h3>

              <p className="mb-5 text-sm text-gray-400">
                Explore the selected ground and nearby monitoring stations.
              </p>

              <StationMap
                groundCoordinates={result.ground_coordinates}
                stations={reliabilityRanking}
              />
            </Card>

            {/* Pollution Ranking */}
            <Card>
              <div className="mb-5">
                <h3 className="text-lg font-semibold">
                  Pollution Ranking
                </h3>

                <p className="mt-1 text-sm text-gray-400">
                  Stations ordered by PM2.5 concentration, lowest first.
                </p>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[650px] text-left text-sm">
                  <thead className="border-b border-white/10 text-gray-400">
                    <tr>
                      <th className="px-3 py-3">Station</th>
                      <th className="px-3 py-3">Distance</th>
                      <th className="px-3 py-3">PM2.5</th>
                      <th className="px-3 py-3">PM10</th>
                      <th className="px-3 py-3">Freshness</th>
                    </tr>
                  </thead>

                  <tbody>
                    {pollutionRanking.map((station, index) => (
                      <tr
                        key={station.station_id}
                        className="border-b border-white/5 transition hover:bg-white/[0.03]"
                      >
                        <td className="px-3 py-4">
                          <div className="flex items-center gap-3">
                            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white/5 text-xs text-gray-400">
                              {index + 1}
                            </span>

                            <span className="font-medium">
                              {station.station_name}
                            </span>
                          </div>
                        </td>

                        <td className="px-3 py-4 text-gray-300">
                          {formatValue(station.distance_km)} km
                        </td>

                        <td className="px-3 py-4 font-semibold text-white">
                          {formatValue(station.pollution?.pm25?.value)}
                        </td>

                        <td className="px-3 py-4 text-gray-300">
                          {formatValue(station.pollution?.pm10?.value)}
                        </td>

                        <td className="px-3 py-4">
                          <span
                            className={`rounded-full px-3 py-1 text-xs ${getFreshnessColor(
                              station.pollution?.pm25?.freshness
                            )}`}
                          >
                            {station.pollution?.pm25?.freshness || "Unknown"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <p className="mt-4 text-xs text-gray-500">
                PM2.5 and PM10 values are raw concentrations in µg/m³, not AQI.
                A lower reading does not establish that a ground is safe.
              </p>
            </Card>

            {/* Reliability Ranking */}
            <Card>
              <div className="mb-5">
                <h3 className="text-lg font-semibold">
                  Data Reliability
                </h3>

                <p className="mt-1 text-sm text-gray-400">
                  A heuristic assessment of distance, freshness and PM2.5
                  availability. Scores are not probabilities.
                </p>
              </div>

              <div className="space-y-5">
                {reliabilityRanking.map((station) => {
                  const score =
                    station.data_reliability?.confidence?.confidence_score ?? 0;

                  return (
                    <div key={station.station_id}>
                      <div className="mb-2 flex flex-wrap justify-between gap-2">
                        <span className="text-sm font-medium">
                          {station.station_name}
                        </span>

                        <span className="text-sm text-emerald-400">
                          {formatValue(score)} / 100 ·{" "}
                          {station.data_reliability?.confidence
                            ?.confidence_label || "Unknown"}
                        </span>
                      </div>

                      <div className="h-2 overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full rounded-full bg-emerald-400"
                          style={{
                            width: `${Math.max(0, Math.min(100, score))}%`,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </Card>

            {/* Data Warning */}
            <div className="flex gap-3 rounded-2xl border border-orange-400/20 bg-orange-400/10 p-5">
              <AlertTriangle className="mt-1 shrink-0 text-orange-400" />

              <div>
                <h4 className="font-semibold text-orange-300">
                  Check observation freshness
                </h4>

                <p className="mt-1 text-sm leading-6 text-gray-300">
                  Nearby monitoring stations may not represent conditions at
                  the exact ground. Always check individual observation
                  timestamps and freshness before making an outdoor activity
                  decision. This comparison does not certify a location as
                  safe.
                </p>
              </div>
            </div>

          </section>
        )}

        {/* Initial State */}
        {!result && !loading && !error && (
          <div className="rounded-2xl border border-dashed border-white/10 py-16 text-center">
            <Wind className="mx-auto mb-4 text-emerald-400" size={42} />

            <h3 className="text-xl font-semibold">
              Ready to evaluate your ground?
            </h3>

            <p className="mt-2 text-sm text-gray-400">
              Enter the ground coordinates above to discover nearby monitoring
              stations.
            </p>
          </div>
        )}

        {/* Footer */}
        <footer className="border-t border-white/10 py-6 text-center text-xs text-gray-500">
          Clear Air Window · Powered by OpenAQ and AWS
          <br />
          Monitoring data is indicative and does not replace official health
          advisories.
        </footer>

      </main>
    </div>
  );
}

export default App;