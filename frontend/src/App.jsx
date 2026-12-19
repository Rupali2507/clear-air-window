import { useEffect, useRef, useState } from "react";
import {
  MapPin,
  Wind,
  Activity,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Database,
  Gauge,
  Search,
} from "lucide-react";
import GroundCompare from "./components/GroundCompare";
import { compareGround } from "./services/api";
import StationMap from "./components/StationMap";

// Defined outside App so React does not remount it (and every input inside it)
// on each re-render. Defining it inside App caused the search box to lose focus
// after every typed character.
const Card = ({ children, className = "" }) => (
  <div
    className={`rounded-2xl border border-white/10 bg-[#171b24] p-5 ${className}`}
  >
    {children}
  </div>
);

// Shown when the search box is focused but empty.
const POPULAR_LOCATIONS = [
  "Delhi, India",
  "Mumbai, Maharashtra, India",
  "Bengaluru, Karnataka, India",
  "Kolkata, West Bengal, India",
  "Chennai, Tamil Nadu, India",
  "Patna, Bihar, India",
];

// Defined outside App so it is not remounted on every render (which would
// drop keyboard focus from the heading button after each sort).
function SortHeader({ label, sortKey, sort, onToggle }) {
  const active = sort.key === sortKey;

  return (
    <th
      className="px-3 py-3"
      aria-sort={
        active ? (sort.direction === "asc" ? "ascending" : "descending") : "none"
      }
    >
      <button
        type="button"
        onClick={() => onToggle(sortKey)}
        className={`flex items-center gap-1 hover:text-white ${
          active ? "text-white" : ""
        }`}
      >
        {label}
        <span className="text-xs">
          {active ? (sort.direction === "asc" ? "▲" : "▼") : ""}
        </span>
      </button>
    </th>
  );
}

