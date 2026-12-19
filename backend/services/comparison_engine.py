import contextvars
import os
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone

from services.dynamodb_service import save_observations
from services.http_client import (
    CircuitOpenError,
    Deadline,
    DeadlineExceeded,
    ProviderUnavailable,
    reset_deadline,
    set_deadline,
)
from services.providers import get_provider
from services.practice_decision import generate_practice_decision
from services.intelligence import calculate_distance, freshness_policy
from services.evidence import (
    POLLUTANTS,
    SOURCE_NAME,
    STATE_INACTIVE,
    STATE_PROCESSING_ERROR,
    STATE_UPSTREAM_ERROR,
    build_station_reliability,
    collect_station_issues,
    describe_state,
    flag_possible_duplicates,
    is_current,
    is_valid,
    parse_timestamp,
    select_reading,
)


# Worker threads for parallel station fetches (Phase 3, #20). Choose the
# value from measurements: scripts/load_test_compare.py.
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "5"))

# Overall budget for one compare request (Phase 3, #21). Must stay
# comfortably below the 30 s API Gateway integration timeout.
REQUEST_DEADLINE_SECONDS = float(os.getenv("REQUEST_DEADLINE_SECONDS", "20"))

# Time kept back for scoring, ranking and building the response.
PROCESSING_RESERVE_SECONDS = 1.5

# The request path is read-focused (Phase 3, #23): the scheduled collector
# (Phase 2) owns persistence. Set PERSIST_IN_REQUEST=true to restore the old
# synchronous write.
PERSIST_IN_REQUEST = os.getenv("PERSIST_IN_REQUEST", "false").lower() == "true"

# When a station cannot be fetched, attach its last STORED observation,
# clearly labelled as old (never ranked, never presented as current).
LAST_KNOWN_FALLBACK = os.getenv("LAST_KNOWN_FALLBACK", "true").lower() == "true"
LAST_KNOWN_MAX_STATIONS = 5
LAST_KNOWN_PAUSE_SECONDS = 120
_last_known_paused_until = 0.0


def discover_stations(latitude, longitude, radius=25000):
    return get_provider().discover_stations(latitude, longitude, radius)


def get_station_data(station_id):
    return get_provider().get_station_data(station_id)


def calculate_data_coverage(
    comparisons,
    total_stations,
    failed_stations=None,
    inactive_stations=None
):

    coverage = {
        "fresh": 0,
        "aging": 0,
        "stale": 0,
        "very_stale": 0,
        "unavailable": 0
    }

    observation_ages = []

    for station in comparisons:

        freshness = station["data_reliability"]["freshness"]["status"]
        coverage[freshness] += 1

        age = station["data_reliability"]["freshness"]["age_minutes"]

        if age is not None:
            observation_ages.append(age)

    return {
        "total_stations": total_stations,
        "stations_compared": len(comparisons),
        "stations_failed": len(failed_stations or []),
        "stations_inactive": len(inactive_stations or []),
        "stations_with_pm25": sum(
            1 for station in comparisons
            if is_valid(station["pollution"]["pm25"])
        ),
        "stations_with_current_pm25": sum(
            1 for station in comparisons
            if is_current(station["pollution"]["pm25"])
        ),
        "stations_with_pm10": sum(
            1 for station in comparisons
            if is_valid(station["pollution"]["pm10"])
        ),
        **coverage,
        "latest_observation_age_minutes": (
            round(min(observation_ages), 2)
            if observation_ages else None
        ),
        "oldest_observation_age_minutes": (
            round(max(observation_ages), 2)
            if observation_ages else None
        )
    }


def fetch_station_data(station):

    station_id = station["station_id"]
    start = time.perf_counter()

    try:
        data = get_station_data(station_id)

        fetch_time = time.perf_counter() - start

        print(
            f"[PARALLEL FETCH] Station {station_id} | "
            f"Completed in {fetch_time:.2f}s"
        )

        return station, data, fetch_time, None

    except Exception as error:

        fetch_time = time.perf_counter() - start

        return station, None, fetch_time, error


def failure_code(error):
    if isinstance(error, DeadlineExceeded):
        return "timeout"

    if isinstance(error, CircuitOpenError):
        return "circuit_open"

    if isinstance(error, ProviderUnavailable):
        return "upstream_error"

    return None


