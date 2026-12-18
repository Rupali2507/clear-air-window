import json
from services.comparison_engine import compare_ground


def lambda_handler(event, context):

    try:
        body = event.get("body")

        if isinstance(body, str):
            body = json.loads(body)
        elif body is None:
            body = event

        ground_name = body["ground_name"]
        latitude = float(body["latitude"])
        longitude = float(body["longitude"])

        radius = int(body.get("radius", 25000))

        if not (-90 <= latitude <= 90):
            raise ValueError("Invalid latitude")

        if not (-180 <= longitude <= 180):
            raise ValueError("Invalid longitude")

        if not (1000 <= radius <= 50000):
            raise ValueError("Radius must be between 1000 and 50000 metres")

        result = compare_ground(
            ground_name,
            latitude,
            longitude,
            radius
        )

        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*"
            },
            "body": json.dumps(result, default=str)
        }

    except (KeyError, ValueError, TypeError) as error:

        return {
            "statusCode": 400,
            "body": json.dumps({
                "error": str(error)
            })
        }

    except Exception as error:

        print("Lambda error:", str(error))

        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": "Internal server error"
            })
        }