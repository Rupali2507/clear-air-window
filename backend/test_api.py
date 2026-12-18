import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}

LOCATION_ID = 10599


def get_station_sensors():

    url = f"{BASE_URL}/locations/{LOCATION_ID}/sensors"

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    return response.json()["results"]


def get_latest_measurements():

    url = f"{BASE_URL}/locations/{LOCATION_ID}/latest"

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    return response.json()["results"]


if __name__ == "__main__":

    if not API_KEY:
        raise ValueError("OpenAQ API key missing!")

    print("\n========== STATION SENSORS ==========\n")

    sensors = get_station_sensors()

    for sensor in sensors:
        parameter = sensor.get("parameter", {})

        print(
            parameter.get("displayName"),
            "| Unit:", parameter.get("units"),
            "| Sensor ID:", sensor.get("id")
        )

    print("\n========== LATEST READINGS ==========\n")

    readings = get_latest_measurements()

    for reading in readings:

        print({
            "sensor_id": reading.get("sensorsId"),
            "value": reading.get("value"),
            "timestamp": reading.get("datetime", {}).get("utc")
        })
