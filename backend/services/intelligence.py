import math
from datetime import datetime, timezone


def calculate_distance(lat1, lon1, lat2, lon2):
    """
    Calculate distance between two geographic coordinates.
    Returns distance in kilometres.
    """

    R = 6371

    lat1, lon1, lat2, lon2 = map(
        math.radians,
        [lat1, lon1, lat2, lon2]
    )

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return round(R * c, 2)


def calculate_freshness(timestamp):

    observed_at = datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    )

    now = datetime.now(timezone.utc)

    age_minutes = max(
        0,
        (now - observed_at).total_seconds() / 60
    )

    if age_minutes <= 30:
        status = "fresh"

    elif age_minutes <= 60:
        status = "aging"

    elif age_minutes <= 180:
        status = "stale"

    else:
        status = "very_stale"

    return {
        "age_minutes": round(age_minutes, 2),
        "status": status
    }


def calculate_reliability(distance_km, age_minutes, pm25_available):

    # Distance score
    distance_score = max(
        0,
        100 - (distance_km * 10)
    )

    # Freshness score
    if age_minutes <= 30:
        freshness_score = 100
    elif age_minutes <= 60:
        freshness_score = 75
    elif age_minutes <= 180:
        freshness_score = 40
    else:
        freshness_score = 10

    # Pollutant availability
    availability_score = 100 if pm25_available else 0

    confidence = (
        0.4 * distance_score
        + 0.4 * freshness_score
        + 0.2 * availability_score
    )

    if confidence >= 80:
        label = "High"

    elif confidence >= 50:
        label = "Medium"

    else:
        label = "Low"

    return {
        "confidence_score": round(confidence, 2),
        "confidence_label": label
    }
