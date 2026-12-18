import os
import requests

from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")
BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}


def get_station_data(location_id):

    sensors_url = f"{BASE_URL}/locations/{location_id}/sensors"
    latest_url = f"{BASE_URL}/locations/{location_id}/latest"

    sensors_response = requests.get(
        sensors_url, headers=HEADERS, timeout=30
    )

    latest_response = requests.get(
        latest_url, headers=HEADERS, timeout=30
    )

    sensors_response.raise_for_status()
    latest_response.raise_for_status()

    sensors = sensors_response.json()["results"]
    readings = latest_response.json()["results"]

    sensor_map = {
        sensor["id"]: sensor.get("parameter", {}).get("name")
        for sensor in sensors
    }

    observations = []

    now = datetime.now(timezone.utc)

    for reading in readings:

        sensor_id = reading.get("sensorsId")
        timestamp = reading.get("datetime", {}).get("utc")

        if not timestamp:
            continue

        observed_at = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )

        age_minutes = (
            now - observed_at
        ).total_seconds() / 60

        observations.append({
            "parameter": sensor_map.get(sensor_id, "unknown"),
            "value": reading.get("value"),
            "unit": next(
                (
                    s["parameter"]["units"]
                    for s in sensors
                    if s["id"] == sensor_id
                ),
                None
            ),
            "observed_at": timestamp,
            "age_minutes": round(age_minutes, 2),
            "freshness": (
                "fresh" if age_minutes <= 30
                else "aging" if age_minutes <= 60
                else "stale" if age_minutes <= 180
                else "very_stale"
            )
        })

    return {
        "location_id": location_id,
        "fetched_at": now.isoformat(),
        "observations": observations
    }
