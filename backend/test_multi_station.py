import requests
import os

from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}

STATION_IDS = [
    5652, 7495, 10599, 10630,
    10645, 10670, 10697
]


def get_station_readings(location_id):

    sensors_url = f"{BASE_URL}/locations/{location_id}/sensors"
    latest_url = f"{BASE_URL}/locations/{location_id}/latest"

    sensors_response = requests.get(
        sensors_url, headers=HEADERS, timeout=30
    )
    sensors_response.raise_for_status()

    latest_response = requests.get(
        latest_url, headers=HEADERS, timeout=30
    )
    latest_response.raise_for_status()

    sensors = sensors_response.json()["results"]
    readings = latest_response.json()["results"]

    sensor_map = {
        sensor["id"]: sensor["parameter"]["name"]
        for sensor in sensors
    }

    result = {}

    for reading in readings:

        sensor_id = reading.get("sensorsId")
        parameter = sensor_map.get(sensor_id)

        if parameter in ["pm25", "pm10"]:

            result[parameter] = {
                "value": reading.get("value"),
                "timestamp": reading.get(
                    "datetime", {}
                ).get("utc")
            }

    return result


if __name__ == "__main__":

    for station_id in STATION_IDS:

        print(f"\nStation ID: {station_id}")

        try:
            readings = get_station_readings(station_id)

            print("PM2.5:", readings.get("pm25", "Unavailable"))
            print("PM10:", readings.get("pm10", "Unavailable"))

        except requests.RequestException as error:
            print("API Error:", error)
