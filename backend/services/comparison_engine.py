import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from services.station_service import discover_stations
from services.aqi_service import get_station_data
from services.dynamodb_service import save_observations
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
    select_reading,
)


MAX_WORKERS = 5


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


def describe_failure(station, state, error):
    """Short, safe description of why a station is missing from results."""
    return {
        "station_id": station["station_id"],
        "station_name": station.get("station_name"),
        "state": state,
        "reason": f"{type(error).__name__}: {str(error)[:200]}"
    }


def compare_ground(ground_name, latitude, longitude, radius=25000):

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

    if stations:

        worker_count = min(MAX_WORKERS, len(stations))

        print(
            f"[PARALLEL FETCH] Starting {len(stations)} stations "
            f"with {worker_count} workers"
        )

        with ThreadPoolExecutor(max_workers=worker_count) as executor:

            futures = {
                executor.submit(fetch_station_data, station): station
                for station in stations
            }

            for future in as_completed(futures):

                fetched_results.append(future.result())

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

    # 4. BATCH WRITE TO DYNAMODB

    db_start = time.perf_counter()

    database_status = "success"

    try:

        db_result = save_observations(observations_to_save)

        print(
            f"[DYNAMODB] Batch write completed | "
            f"Records: {db_result['written']}"
        )

    except Exception as error:

        database_status = "failed"

        print(
            f"[DYNAMODB ERROR] Batch write failed: {error}"
        )

    db_time = time.perf_counter() - db_start

    print(
        f"[PROFILE] DynamoDB batch write: {db_time:.2f}s | "
        f"Status: {database_status}"
    )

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
    print(f"DynamoDB batch write: {db_time:.2f}s")
    print(f"Stations discovered: {len(stations)}")
    print(f"Stations successfully compared: {len(comparisons)}")
    print(f"Stations failed: {len(failed_stations)}")
    print(f"Stations inactive: {len(inactive_stations)}")
    print(f"Database status: {database_status}")
    print(f"Total comparison time: {total_time:.2f}s")
    print("=========================================\n")

    return {

        "ground_name": ground_name,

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