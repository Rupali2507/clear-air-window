import boto3
import os
from decimal import Decimal

dynamodb = boto3.resource(
    "dynamodb",
    region_name="ap-southeast-2"
)

TABLE_NAME = os.getenv(
    "DYNAMODB_TABLE",
    "ClearAirObservations"
)

table = dynamodb.Table(TABLE_NAME)


def convert_to_decimal(value):
    if value is None:
        return None

    return Decimal(str(value))


def build_observation_item(observation):

    item = {
        "station_id": str(observation["station_id"]),
        "observed_at": observation["observed_at"],
        "station_name": observation["station_name"],
        "source": "OpenAQ"
    }

    pm25 = observation.get("pm25")
    pm10 = observation.get("pm10")

    if pm25:
        item["pm25"] = convert_to_decimal(pm25["value"])
        item["pm25_unit"] = pm25["unit"]
        item["pm25_observed_at"] = pm25["observed_at"]

    if pm10:
        item["pm10"] = convert_to_decimal(pm10["value"])
        item["pm10_unit"] = pm10["unit"]
        item["pm10_observed_at"] = pm10["observed_at"]

    return item


def save_observations(observations):

    if not observations:
        return {
            "success": True,
            "written": 0
        }

    items = [
        build_observation_item(observation)
        for observation in observations
    ]

    # Boto3 automatically groups writes into batches
    # and retries unprocessed items.
    with table.batch_writer() as batch:

        for item in items:
            batch.put_item(Item=item)

    return {
        "success": True,
        "written": len(items)
    }


def save_observation(observation):
    """
    Retained for compatibility with any existing code
    that writes a single observation.
    """

    result = save_observations([observation])

    return {
        "success": result["success"],
        "station_id": str(observation["station_id"])
    }