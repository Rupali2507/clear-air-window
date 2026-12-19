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


# Freshness policy (minutes). Heuristic placeholders pending validation
# (audit #11), NOT an official standard.
#
# Indian government monitors (CPCB/DPCC/IMD, relayed through OpenAQ) publish
# HOURLY values, so the newest available reading is normally up to an hour old
# and often 1 to 2 hours old once publishing lag is added. Bands therefore
# allow one full reporting cycle plus lag before a reading stops counting as
# current. They should later be replaced by per-station cadence estimated from
# collected history (roadmap Phase 2 / 7).
FRESH_MAX_MINUTES = 75        # latest hourly value, normal lag
AGING_MAX_MINUTES = 150       # one late or missed cycle, still ranked as current
STALE_MAX_MINUTES = 360       # too old to rank as current, still shown
INACTIVE_AFTER_MINUTES = 24 * 60  # no reading for a day: station treated as inactive


def freshness_status(age_minutes):
    if age_minutes <= FRESH_MAX_MINUTES:
        return "fresh"

    if age_minutes <= AGING_MAX_MINUTES:
        return "aging"

    if age_minutes <= STALE_MAX_MINUTES:
        return "stale"

    return "very_stale"


def freshness_policy():
    """Thresholds in use, returned with every response so the UI never drifts."""
    return {
        "fresh_max_minutes": FRESH_MAX_MINUTES,
        "current_max_minutes": AGING_MAX_MINUTES,
        "stale_max_minutes": STALE_MAX_MINUTES,
        "inactive_after_minutes": INACTIVE_AFTER_MINUTES,
        "note": (
            "Government monitors report hourly, so the latest reading is "
            "normally up to an hour or two old. Heuristic thresholds."
        ),
    }


def calculate_freshness(timestamp):
    """
    Age of an observation and its freshness band.

    Bands come from the freshness policy constants above; they are heuristic
    placeholders pending validation (audit #11), not an official standard.
    """

    observed_at = datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    )

    now = datetime.now(timezone.utc)

    age_minutes = max(
        0,
        (now - observed_at).total_seconds() / 60
    )

    return {
        "age_minutes": round(age_minutes, 2),
        "status": freshness_status(age_minutes)
    }


def calculate_reliability(distance_km, age_minutes, pm25_available):
    """
    Heuristic data-reliability indicator for ONE pollutant at one station.

    ``pm25_available`` means "a valid reading exists for the pollutant being
    scored" (the name is historical). Weights and thresholds are fixed
    heuristics, not calibrated against measured error (audit #9, #10, #13):
    the score is NOT a probability, an accuracy figure or a safety measure.
    """

    # Distance score
    distance_score = max(
        0,
        100 - (distance_km * 10)
    )

    # Freshness score
    freshness_score = {
        "fresh": 100,
        "aging": 75,
        "stale": 40,
        "very_stale": 10
    }[freshness_status(age_minutes)]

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
        "confidence_label": label,
        "score_type": "heuristic_reliability_indicator"
    }