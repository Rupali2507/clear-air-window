from services.station_service import discover_stations
from services.aqi_service import get_station_data
from services.dynamodb_service import save_observation
from services.intelligence import (
    calculate_distance,
    calculate_freshness,
    calculate_reliability
)


def compare_ground(
    ground_name,
    latitude,
    longitude,
    radius=25000
):

    stations = discover_stations(
        latitude,
        longitude,
        radius
    )

    comparisons = []

    for station in stations:

        distance = calculate_distance(
            latitude,
            longitude,
            station["latitude"],
            station["longitude"]
        )

        try:
            data = get_station_data(station["station_id"])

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

            # DATA RELIABILITY ASSESSMENT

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
            # Keep concentrations separate from reliability.

            pollution = {
                "pm25": pollutants.get("pm25"),
                "pm10": pollutants.get("pm10"),
                "assessment": "Raw pollutant concentrations; not AQI"
            }
            # STORE ACTUAL STATION OBSERVATIONS IN DYNAMODB

            available_timestamps = [
                pollutant["observed_at"]
                for pollutant in pollutants.values()
            ]

            if available_timestamps:

                latest_timestamp = max(available_timestamps)

                save_observation({
                    "station_id": station["station_id"],
                    "station_name": station["station_name"],
                    "observed_at": latest_timestamp,
                    "pm25": pollutants.get("pm25"),
                    "pm10": pollutants.get("pm10")
                })

            

                comparisons.append({

                    "station_id": station["station_id"],

                    "station_name": station["station_name"],

                    # Actual monitoring station coordinates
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
                f"Station {station['station_id']} failed: {error}"
            )

    # RANKING 1: LOWER REPORTED PM2.5 FIRST
    # This is a concentration comparison, not a safety ranking.

    pollution_ranking = sorted(
        [
            item for item in comparisons
            if item["pollution"]["pm25"] is not None
        ],
        key=lambda x: x["pollution"]["pm25"]["value"]
    )

    # RANKING 2: HIGHEST DATA CONFIDENCE FIRST

    reliability_ranking = sorted(
        comparisons,
        key=lambda x: (
            x["data_reliability"]["confidence"]["confidence_score"]
        ),
        reverse=True
    )

    return {

        "ground_name": ground_name,

        "ground_coordinates": {
            "latitude": latitude,
            "longitude": longitude
        },

        "stations_found": len(stations),

        "stations_compared": len(comparisons),

        "pollution_ranking": pollution_ranking,

        "reliability_ranking": reliability_ranking

    }