def describe_failure(station, state, error, code=None):
    """Short, safe description of why a station is missing from results."""
    return {
        "station_id": station["station_id"],
        "station_name": station.get("station_name"),
        "state": state,
        "code": code or failure_code(error) or state,
        "reason": f"{type(error).__name__}: {str(error)[:200]}"
    }


def describe_deadline_miss(station, seconds):
    return {
        "station_id": station["station_id"],
        "station_name": station.get("station_name"),
        "state": STATE_UPSTREAM_ERROR,
        "code": "timeout",
        "reason": (
            f"not completed within the {seconds:g}s request budget"
        )
    }


def attach_last_known(failed_stations, deadline):
    """
    For stations that could not be fetched, add the most recent observation
    we have STORED (from the collector's history), labelled with its age.
    Best effort: any problem simply leaves the entry without it.
    """
    global _last_known_paused_until

    if not LAST_KNOWN_FALLBACK or time.time() < _last_known_paused_until:
        return

    from services.observation_store import latest_readings

    now = datetime.now(timezone.utc)

    for entry in failed_stations[:LAST_KNOWN_MAX_STATIONS]:

        if deadline.remaining() < 1.0:
            return

        if entry["state"] != STATE_UPSTREAM_ERROR:
            continue

        try:
            found = {}

            for parameter in POLLUTANTS:
                rows = latest_readings(entry["station_id"], parameter, 1)

                if not rows:
                    continue

                row = rows[0]
                observed = parse_timestamp(row["observed_at"])

                found[parameter] = {
                    "value": row["value"],
                    "unit": row["unit"],
                    "observed_at": row["observed_at"],
                    "age_minutes": round(
                        max(0, (now - observed).total_seconds() / 60), 1
                    ),
                    "source": row["source"],
                }

            if found:
                entry["last_known"] = {
                    "readings": found,
                    "note": (
                        "Last stored observation, not a current reading. "
                        "It is not used in rankings or the practice decision."
                    ),
                }

        except Exception:
            _last_known_paused_until = time.time() + LAST_KNOWN_PAUSE_SECONDS
            return


def compare_ground(ground_name, latitude, longitude, radius=25000,deadline_seconds=None):
    """
    Compare stations around a ground.

    Raises ProviderUnavailable if the data source cannot be used at all (no
    stations could be discovered and nothing is cached). If only SOME
    stations fail or the request deadline is reached, a partial result is
    returned with ``status: "partial"`` and a ``failed_stations`` list.
    """

    deadline = Deadline(REQUEST_DEADLINE_SECONDS)
    token = set_deadline(deadline)

    try:
        return _compare_ground(
            ground_name, latitude, longitude, radius, deadline
        )
    finally:
        reset_deadline(token)