function App() {
  const [form, setForm] = useState({
    ground_name: "Test Cricket Ground",
    latitude: null,
    longitude: null,
    radius: "25000",
  });
    const [mode, setMode] = useState("single");
  const [locationSearch, setLocationSearch] = useState("");
  const [locationResults, setLocationResults] = useState([]);
  const [searchingLocation, setSearchingLocation] = useState(false);
  const [selectedLocation, setSelectedLocation] = useState("");
  const [showSuggestions, setShowSuggestions] = useState(false);
  const searchBoxRef = useRef(null);

  // Close the suggestion list when clicking outside the search box.
  useEffect(() => {
    const onClickOutside = (e) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target)) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Table sorting. Default: newest reading first.
  const [sort, setSort] = useState({ key: "freshness", direction: "asc" });

  // Handle ground name and radius changes
  const handleChange = (e) => {
    setForm((previous) => ({
      ...previous,
      [e.target.name]: e.target.value,
    }));
  };

  // Automatically search after the user pauses typing.
  // Abort previous requests so outdated results cannot replace newer ones.
  useEffect(() => {
    const query = locationSearch.trim();

    // Do not search again after a suggestion has been selected.
    if (selectedLocation && query === selectedLocation) {
      setLocationResults([]);
      setSearchingLocation(false);
      return;
    }

    if (query.length < 1) {
      setLocationResults([]);
      setSearchingLocation(false);
      return;
    }

    const controller = new AbortController();

    const timer = setTimeout(async () => {
      setSearchingLocation(true);
      setError("");

      try {
        const response = await fetch(
          `https://photon.komoot.io/api/?q=${encodeURIComponent(query)}&limit=5`,
          { signal: controller.signal }
        );

        if (!response.ok) {
          throw new Error("Location search failed. Please try again.");
        }

        const data = await response.json();
        setLocationResults(data.features || []);

        if (!data.features?.length) {
          setError("No matching locations found. Try another search.");
        }
      } catch (err) {
        if (err.name !== "AbortError") {
          setError(err.message || "Unable to search for this location.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setSearchingLocation(false);
        }
      }
    }, 250);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [locationSearch, selectedLocation]);

  // Select a location from search results
  const handleSelectLocation = (feature) => {
    const [longitude, latitude] = feature.geometry.coordinates;
    const properties = feature.properties;

    const locationName = [
      properties.name,
      properties.city,
      properties.state,
      properties.country,
    ]
      .filter(Boolean)
      .filter((value, index, array) => array.indexOf(value) === index)
      .join(", ");

    setForm((previous) => ({
      ...previous,
      latitude,
      longitude,
    }));

    setSelectedLocation(locationName);
    setLocationSearch(locationName);
    setLocationResults([]);
    setShowSuggestions(false);
    setError("");
    setResult(null);
  };

  // Clicking a popular suggestion just fills the box and triggers a normal search.
  const handlePopularClick = (name) => {
    setSelectedLocation("");
    setLocationSearch(name);
    setShowSuggestions(true);
  };

  // Compare nearby air quality stations
  const handleCompare = async (e) => {
    e.preventDefault();

    if (
      form.latitude === null ||
      form.longitude === null ||
      !selectedLocation
    ) {
      setError("Please search and select a location first.");
      return;
    }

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
        err.response?.data?.detail ||
          err.response?.data?.message ||
          err.message ||
          "Something went wrong. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  // API response data
  const pollutionRanking = result?.pollution_ranking || [];

  const sortValue = (station, key) => {
    switch (key) {
      case "station":
        return station.station_name;
      case "distance":
        return station.distance_km;
      case "pm25":
        return station.pollution?.pm25?.value;
      case "pm10":
        return station.pollution?.pm10?.value;
      default:
        return station.pollution?.pm25?.age_minutes;
    }
  };

  // Sorted copy for display; the API order is left untouched.
  // Missing values always sort last; ties fall back to distance.
  const sortedStations = [...pollutionRanking].sort((a, b) => {
    const x = sortValue(a, sort.key);
    const y = sortValue(b, sort.key);

    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;

    const order =
      typeof x === "string" ? x.localeCompare(y) : x - y;

    if (order !== 0) return sort.direction === "asc" ? order : -order;

    return (a.distance_km ?? 0) - (b.distance_km ?? 0);
  });

  const toggleSort = (key) =>
    setSort((previous) =>
      previous.key === key
        ? {
            key,
            direction: previous.direction === "asc" ? "desc" : "asc",
          }
        : { key, direction: "asc" }
    );

  const reliabilityRanking = result?.reliability_ranking || [];
  const olderReadings = result?.older_pm25_readings || [];
  const failedStations = result?.failed_stations || [];
  const inactiveStations = result?.inactive_stations || [];
  const policy = result?.freshness_policy;
  const practiceDecision = result?.practice_decision;

  // Decision status styling
  const decisionStyles = {
    INSUFFICIENT_EVIDENCE: {
      label: "Insufficient Evidence",
      color: "text-red-400",
      background: "bg-red-400/10",
      border: "border-red-400/20",
    },
    REVIEW_REQUIRED: {
      label: "Review Required",
      color: "text-yellow-400",
      background: "bg-yellow-400/10",
      border: "border-yellow-400/20",
    },
  };

  const decisionStyle =
    decisionStyles[practiceDecision?.decision_status] || {
      label: "Not Available",
      color: "text-gray-400",
      background: "bg-gray-400/10",
      border: "border-gray-400/20",
    };

  const getFreshnessColor = (status) => {
    switch (status) {
      case "fresh":
        return "text-emerald-400 bg-emerald-400/10";
      case "aging":
        return "text-yellow-400 bg-yellow-400/10";
      case "stale":
        return "text-orange-400 bg-orange-400/10";
      case "very_stale":
        return "text-red-400 bg-red-400/10";
      default:
        return "text-gray-400 bg-gray-400/10";
    }
  };

  // 93 -> "1 h 33 min", 3000 -> "2 days", 5315883 -> "10 years"
  const formatAge = (minutes) => {
    if (minutes === null || minutes === undefined) return "unknown age";

    const m = Math.round(minutes);

    if (m < 60) return `${m} min`;

    if (m < 24 * 60) {
      const h = Math.floor(m / 60);
      const rest = m % 60;
      return rest ? `${h} h ${rest} min` : `${h} h`;
    }

    const days = Math.floor(m / (24 * 60));

    if (days < 365) return `${days} day${days > 1 ? "s" : ""}`;

    const years = Math.floor(days / 365);
    return `${years} year${years > 1 ? "s" : ""}`;
  };

  const formatValue = (value) =>
    value === null || value === undefined
      ? "N/A"
      : Number(value).toFixed(1);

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
                 {/* Mode toggle */}
        <div className="flex gap-2">
          {[
            ["single", "Single ground"],
            ["multi", "Compare grounds"],
          ].map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setMode(value)}
              className={`rounded-full border px-4 py-2 text-sm transition ${
                mode === value
                  ? "border-emerald-400 bg-emerald-400/10 text-emerald-400"
                  : "border-white/10 text-gray-400 hover:text-white"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {mode === "multi" && <GroundCompare />}

        {mode === "single" && (
        <div className="space-y-8">
        {/* Ground Configuration */}
        <Card>
          <div className="mb-6 flex items-center gap-3">
            <div className="rounded-lg bg-emerald-400/10 p-2">
              <MapPin className="text-emerald-400" />
            </div>

            <div>
              <h3 className="font-semibold">Ground Configuration</h3>

              <p className="text-sm text-gray-400">
                Enter your ground name and search for its location.
              </p>
            </div>
          </div>

          <form onSubmit={handleCompare}>
            <div className="grid gap-5 md:grid-cols-2">
              {/* Ground Name */}
              <div>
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

              {/* Location Search */}
              <div className="relative" ref={searchBoxRef}>
                <label className="mb-2 block text-sm text-gray-400">
                  Search location
                </label>

                <div className="relative">
                  <input
                    type="text"
                    value={locationSearch}
                    onChange={(e) => {
                      setLocationSearch(e.target.value);
                      setShowSuggestions(true);
                      if (e.target.value.trim() !== selectedLocation) {
                        setSelectedLocation("");
                      }
                    }}
                    onFocus={() => setShowSuggestions(true)}
                    autoComplete="off"
                    placeholder="Search a city, area or ground..."
                    className="w-full rounded-xl border border-white/10 bg-[#0c1018] px-4 py-3 text-white outline-none"
                  />

                  <div className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2">
                    {searchingLocation ? (
                      <RefreshCw
                        size={18}
                        className="animate-spin text-emerald-400"
                      />
                    ) : (
                      <Search size={18} className="text-gray-400" />
                    )}
                  </div>
                </div>

                {showSuggestions &&
                  !locationSearch.trim() &&
                  !selectedLocation && (
                    <div className="absolute z-50 mt-2 w-full overflow-hidden rounded-xl border border-white/10 bg-[#171b24] shadow-2xl">
                      <p className="px-4 pt-3 pb-1 text-xs uppercase tracking-wide text-gray-500">
                        Popular locations
                      </p>
                      {POPULAR_LOCATIONS.map((name) => (
                        <button
                          key={name}
                          type="button"
                          onClick={() => handlePopularClick(name)}
                          className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm text-gray-300 hover:bg-white/10"
                        >
                          <MapPin size={17} className="shrink-0 text-emerald-400" />
                          {name}
                        </button>
                      ))}
                    </div>
                  )}

                {showSuggestions && locationResults.length > 0 && (
                  <div className="absolute z-50 mt-2 max-h-64 w-full overflow-y-auto rounded-xl border border-white/10 bg-[#171b24] shadow-2xl">
                    {locationResults.map((feature, index) => {
                      const properties = feature.properties;
                      const label = [
                        properties.name,
                        properties.city,
                        properties.state,
                        properties.country,
                      ]
                        .filter(Boolean)
                        .filter(
                          (value, i, array) => array.indexOf(value) === i
                        )
                        .join(", ");

                      return (
                        <button
                          key={`${feature.geometry.coordinates.join(",")}-${index}`}
                          type="button"
                          onClick={() => handleSelectLocation(feature)}
                          className="flex w-full items-center gap-3 border-b border-white/5 px-4 py-3 text-left text-sm text-gray-300 last:border-0 hover:bg-white/10"
                        >
                          <MapPin
                            size={17}
                            className="shrink-0 text-emerald-400"
                          />
                          {label || "Unnamed location"}
                        </button>
                      );
                    })}
                  </div>
                )}

                {selectedLocation && (
                  <p className="mt-2 text-xs text-emerald-400">
                    <CheckCircle2 size={14} className="mr-1 inline" />
                    Selected: {selectedLocation}
                  </p>
                )}
              </div>

              {/* Search Radius */}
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
                </select>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading || !selectedLocation}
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
              <p className="font-semibold">Request failed</p>
              <p className="mt-1 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* Results */}
        {result && (
          <section className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-2xl font-bold">Comparison Results</h3>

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

            {/* Practice Decision */}
            <Card className="w-full">
              <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">Practice Decision</h3>

                  <p className="mt-1 text-sm text-gray-400">
                    Assessment based on available monitoring evidence.
                  </p>
                </div>

                <span
                  className={`rounded-full border px-4 py-2 text-sm font-semibold ${decisionStyle.color} ${decisionStyle.background} ${decisionStyle.border}`}
                >
                  {decisionStyle.label}
                </span>
              </div>

              {practiceDecision ? (
                <>
                  <p className="mb-6 leading-7 text-gray-300">
                    {practiceDecision.summary}
                  </p>

                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-xl bg-white/5 p-4">
                      <p className="text-sm text-gray-400">
                        Stations with PM2.5
                      </p>

                      <p className="mt-2 text-2xl font-bold">
                        {practiceDecision.stations_with_pm25 ?? 0}
                      </p>
                    </div>

                    <div className="rounded-xl bg-white/5 p-4">
                      <p className="text-sm text-gray-400">
                        Fresh observations
                      </p>

                      <p className="mt-2 text-2xl font-bold">
                        {practiceDecision.fresh_stations ?? 0}
                      </p>
                    </div>

                    <div className="rounded-xl bg-white/5 p-4">
                      <p className="text-sm text-gray-400">
                        Lowest reported PM2.5
                      </p>

                      <p className="mt-2 text-2xl font-bold text-emerald-400">
                        {practiceDecision.best_reported_pm25
                          ? `${practiceDecision.best_reported_pm25.value} µg/m³`
                          : "N/A"}
                      </p>

                      <p className="mt-1 text-xs text-gray-400">
                        {practiceDecision.best_reported_pm25?.station ||
                          "No station"}
                      </p>
                    </div>

                    <div className="rounded-xl bg-white/5 p-4">
                      <p className="text-sm text-gray-400">
                        Strongest evidence
                      </p>

                      <p className="mt-2 text-2xl font-bold text-blue-400">
                        {practiceDecision.strongest_evidence?.score ?? "N/A"}
                        {practiceDecision.strongest_evidence ? "/100" : ""}
                      </p>

                      <p className="mt-1 text-xs text-gray-400">
                        {practiceDecision.strongest_evidence?.station ||
                          "No station"}
                      </p>
                    </div>
                  </div>

                  {/* Limitations */}
                  <div className="mt-6 rounded-xl border border-orange-400/20 bg-orange-400/5 p-5">
                    <div className="mb-3 flex items-center gap-2">
                      <AlertTriangle
                        className="text-orange-400"
                        size={19}
                      />

                      <h4 className="font-semibold text-orange-300">
                        Important considerations
                      </h4>
                    </div>

                    <ul className="space-y-2">
                      {(practiceDecision.limitations || []).map(
                        (limitation, index) => (
                          <li
                            key={index}
                            className="flex gap-2 text-sm leading-6 text-gray-300"
                          >
                            <span className="text-orange-400">•</span>
                            {limitation}
                          </li>
                        )
                      )}
                    </ul>
                  </div>

                  <p className="mt-4 text-xs text-gray-500">
                    This is an evidence assessment, not an official AQI
                    classification or a declaration of outdoor activity safety.
                  </p>
                </>
              ) : (
                <p className="text-sm text-gray-400">
                  Practice decision data is not available in this response.
                </p>
              )}
            </Card>

            {/* Monitoring Station Map */}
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
                  Current Station Readings
                </h3>

                <p className="mt-1 text-sm text-gray-400">
                  Latest PM2.5 reading from each station that reported within
                  the last {policy ? formatAge(policy.current_max_minutes) : "2.5 h"}.
                  Newest first by default; click a column heading to sort.
                  Government monitors report hourly, so readings are normally
                  up to an hour or two old, and small differences in age
                  mostly reflect publishing times.
                </p>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[650px] text-left text-sm">
                  <thead className="border-b border-white/10 text-gray-400">
                    <tr>
                      <SortHeader label="Station" sortKey="station" sort={sort} onToggle={toggleSort} />
                      <SortHeader label="Distance" sortKey="distance" sort={sort} onToggle={toggleSort} />
                      <SortHeader label="PM2.5" sortKey="pm25" sort={sort} onToggle={toggleSort} />
                      <SortHeader label="PM10" sortKey="pm10" sort={sort} onToggle={toggleSort} />
                      <SortHeader label="Freshness" sortKey="freshness" sort={sort} onToggle={toggleSort} />
                    </tr>
                  </thead>

                  <tbody>
                    {sortedStations.map((station) => {
                      const freshness =
                        station.data_reliability?.freshness?.status ||
                        station.pollution?.pm25?.freshness ||
                        "unavailable";

                      return (
                        <tr
                          key={station.station_id}
                          className="border-b border-white/5 transition hover:bg-white/[0.03]"
                        >
                          <td className="px-3 py-4">
                            <div className="flex items-center gap-3">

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
                                freshness
                              )}`}
                            >
                              {freshness}
                            </span>

                            <span className="ml-2 text-xs text-gray-500">
                              {formatAge(station.pollution?.pm25?.age_minutes)} ago
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {pollutionRanking.length === 0 && (
                <p className="mt-5 rounded-xl border border-white/10 bg-white/[0.03] p-4 text-sm text-gray-300">
                  No station has a current PM2.5 reading right now.
                </p>
              )}

              {olderReadings.length > 0 && (
                <details className="mt-5 rounded-xl border border-white/10 bg-white/[0.03] p-4">
                  <summary className="cursor-pointer text-sm text-gray-300">
                    {olderReadings.length} more station
                    {olderReadings.length > 1 ? "s" : ""} with older readings
                    (not ranked)
                  </summary>

                  <ul className="mt-3 space-y-1 text-sm text-gray-400">
                    {olderReadings.map((reading) => (
                      <li key={reading.station_id}>
                        {reading.station_name}: {formatValue(reading.value)}{" "}
                        µg/m³, {formatAge(reading.age_minutes)} ago
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              {inactiveStations.length > 0 && (
                <details className="mt-3 rounded-xl border border-white/10 bg-white/[0.03] p-4">
                  <summary className="cursor-pointer text-sm text-gray-400">
                    {inactiveStations.length} station
                    {inactiveStations.length > 1 ? "s" : ""} not reporting
                    (no data in the last{" "}
                    {policy ? formatAge(policy.inactive_after_minutes) : "24 h"})
                  </summary>

                  <ul className="mt-3 space-y-1 text-sm text-gray-500">
                    {inactiveStations.map((station) => (
                      <li key={station.station_id}>
                        {station.station_name}: last reading{" "}
                        {formatAge(station.last_observed_age_minutes)} ago
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              {failedStations.length > 0 && (
                <div className="mt-3 rounded-xl border border-orange-400/20 bg-orange-400/5 p-4">
                  <h4 className="text-sm font-semibold text-orange-300">
                    {failedStations.length} station
                    {failedStations.length > 1 ? "s" : ""} could not be
                    loaded
                  </h4>

                  <ul className="mt-2 space-y-1 text-xs text-gray-400">
                    {failedStations.map((failure) => (
                      <li key={failure.station_id}>
                        {failure.station_name || failure.station_id}:{" "}
                        {failure.state.replace("_", " ")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="mt-4 text-xs text-gray-500">
                PM2.5 and PM10 values are raw concentrations in µg/m³, not AQI.
                A lower reading does not establish that a ground is safe.
              </p>
            </Card>

            {/* Reliability Ranking */}
            <Card>
              <div className="mb-5">
                <h3 className="text-lg font-semibold">Data Reliability</h3>

                <p className="mt-1 text-sm text-gray-400">
                  A heuristic assessment of distance, freshness and PM2.5
                  availability. Scores are not probabilities.
                </p>
              </div>

              <div className="space-y-5">
                {reliabilityRanking.map((station) => {
                  const score =
                    station.data_reliability?.confidence?.confidence_score ??
                    0;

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
            <Wind
              className="mx-auto mb-4 text-emerald-400"
              size={42}
            />

            <h3 className="text-xl font-semibold">
              Ready to evaluate your ground?
            </h3>

            <p className="mt-2 text-sm text-gray-400">
              Search and select your ground location to discover nearby
              monitoring stations.
            </p>
          </div>
        )}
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