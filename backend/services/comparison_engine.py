import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from services.station_service import discover_stations
from services.aqi_service import get_station_data
from services.dynamodb_service import save_observations
from services.practice_decision import generate_practice_decision
from services.intelligence import (
    calculate_distance,
    calculate_freshness,
    calculate_reliability
)


MAX_WORKERS = 5


def calculate_data_coverage(comparisons, total_stations):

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
        "stations_with_pm25": sum(
            1 for station in comparisons
            if station["pollution"]["pm25"] is not None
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

            continue

        try:

            distance = calculate_distance(
                latitude,
                longitude,
                station["latitude"],
                station["longitude"]
            )

            observations = data["observations"]

            pollutants = {}

            for observation in observations:

                parameter = observation["parameter"]

                if parameter in ["pm25", "pm10"]:

                    pollutants[parameter] = {
                        "value": observation["value"],
                        "unit": observation["unit"],
                        "observed_at": observation["observed_at"],
                        "age_minutes": observation["age_minutes"],
                        "freshness": observation["freshness"]
                    }

            # DATA RELIABILITY

            pm25 = pollutants.get("pm25")

            if pm25:

                freshness = calculate_freshness(
                    pm25["observed_at"]
                )

                reliability = calculate_reliability(
                    distance,
                    freshness["age_minutes"],
                    True
                )

            else:

                freshness = {
                    "age_minutes": None,
                    "status": "unavailable"
                }

                reliability = {
                    "confidence_score": 0,
                    "confidence_label": "Insufficient data"
                }

            # POLLUTION MEASUREMENTS

            pollution = {
                "pm25": pollutants.get("pm25"),
                "pm10": pollutants.get("pm10"),
                "assessment": "Raw pollutant concentrations; not AQI"
            }

            # COLLECT OBSERVATIONS FOR BATCH WRITE

            available_timestamps = [
                pollutant["observed_at"]
                for pollutant in pollutants.values()
            ]

            if available_timestamps:

                latest_timestamp = max(available_timestamps)

                observations_to_save.append({
                    "station_id": station_id,
                    "station_name": station["station_name"],
                    "observed_at": latest_timestamp,
                    "pm25": pollutants.get("pm25"),
                    "pm10": pollutants.get("pm10")
                })

            # INCLUDE STATION IN COMPARISON

            comparisons.append({

                "station_id": station_id,

                "station_name": station["station_name"],

                "coordinates": {
                    "latitude": station["latitude"],
                    "longitude": station["longitude"]
                },

                "distance_km": distance,

                "pollution": pollution,

                "data_reliability": {
                    "freshness": freshness,
                    "confidence": reliability
                }

            })

        except Exception as error:

            print(
                f"[ERROR] Station {station_id} processing failed: {error}"
            )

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

    pollution_ranking = sorted(
        [
            item for item in comparisons
            if item["pollution"]["pm25"] is not None
        ],
        key=lambda x: x["pollution"]["pm25"]["value"]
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
        len(stations)
    )

    total_time = time.perf_counter() - total_start

    print("\n========== PERFORMANCE SUMMARY ==========")
    print(f"Station discovery: {discovery_time:.2f}s")
    print(f"Parallel OpenAQ fetching: {parallel_fetch_time:.2f}s")
    print(f"DynamoDB batch write: {db_time:.2f}s")
    print(f"Stations discovered: {len(stations)}")
    print(f"Stations successfully compared: {len(comparisons)}")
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

        "reliability_ranking": reliability_ranking,

        "practice_decision": practice_decision,

        "data_coverage": data_coverage,

    }