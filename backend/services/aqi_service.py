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
        sensors_url,
        headers=HEADERS,
        timeout=30
    )

    latest_response = requests.get(
        latest_url,
        headers=HEADERS,
        params={"limit": 100},
        timeout=30
    )

    sensors_response.raise_for_status()
    latest_response.raise_for_status()

    sensors = sensors_response.json()["results"]
    readings = latest_response.json()["results"]

    # Build sensor lookup
    sensor_map = {
        sensor["id"]: {
            "parameter": sensor.get("parameter", {}).get("name"),
            "unit": sensor.get("parameter", {}).get("units")
        }
        for sensor in sensors
    }

    observations = []

    now = datetime.now(timezone.utc)

    for reading in readings:

        sensor_id = reading.get("sensorsId")
        sensor_info = sensor_map.get(sensor_id, {})

        timestamp = reading.get("datetime", {}).get("utc")

        if not timestamp:
            continue

        observed_at = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )

        age_minutes = max(
            0,
            (now - observed_at).total_seconds() / 60
        )

        if age_minutes <= 30:
            freshness = "fresh"
        elif age_minutes <= 60:
            freshness = "aging"
        elif age_minutes <= 180:
            freshness = "stale"
        else:
            freshness = "very_stale"

        observations.append({
            "parameter": sensor_info.get("parameter", "unknown"),
            "value": reading.get("value"),
            "unit": sensor_info.get("unit"),
            "observed_at": timestamp,
            "age_minutes": round(age_minutes, 2),
            "freshness": freshness
        })

    return {
        "location_id": location_id,
        "fetched_at": now.isoformat(),
        "observations": observations
    }