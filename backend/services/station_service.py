import os
import requests

from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}


def discover_stations(latitude, longitude, radius=25000):

    url = f"{BASE_URL}/locations"

    params = {
        "coordinates": f"{latitude},{longitude}",
        "radius": radius,
        "limit": 100,
        "page": 1
    }

    response = requests.get(
        url,
        headers=HEADERS,
        params=params,
        timeout=30
    )

    response.raise_for_status()

    results = response.json().get("results", [])

    stations = []

    for station in results:

        coordinates = station.get("coordinates") or {}

        lat = coordinates.get("latitude")
        lon = coordinates.get("longitude")

        if lat is None or lon is None:
            continue

        stations.append({
            "station_id": station.get("id"),
            "station_name": station.get("name"),
            "latitude": lat,
            "longitude": lon,
            "last_reported": (
                station.get("datetimeLast") or {}
            ).get("utc")
        })

    return stations