def _compare_ground(ground_name, latitude, longitude, radius, deadline):

    total_start = time.perf_counter()

    # 1. STATION DISCOVERY

    discovery_start = time.perf_counter()

    stations = discover_stations(latitude, longitude, radius)

    discovery_time = time.perf_counter() - discovery_start

    print(
        f"\n[PROFILE] Station discovery: "
        f"{discovery_time:.2f}s | "
        f"Stations found: {len(stations)}"
    )

    comparisons = []
    failed_stations = []
    inactive_stations = []
    observations_to_save = []

    # 2. PARALLEL OPENAQ FETCHING

    fetch_start = time.perf_counter()

    fetched_results = []
    deadline_reached = False

    if stations:

        worker_count = min(MAX_WORKERS, len(stations))

        print(
            f"[PARALLEL FETCH] Starting {len(stations)} stations "
            f"with {worker_count} workers"
        )

        executor = ThreadPoolExecutor(max_workers=worker_count)

        # Each task gets its own copy of the context so it sees the request
        # deadline (a Context cannot be entered by two threads at once).
        futures = {
            executor.submit(
                contextvars.copy_context().run, fetch_station_data, station
            ): station
            for station in stations
        }

        done, not_done = wait(
            futures,
            timeout=max(0.0, deadline.remaining() - PROCESSING_RESERVE_SECONDS)
        )

        # Do not wait for stragglers: return what we have.
        executor.shutdown(wait=False, cancel_futures=True)

        for future in done:
            fetched_results.append(future.result())

        for future in not_done:
            deadline_reached = True
            failed_stations.append(
                describe_deadline_miss(
                    futures[future], REQUEST_DEADLINE_SECONDS
                )
            )

    parallel_fetch_time = time.perf_counter() - fetch_start

    print(
        f"[PROFILE] Parallel OpenAQ fetching completed in "
        f"{parallel_fetch_time:.2f}s"
    )

    # 3. PROCESS STATION RESULTS

    for station, data, fetch_time, error in fetched_results:

        station_id = station["station_id"]

        if error:

            print(
                f"[ERROR] Station {station_id} fetch failed: {error}"
            )

            failed_stations.append(
                describe_failure(station, STATE_UPSTREAM_ERROR, error)
            )

            continue

        try:

            distance = calculate_distance(
                latitude,
                longitude,
                station["latitude"],
                station["longitude"]
            )

            observations = data["observations"]
            available_parameters = data.get("available_parameters")

            # EACH POLLUTANT IS VALIDATED ON ITS OWN VALUE, UNIT AND
            # TIMESTAMP. Readings are never altered; problems are flagged.

            readings = {
                parameter: select_reading(parameter, observations)
                for parameter in POLLUTANTS
            }

            # A station whose sensors have stopped reporting (no valid
            # reading, last data older than the inactive cut-off) is listed
            # separately instead of cluttering rankings, maps and storage.

            if not any(is_valid(r) for r in readings.values()) and any(
                r and r["state"] == STATE_INACTIVE
                for r in readings.values()
            ):
                last_seen = max(
                    (
                        r for r in readings.values()
                        if r and r["state"] == STATE_INACTIVE
                    ),
                    key=lambda r: r["observed_at"]
                )

                inactive_stations.append({
                    "station_id": station_id,
                    "station_name": station["station_name"],
                    "distance_km": distance,
                    "last_observed_at": last_seen["observed_at"],
                    "last_observed_age_minutes": last_seen["age_minutes"],
                    "source": SOURCE_NAME
                })

                continue

            data_states = {
                parameter: describe_state(
                    parameter,
                    readings[parameter],
                    available_parameters
                )
                for parameter in POLLUTANTS
            }

            # DATA RELIABILITY (per pollutant, with a compatible top level)

            data_reliability = build_station_reliability(
                distance,
                readings
            )

            # POLLUTION MEASUREMENTS

            pollution = {
                "pm25": readings["pm25"],
                "pm10": readings["pm10"],
                "data_states": data_states,
                "assessment": "Raw pollutant concentrations; not AQI"
            }

            # COLLECT OBSERVATIONS FOR BATCH WRITE
            # (invalid readings are never stored)

            storable = {
                parameter: reading
                for parameter, reading in readings.items()
                if is_valid(reading)
            }

            if storable:

                latest_timestamp = max(
                    reading["observed_at"]
                    for reading in storable.values()
                )

                observations_to_save.append({
                    "station_id": station_id,
                    "station_name": station["station_name"],
                    "observed_at": latest_timestamp,
                    "pm25": storable.get("pm25"),
                    "pm10": storable.get("pm10")
                })

            # INCLUDE STATION IN COMPARISON

            comparisons.append({

                "station_id": station_id,

                "station_name": station["station_name"],

                "source": SOURCE_NAME,

                "coordinates": {
                    "latitude": station["latitude"],
                    "longitude": station["longitude"]
                },

                "distance_km": distance,

                "pollution": pollution,

                "data_reliability": data_reliability,

                "data_issues": collect_station_issues(readings)

            })

        except Exception as error:

            print(
                f"[ERROR] Station {station_id} processing failed: {error}"
            )

            failed_stations.append(
                describe_failure(station, STATE_PROCESSING_ERROR, error)
            )

    flag_possible_duplicates(comparisons)

    # 4. OPTIONAL PERSISTENCE (off by default: the collector owns history)

    db_start = time.perf_counter()

    database_status = "skipped"

    if PERSIST_IN_REQUEST:

        database_status = "success"

        try:

            db_result = save_observations(observations_to_save)

            print(
                f"[DYNAMODB] Write completed | "
                f"New records: {db_result['written']}"
            )

        except Exception as error:

            database_status = "failed"

            print(
                f"[DYNAMODB ERROR] Write failed: {error}"
            )

    db_time = time.perf_counter() - db_start

    # Last stored observation for stations we could not fetch (labelled old).

    attach_last_known(failed_stations, deadline)

    # 5. POLLUTION RANKING
    # Only CURRENT PM2.5 readings compete. Stale readings are never ranked
    # as if they were current; they are listed separately, not dropped.

    pollution_ranking = sorted(
        [
            item for item in comparisons
            if is_current(item["pollution"]["pm25"])
        ],
        key=lambda x: x["pollution"]["pm25"]["value"]
    )

    older_pm25_readings = sorted(
        [
            {
                "station_id": item["station_id"],
                "station_name": item["station_name"],
                "distance_km": item["distance_km"],
                "value": item["pollution"]["pm25"]["value"],
                "unit": item["pollution"]["pm25"]["unit"],
                "observed_at": item["pollution"]["pm25"]["observed_at"],
                "age_minutes": item["pollution"]["pm25"]["age_minutes"],
                "freshness": item["pollution"]["pm25"]["freshness"],
                "source": SOURCE_NAME,
                "reason": "Too old to rank as a current reading"
            }
            for item in comparisons
            if item["pollution"]["pm25"]
            and item["pollution"]["pm25"]["state"] == "stale"
        ],
        key=lambda x: x["age_minutes"]
    )

    # 6. RELIABILITY RANKING

    reliability_ranking = sorted(
        comparisons,
        key=lambda x: (
            x["data_reliability"]["confidence"]["confidence_score"]
        ),
        reverse=True
    )

    # 7. PRACTICE DECISION

    practice_decision = generate_practice_decision(comparisons)

    # 8. DATA COVERAGE

    data_coverage = calculate_data_coverage(
        comparisons,
        len(stations),
        failed_stations,
        inactive_stations
    )

    total_time = time.perf_counter() - total_start

    print("\n========== PERFORMANCE SUMMARY ==========")
    print(f"Station discovery: {discovery_time:.2f}s")
    print(f"Parallel OpenAQ fetching: {parallel_fetch_time:.2f}s")
    print(f"Persistence step: {db_time:.2f}s ({database_status})")
    print(f"Stations discovered: {len(stations)}")
    print(f"Stations successfully compared: {len(comparisons)}")
    print(f"Stations failed: {len(failed_stations)}")
    print(f"Stations inactive: {len(inactive_stations)}")
    print(f"Database status: {database_status}")
    print(f"Total comparison time: {total_time:.2f}s")
    print("=========================================\n")

    stations_available = getattr(stations, "total_found", None)

    if stations_available is None:
        stations_available = len(stations)

    station_cap = getattr(stations, "cap", None)
    cap_applied = stations_available > len(stations)

    station_list_meta = getattr(stations, "cache", None)

    warnings = []

    if cap_applied:
        warnings.append(
            f"{stations_available} stations are in range; only the nearest "
            f"{len(stations)} were compared."
        )

    if deadline_reached:
        warnings.append(
            "The request time budget ran out; some stations are missing "
            "(see failed_stations)."
        )

    if station_list_meta and station_list_meta["stale"]:
        warnings.append(
            "Station list comes from an older cached copy because the data "
            "source could not be reached."
        )

    return {

        "ground_name": ground_name,

        "status": (
            "partial" if (failed_stations or deadline_reached) else "complete"
        ),

        "warnings": warnings,

        "station_selection": {
            "stations_available": stations_available,
            "stations_compared_limit": station_cap,
            "cap_applied": cap_applied,
        },

        "request": {
            "deadline_seconds": REQUEST_DEADLINE_SECONDS,
            "elapsed_seconds": round(total_time, 2),
            "deadline_reached": deadline_reached,
        },

        "data_sources": {
            "provider": get_provider().name,
            "station_list": station_list_meta,
        },

        "ground_coordinates": {
            "latitude": latitude,
            "longitude": longitude
        },

        "stations_found": len(stations),

        "stations_compared": len(comparisons),

        "pollution_ranking": pollution_ranking,

        "older_pm25_readings": older_pm25_readings,

        "reliability_ranking": reliability_ranking,

        "failed_stations": failed_stations,

        "inactive_stations": sorted(
            inactive_stations,
            key=lambda x: x["distance_km"]
        ),

        "freshness_policy": freshness_policy(),

        "practice_decision": practice_decision,

        "data_coverage": data_coverage,

    }