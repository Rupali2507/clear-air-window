from services import aqi_service, station_service
from services.providers.base import DataProvider


class OpenAQProvider(DataProvider):
    name = "OpenAQ"

    def discover_stations(self, latitude, longitude, radius=25000):
        return station_service.discover_stations(latitude, longitude, radius)

    def get_station_data(self, station_id):
        return aqi_service.get_station_data(station_id)
