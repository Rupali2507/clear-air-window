import json
from services.demo_scenario import demo_response
from services.comparison_engine import compare_ground
from services.http_client import CircuitOpenError, ProviderUnavailable
from services.rate_limit import client_key, limiter
from services.ground_comparison import compare_grounds
CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*"
}


def _response(status, body, extra_headers=None):
    return {
        "statusCode": status,
        "headers": {**CORS_HEADERS, **(extra_headers or {})},
        "body": json.dumps(body, default=str)
    }


def lambda_handler(event, context):

    try:
        allowed, retry_after = limiter.allow(client_key(event))

        if not allowed:
            return _response(
                429,
                {
                    "error": "Too many requests. Please wait and try again.",
                    "code": "rate_limited",
                    "retry_after_seconds": retry_after
                },
                {"Retry-After": str(retry_after)}
            )

        body = event.get("body")

        if isinstance(body, str):
            body = json.loads(body)
        elif body is None:
            body = event
        if body.get("demo"):
            return _response(200, demo_response())
        if "grounds" in body:
            # One multi-ground request makes up to one upstream comparison
            # per ground, so it spends one rate-limit token per ground.
            grounds = body["grounds"]
            units = len(grounds) if isinstance(grounds, list) else 1
            units = min(max(units, 1), 4)

            for _ in range(units - 1):
                allowed, retry_after = limiter.allow(client_key(event))

                if not allowed:
                    return _response(
                        429,
                        {
                            "error": "Too many requests. Please wait and try again.",
                            "code": "rate_limited",
                            "retry_after_seconds": retry_after
                        },
                        {"Retry-After": str(retry_after)}
                    )

            return _response(200, compare_grounds(grounds))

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

        return _response(200, result)

    except (KeyError, ValueError, TypeError) as error:

        return _response(400, {"error": str(error), "code": "bad_request"})

    except ProviderUnavailable as error:

        # The data source cannot be used and nothing usable is cached.
        # Say so plainly instead of timing out or guessing.
        print("Data source unavailable:", str(error))

        retry = 30 if isinstance(error, CircuitOpenError) else 15

        return _response(
            503,
            {
                "error": (
                    "The air-quality data source is temporarily unavailable. "
                    "No readings could be retrieved."
                ),
                "code": "upstream_unavailable",
                "retry_after_seconds": retry
            },
            {"Retry-After": str(retry)}
        )

    except Exception as error:

        print("Lambda error:", str(error))

        return _response(
            500,
            {"error": "Internal server error", "code": "internal_error"}
        )
