"""
Data-provider interface (Roadmap Phase 3: #1).

The comparison engine depends on this shape, not on OpenAQ. Another source
(for example CPCB, roadmap Phase 7) is added by implementing these two
methods and registering it in services/providers/__init__.py.

discover_stations(lat, lon, radius) -> list of
    {"station_id", "station_name", "latitude", "longitude", "distance_km",
     "last_reported"}                       (nearest first)
get_station_data(station_id) -> {
    "location_id", "fetched_at", "available_parameters": [...],
    "observations": [{"parameter", "value", "unit", "observed_at", ...}]}

Both raise services.http_client.ProviderUnavailable (or a subclass) when the
source cannot be used; callers turn that into an honest partial or error
response and never invent data.
"""

from abc import ABC, abstractmethod


class DataProvider(ABC):
    name = "unknown"

    @abstractmethod
    def discover_stations(self, latitude, longitude, radius=25000):
        ...

    @abstractmethod
    def get_station_data(self, station_id):
        ...
