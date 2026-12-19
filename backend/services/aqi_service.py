import os
import time

from datetime import datetime, timezone
from dotenv import load_dotenv

from services.cache import cache
from services.http_client import get_json
from services.intelligence import freshness_status

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}

# Sensor metadata changes rarely: cached in memory and in the shared
# DynamoDB cache (Phase 3, #2 / #24).
SENSOR_CACHE_TTL = 24 * 60 * 60  # 24 hours


def get_sensor_metadata(location_id):

    sensors, meta = cache.get_or_fetch(
        f"sensors:{location_id}",
        SENSOR_CACHE_TTL,
        lambda: get_json(
            f"{BASE_URL}/locations/{location_id}/sensors",
            headers=HEADERS
        )["results"],
    )

    print(
        f"[CACHE] Station {location_id} | sensor metadata "
        f"from {meta['source']}"
    )

    return sensors


def get_station_data(location_id):

    total_start = time.perf_counter()

    # 1. GET SENSOR METADATA FROM CACHE OR OPENAQ
    sensors = get_sensor_metadata(location_id)

    # 2. FETCH LATEST OBSERVATIONS
    latest_url = f"{BASE_URL}/locations/{location_id}/latest"

    latest_start = time.perf_counter()

    latest_payload = get_json(
        latest_url,
        headers=HEADERS,
        params={"limit": 100}
    )

    latest_time = time.perf_counter() - latest_start

    print(
        f"[OPENAQ] Station {location_id} | "
        f"Latest observations request: {latest_time:.2f}s"
    )

    # 3. PARSE LATEST OBSERVATIONS
    parsing_start = time.perf_counter()

    readings = latest_payload["results"]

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