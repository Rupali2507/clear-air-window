import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}


def get_nearby_stations():

    url = f"{BASE_URL}/locations"

    params = {
        "coordinates": "25.615,85.142",
        "radius": 25000,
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

    return response.json()["results"]


stations = get_nearby_stations()

for station in stations:

    print("\n---------------------------")

    print("ID:", station["id"])
    print("Name:", station["name"])

    coordinates = station.get("coordinates", {})

    print("Coordinates:", coordinates)

    print("Last reported:", station.get("datetimeLast"))
