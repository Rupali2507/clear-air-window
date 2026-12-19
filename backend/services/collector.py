"""
Scheduled observation collector (Roadmap Phase 2: audit #28, #29, #34).

Separate from the user-facing compare path. On each run it:

  1. resolves the stations to collect (configured locations -> nearby
     stations, plus any explicit station ids),
  2. fetches each station's latest readings from OpenAQ,
  3. validates every pollutant with the Phase 1 evidence rules and stores
     each valid observation on its own timestamp (idempotent),
  4. writes ONE run record: start, end, stations attempted / succeeded /
     failed, readings new / duplicate / rejected, and an error summary.

Nothing is fabricated: stations or pollutants that report nothing are simply
not stored, and the run record says so.
"""

import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from services.evidence import (
    POLLUTANTS,
    STATE_INACTIVE,
    STATE_INVALID,
    is_valid,
    select_reading,
)
from services.observation_store import (
    build_items_from_observation,
    record_run,
    write_readings,
)
from services.providers import get_provider

# Gentle on OpenAQ rate limits; tuned from load tests in Phase 3.
COLLECTOR_WORKERS = int(os.getenv("COLLECTOR_WORKERS", "3"))

MAX_ERRORS_RECORDED = 10

# Default collection target. Replace via the COLLECTION_LOCATIONS env var
# (JSON list) or the Lambda event: {"locations": [...], "station_ids": [...]}
DEFAULT_LOCATIONS = [
    {
        "name": "Patna",
        "latitude": 25.5941,
        "longitude": 85.1376,
        "radius": 25000,
    }
]


def discover_stations(latitude, longitude, radius=25000):
    return get_provider().discover_stations(latitude, longitude, radius)


def get_station_data(station_id):
    return get_provider().get_station_data(station_id)


def _iso(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_locations(event=None):
    """Locations from the event, else COLLECTION_LOCATIONS (JSON), else the default."""
    event = event or {}

    if event.get("locations") is not None:
        return event["locations"]

    configured = os.getenv("COLLECTION_LOCATIONS")

    if configured:
        return json.loads(configured)

    return DEFAULT_LOCATIONS


def load_station_ids(event=None):
    event = event or {}

    if event.get("station_ids") is not None:
        return list(event["station_ids"])

    configured = os.getenv("COLLECTION_STATION_IDS")

    if configured:
        return [part.strip() for part in configured.split(",") if part.strip()]

    return []


def resolve_stations(locations, station_ids, errors):
    """
    Distinct stations to collect. A location whose discovery fails is
    recorded as an error and skipped; it does not stop the run.
    """
    stations = {}

    for location in locations:
        try:
            found = discover_stations(
                location["latitude"],
                location["longitude"],
                location.get("radius", 25000),
            )
        except Exception as error:
            errors.append({
                "scope": f"discovery:{location.get('name', '?')}",
                "error": f"{type(error).__name__}: {str(error)[:200]}",
            })
            continue

        for station in found:
            stations.setdefault(str(station["station_id"]), station)

    for station_id in station_ids:
        stations.setdefault(
            str(station_id),
            {"station_id": station_id, "station_name": None},
        )

    return list(stations.values())


def _fetch(station):
    try:
        return station, get_station_data(station["station_id"]), None
    except Exception as error:
        return station, None, error


def collect_station(station, data, collected_at):
    """
    Validate one fetched station and build the items to store.
    Returns (items, rejected, rejection_notes).
    """
    observations = data["observations"]

    readings = {
        parameter: select_reading(parameter, observations)
        for parameter in POLLUTANTS
    }

    storable = {p: r for p, r in readings.items() if is_valid(r)}

    # Rejected = reported but unusable (bad value/unit/timestamp, or a sensor
    # whose last reading is over a day old). "Missing" is not a rejection.
    rejected = [
        (p, r) for p, r in readings.items()
        if r and r["state"] in (STATE_INVALID, STATE_INACTIVE)
    ]

    items = build_items_from_observation(
        {
            "station_id": station["station_id"],
            "station_name": station.get("station_name"),
            "pm25": storable.get("pm25"),
            "pm10": storable.get("pm10"),
        },
        collected_at=collected_at,
        collected_by="collector",
    )

    notes = [
        f"{station['station_id']}/{p}: {r['state']} ({r['state_reason']})"
        for p, r in rejected
    ]

    return items, len(rejected), notes


def run_collection(event=None, now=None):
    """
    Run one collection pass and persist its run record.
    Returns the run record (a plain dict).
    """
    started = now or datetime.now(timezone.utc)
    clock = time.perf_counter()

    errors = []
    locations = load_locations(event)
    stations = resolve_stations(locations, load_station_ids(event), errors)

    attempted = len(stations)
    succeeded = 0
    failed = 0
    readings_new = readings_duplicate = readings_rejected = readings_failed = 0
    stations_without_data = 0

    if stations:
        workers = max(1, min(COLLECTOR_WORKERS, len(stations)))

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(_fetch, station) for station in stations]

            for future in as_completed(futures):
                station, data, error = future.result()
                sid = station["station_id"]

                if error:
                    failed += 1
                    errors.append({
                        "scope": f"station:{sid}",
                        "error": f"{type(error).__name__}: {str(error)[:200]}",
                    })
                    continue

                try:
                    items, rejected, notes = collect_station(
                        station, data, started
                    )
                    write = write_readings(items)
                except Exception as error:
                    failed += 1
                    errors.append({
                        "scope": f"station:{sid}",
                        "error": f"{type(error).__name__}: {str(error)[:200]}",
                    })
                    continue

                readings_new += write["new"]
                readings_duplicate += write["duplicate"]
                readings_failed += write["failed"]
                readings_rejected += rejected

                for note in notes:
                    errors.append({"scope": "rejected", "error": note})

                for message in write["errors"]:
                    errors.append({"scope": "write", "error": message})

                if write["failed"]:
                    failed += 1
                else:
                    succeeded += 1

                if not items:
                    stations_without_data += 1

    discovery_failures = sum(1 for e in errors if e["scope"].startswith("discovery"))

    if attempted == 0 or succeeded == 0:
        status = "failed"
    elif failed or discovery_failures:
        status = "partial"
    else:
        status = "success"

    finished = datetime.now(timezone.utc)

    run = {
        "run_id": uuid.uuid4().hex,
        "started_at": _iso(started),
        "finished_at": _iso(finished),
        "duration_seconds": round(time.perf_counter() - clock, 2),
        "status": status,
        "locations": len(locations),
        "stations_attempted": attempted,
        "stations_succeeded": succeeded,
        "stations_failed": failed,
        "stations_without_data": stations_without_data,
        "readings_new": readings_new,
        "readings_duplicate": readings_duplicate,
        "readings_rejected": readings_rejected,
        "readings_write_failed": readings_failed,
        "error_count": len(errors),
        "errors": errors[:MAX_ERRORS_RECORDED],
    }

    try:
        record_run(run)
    except Exception as error:
        # Never lose the outcome: it is also in the logs and the return value.
        run["run_record_error"] = f"{type(error).__name__}: {str(error)[:200]}"

    print(json.dumps({"event": "collection_run", **run}, default=str))

    return run
