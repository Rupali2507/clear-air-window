import os
import time
import threading
import requests

from datetime import datetime, timezone
from dotenv import load_dotenv

from services.intelligence import freshness_status

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}

# Sensor metadata cache: station_id -> (cached_data, expiry_time)
SENSOR_CACHE = {}

SENSOR_CACHE_TTL = 24 * 60 * 60  # 24 hours

SENSOR_CACHE_LOCK = threading.Lock()


def get_sensor_metadata(location_id):

    now = time.time()

    # 1. CHECK CACHE
    with SENSOR_CACHE_LOCK:

        cached = SENSOR_CACHE.get(location_id)

        if cached and now < cached["expires_at"]:

            print(
                f"[CACHE HIT] Station {location_id} | "
                "Using cached sensor metadata"
            )

            return cached["sensors"]

    # 2. FETCH FROM OPENAQ IF CACHE MISS
    sensors_url = f"{BASE_URL}/locations/{location_id}/sensors"

    start = time.perf_counter()

    response = requests.get(
        sensors_url,
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    sensors = response.json()["results"]

    # 3. STORE IN CACHE
    with SENSOR_CACHE_LOCK:

        SENSOR_CACHE[location_id] = {
            "sensors": sensors,
            "expires_at": time.time() + SENSOR_CACHE_TTL
        }

    elapsed = time.perf_counter() - start

    print(
        f"[CACHE MISS] Station {location_id} | "
        f"Fetched sensor metadata in {elapsed:.2f}s"
    )

    return sensors


def get_station_data(location_id):

    total_start = time.perf_counter()

    # 1. GET SENSOR METADATA FROM CACHE OR OPENAQ
    sensors = get_sensor_metadata(location_id)

    # 2. FETCH LATEST OBSERVATIONS
    latest_url = f"{BASE_URL}/locations/{location_id}/latest"

    latest_start = time.perf_counter()

    latest_response = requests.get(
        latest_url,
        headers=HEADERS,
        params={"limit": 100},
        timeout=30
    )

    latest_response.raise_for_status()

    latest_time = time.perf_counter() - latest_start

    print(
        f"[OPENAQ] Station {location_id} | "
        f"Latest observations request: {latest_time:.2f}s"
    )

    # 3. PARSE LATEST OBSERVATIONS
    parsing_start = time.perf_counter()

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

        freshness = freshness_status(age_minutes)

        observations.append({
            "parameter": sensor_info.get("parameter", "unknown"),
            "value": reading.get("value"),
            "unit": sensor_info.get("unit"),
            "observed_at": timestamp,
            "age_minutes": round(age_minutes, 2),
            "freshness": freshness
        })

    parsing_time = time.perf_counter() - parsing_start

    total_time = time.perf_counter() - total_start

    print(
        f"[OPENAQ] Station {location_id} | "
        f"JSON processing: {parsing_time:.3f}s"
    )

    print(
        f"[OPENAQ] Station {location_id} | "
        f"Total function time: {total_time:.2f}s"
    )

    return {
        "location_id": location_id,
        "fetched_at": now.isoformat(),
        # Pollutants the station has sensors for, so "unsupported" can be
        # told apart from "no measurement reported".
        "available_parameters": sorted({
            info["parameter"]
            for info in sensor_map.values()
            if info["parameter"]
        }),
        "observations": observations
    }