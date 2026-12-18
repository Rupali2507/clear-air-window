import { useEffect } from "react";
import {
  MapContainer,
  TileLayer,
  Marker,
  Popup,
  Circle,
  useMap,
} from "react-leaflet";

import L from "leaflet";
import "leaflet/dist/leaflet.css";

// Ground marker
const groundIcon = L.divIcon({
  className: "",
  html: `
    <div style="
      width: 18px;
      height: 18px;
      background: #3b82f6;
      border: 3px solid white;
      border-radius: 50%;
      box-shadow: 0 0 12px rgba(59,130,246,0.8);
    "></div>
  `,
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

// Freshness colors
const freshnessColors = {
  fresh: "#22c55e",
  aging: "#eab308",
  stale: "#f97316",
  very_stale: "#ef4444",
  unavailable: "#9ca3af",
};

// Create station marker
const createStationIcon = (status) => {
  const color = freshnessColors[status] || freshnessColors.unavailable;

  return L.divIcon({
    className: "",
    html: `
      <div style="
        width: 14px;
        height: 14px;
        background: ${color};
        border: 2px solid white;
        border-radius: 50%;
        box-shadow: 0 0 8px ${color};
      "></div>
    `,
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  });
};

// Automatically adjust map bounds
function MapBounds({ positions }) {
  const map = useMap();

  useEffect(() => {
    if (positions.length > 0) {
      const bounds = L.latLngBounds(positions);
      map.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 });
    }
  }, [positions, map]);

  return null;
}

// Map legend item
function LegendItem({ color, label }) {
  return (
    <div className="flex items-center gap-2 text-xs text-gray-300">
      <span
        className="h-3 w-3 rounded-full border border-white/40"
        style={{ backgroundColor: color }}
      />
      {label}
    </div>
  );
}

export default function StationMap({
  groundCoordinates,
  stations = [],
  radius = 25000,
}) {
  const groundLat = Number(groundCoordinates?.latitude);
  const groundLng = Number(groundCoordinates?.longitude);

  const validGround =
    Number.isFinite(groundLat) && Number.isFinite(groundLng);

  const validStations = stations.filter((station) => {
    const lat = Number(station.coordinates?.latitude);
    const lng = Number(station.coordinates?.longitude);

    return Number.isFinite(lat) && Number.isFinite(lng);
  });

  const positions = [
    ...(validGround ? [[groundLat, groundLng]] : []),
    ...validStations.map((station) => [
      Number(station.coordinates.latitude),
      Number(station.coordinates.longitude),
    ]),
  ];

  const center = validGround
    ? [groundLat, groundLng]
    : positions.length > 0
      ? positions[0]
      : [25.615, 85.142];

  return (
    <div className="space-y-4">
      {/* Map */}
      <div className="overflow-hidden rounded-xl border border-gray-700">
        <MapContainer
          center={center}
          zoom={12}
          scrollWheelZoom={true}
          style={{
            height: "450px",
            width: "100%",
            background: "#111827",
          }}
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          <MapBounds positions={positions} />

          {/* Ground marker and search radius */}
          {validGround && (
            <>
              <Marker
                position={[groundLat, groundLng]}
                icon={groundIcon}
              >
                <Popup>
                  <div>
                    <strong>Selected Ground</strong>
                    <br />
                    Latitude: {groundLat}
                    <br />
                    Longitude: {groundLng}
                  </div>
                </Popup>
              </Marker>

              <Circle
                center={[groundLat, groundLng]}
                radius={radius}
                pathOptions={{
                  color: "#3b82f6",
                  fillColor: "#3b82f6",
                  fillOpacity: 0.08,
                  weight: 2,
                }}
              />
            </>
          )}

          {/* Monitoring station markers */}
          {validStations.map((station) => {
            const latitude = Number(station.coordinates.latitude);
            const longitude = Number(station.coordinates.longitude);

            const freshness =
              station.data_reliability?.freshness?.status ||
              "unavailable";

            const confidence =
              station.data_reliability?.confidence?.confidence_score;

            const pm25 = station.pollution?.pm25;
            const pm10 = station.pollution?.pm10;

            return (
              <Marker
                key={station.station_id}
                position={[latitude, longitude]}
                icon={createStationIcon(freshness)}
              >
                <Popup>
                  <div className="min-w-[190px] space-y-2 text-sm">
                    <strong>{station.station_name}</strong>

                    <p>
                      <strong>Distance:</strong>{" "}
                      {station.distance_km?.toFixed(2) ?? "N/A"} km
                    </p>

                    <p>
                      <strong>PM2.5:</strong>{" "}
                      {pm25
                        ? `${pm25.value} ${pm25.unit}`
                        : "Unavailable"}
                    </p>

                    <p>
                      <strong>PM10:</strong>{" "}
                      {pm10
                        ? `${pm10.value} ${pm10.unit}`
                        : "Unavailable"}
                    </p>

                    <p>
                      <strong>Freshness:</strong> {freshness}
                    </p>

                    <p>
                      <strong>Confidence:</strong>{" "}
                      {confidence ?? "N/A"}
                    </p>

                    <p className="text-xs text-gray-500">
                      {pm25?.observed_at
                        ? `PM2.5 observed: ${pm25.observed_at}`
                        : "PM2.5 observation unavailable"}
                    </p>
                  </div>
                </Popup>
              </Marker>
            );
          })}
        </MapContainer>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-5 rounded-xl border border-gray-700 bg-gray-900 p-4">
        <LegendItem color="#3b82f6" label="Selected Ground" />
        <LegendItem color="#22c55e" label="Fresh Data" />
        <LegendItem color="#eab308" label="Aging Data" />
        <LegendItem color="#f97316" label="Stale Data" />
        <LegendItem color="#ef4444" label="Very Stale Data" />
        <LegendItem color="#9ca3af" label="Unavailable" />
      </div>

      {/* Map information */}
      <p className="text-xs text-gray-400">
        Monitoring stations are represented by colored markers.
        Marker colors indicate data freshness, not pollution severity.
        The selected ground is shown in blue. A nearby monitoring
        station does not necessarily represent air quality at the ground.
      </p>

      {validStations.length === 0 && (
        <p className="text-sm text-yellow-400">
          No monitoring station coordinates are available in the current
          response.
        </p>
      )}
    </div>
  );
}