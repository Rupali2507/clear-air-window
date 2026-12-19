import os

from dotenv import load_dotenv

from services.cache import cache
from services.http_client import get_json
from services.intelligence import calculate_distance

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}

# Cap on stations queried per request (Phase 3, #19). Each station costs
# upstream calls, so this bounds latency and rate-limit use. Tune from the
# Phase 0 / load-test baseline (scripts/load_test_compare.py).
MAX_STATIONS = int(os.getenv("MAX_STATIONS", "15"))

# Station lists change rarely; 6 hours keeps upstream calls low.
DISCOVERY_CACHE_TTL_SECONDS = int(os.getenv("DISCOVERY_CACHE_TTL", str(6 * 3600)))


class StationList(list):
    """
    A plain list of the selected (nearest) stations, plus how selection went:
    ``total_found`` valid stations in range, ``cap`` applied, and ``cache``
    metadata (where the station data came from, and whether it was stale).
    """

    total_found = None
    cap = None
    cache = None

    @property
    def cap_applied(self):
        return (
            self.total_found is not None
            and self.cap is not None
            and self.total_found > self.cap
        )


def _fetch_locations(latitude, longitude, radius):
    payload = get_json(
        f"{BASE_URL}/locations",
        headers=HEADERS,
        params={
            "coordinates": f"{latitude},{longitude}",
            "radius": radius,
            "limit": 100,
            "page": 1
        }
    )

    results = []

    for station in payload.get("results", []):

        coordinates = station.get("coordinates") or {}

        lat = coordinates.get("latitude")
        lon = coordinates.get("longitude")

        if lat is None or lon is None:
            continue

        results.append({
            "station_id": station.get("id"),
            "station_name": station.get("name"),
            "latitude": lat,
            "longitude": lon,
            "last_reported": (
                station.get("datetimeLast") or {}
            ).get("utc")
        })

    return results


def discover_stations(latitude, longitude, radius=25000):
    """
    Nearest stations within ``radius``, at most MAX_STATIONS.

    The raw station list is cached (memory + shared DynamoDB) per ~1 km grid
    cell and radius; distances are always computed from the exact point asked
    about. Raises ProviderUnavailable when OpenAQ cannot be reached and no
    cached copy exists.
    """

    key = f"stations:{round(latitude, 2)}:{round(longitude, 2)}:{radius}"

    candidates, cache_meta = cache.get_or_fetch(
        key,
        DISCOVERY_CACHE_TTL_SECONDS,
        lambda: _fetch_locations(latitude, longitude, radius),
    )

    stations = []

    for candidate in candidates:
        stations.append({
            **candidate,
            "distance_km": calculate_distance(
                latitude,
                longitude,
                candidate["latitude"],
                candidate["longitude"]
            ),
        })

    stations.sort(key=lambda station: station["distance_km"])

    selected = StationList(stations[:MAX_STATIONS])
    selected.total_found = len(stations)
    selected.cap = MAX_STATIONS
    selected.cache = cache_meta

    print(
        f"[DISCOVERY] Found {len(stations)} valid stations | "
        f"Selected {len(selected)} nearest | source={cache_meta['source']}"
    )

    return selected
