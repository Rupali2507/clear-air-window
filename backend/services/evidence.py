"""
Evidence-integrity helpers (Roadmap Phase 1).

Every pollutant reading is evaluated on its OWN value, unit and timestamp.
Readings are never altered, averaged or fabricated: problems are reported as
an explicit ``state`` plus human-readable reasons and warnings.

Reading states
--------------
ok               valid and current (freshness "fresh" or "aging")
stale            valid but too old to rank as a current reading
inactive         older than INACTIVE_AFTER_MINUTES; the sensor has effectively
                 stopped reporting (never ranked, stored or used as evidence)
invalid          rejected (bad value, unit or timestamp); never ranked or stored
missing          the station reported no reading for this pollutant
unsupported      the station has no sensor for this pollutant
upstream_error   fetching the station from the data source failed
processing_error the station was fetched but could not be processed


"""

import math
from datetime import datetime, timezone

from services.intelligence import (
    INACTIVE_AFTER_MINUTES,
    calculate_distance,
    calculate_freshness,
    calculate_reliability,
)

SOURCE_NAME = "OpenAQ"
POLLUTANTS = ("pm25", "pm10")

STATE_OK = "ok"
STATE_STALE = "stale"
STATE_INACTIVE = "inactive"
STATE_INVALID = "invalid"
STATE_MISSING = "missing"
STATE_UNSUPPORTED = "unsupported"
STATE_UPSTREAM_ERROR = "upstream_error"
STATE_PROCESSING_ERROR = "processing_error"

# Freshness statuses that may compete in a "current conditions" ranking.
CURRENT_FRESHNESS = ("fresh", "aging")

EXPECTED_UNIT = "ug/m3"  # normalised form of µg/m³

# Implausibly high values are FLAGGED, never removed or changed.
PLAUSIBLE_MAX = {"pm25": 1000.0, "pm10": 2000.0}

# Timestamps further than this in the future are rejected as untrustworthy.
FUTURE_TOLERANCE_MINUTES = 15

# Two sensors for the same pollutant are flagged as conflicting only when they
# differ by more than BOTH of these.
CONFLICT_RELATIVE_TOLERANCE = 0.25
CONFLICT_MIN_ABSOLUTE = 5.0

# Stations closer than this are flagged as possible duplicates.
DUPLICATE_DISTANCE_KM = 0.05


def normalise_unit(unit):
    if unit is None:
        return None

    return (
        str(unit)
        .strip()
        .lower()
        .replace("\u00b5", "u")   # micro sign
        .replace("\u03bc", "u")   # Greek mu
        .replace("\u00b3", "3")   # superscript three
    )


def parse_timestamp(timestamp):
    """Return an aware datetime, or None if missing/unparseable/naive."""
    if not isinstance(timestamp, str) or not timestamp:
        return None

    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        return None

    return parsed


def evaluate_reading(parameter, observation, now=None):
    """
    Validate one observation and describe its evidence quality.
    The raw value, unit and timestamp are always returned exactly as received.
    """
    now = now or datetime.now(timezone.utc)

    value = observation.get("value")
    unit = observation.get("unit")
    observed_at = observation.get("observed_at")

    reading = {
        "value": value,
        "unit": unit,
        "observed_at": observed_at,
        "age_minutes": None,
        "freshness": None,
        "source": SOURCE_NAME,
        "state": STATE_INVALID,
        "state_reason": None,
        "warnings": [],
    }

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        reading["state_reason"] = "value is not a finite number"
        return reading

    if value < 0:
        reading["state_reason"] = "negative concentration"
        return reading

    if normalise_unit(unit) != EXPECTED_UNIT:
        reading["state_reason"] = f"unexpected unit: {unit!r}"
        return reading

    parsed = parse_timestamp(observed_at)

    if parsed is None:
        reading["state_reason"] = (
            "timestamp is missing, unparseable or has no timezone"
        )
        return reading

    minutes_ahead = (parsed - now).total_seconds() / 60

    if minutes_ahead > FUTURE_TOLERANCE_MINUTES:
        reading["state_reason"] = "timestamp is in the future"
        return reading

    freshness = calculate_freshness(observed_at)

    reading["age_minutes"] = freshness["age_minutes"]
    reading["freshness"] = freshness["status"]

    if freshness["age_minutes"] > INACTIVE_AFTER_MINUTES:
        reading["state"] = STATE_INACTIVE
        reading["state_reason"] = (
            "no reading within the last "
            f"{INACTIVE_AFTER_MINUTES // 60} hours; sensor appears inactive"
        )
        return reading

    if freshness["status"] in CURRENT_FRESHNESS:
        reading["state"] = STATE_OK
    else:
        reading["state"] = STATE_STALE
        reading["state_reason"] = (
            f"observation is {freshness['age_minutes']} minutes old "
            f"({freshness['status']})"
        )

    limit = PLAUSIBLE_MAX.get(parameter)

    if limit is not None and value > limit:
        reading["warnings"].append(
            f"value exceeds the plausibility bound of {limit:g} ug/m3; "
            "reported as received, verify the sensor"
        )

    return reading


def select_reading(parameter, observations, now=None):
    """
    Choose the reading to represent one pollutant at one station.

    Several sensors can report the same pollutant. The most recent VALID
    reading is used; the others are kept under ``alternative_readings`` and a
    warning is added when they disagree materially. If no reading is valid,
    an invalid one is returned so its rejection reason stays visible.
    """
    candidates = [
        evaluate_reading(parameter, observation, now)
        for observation in observations
        if observation.get("parameter") == parameter
    ]

    if not candidates:
        return None

    valid = [
        c for c in candidates
        if c["state"] not in (STATE_INVALID, STATE_INACTIVE)
    ]

    if not valid:
        # Keep the most informative rejected reading: an inactive sensor's
        # last-seen time, otherwise the first invalid reading's reason.
        inactive = [c for c in candidates if c["state"] == STATE_INACTIVE]
        return max(inactive, key=lambda c: c["observed_at"]) if inactive else candidates[0]

    chosen = max(valid, key=lambda c: c["observed_at"])
    others = [c for c in valid if c is not chosen]

    if others:
        chosen["alternative_readings"] = [
            {"value": c["value"], "observed_at": c["observed_at"]}
            for c in others
        ]

        for other in others:
            difference = abs(other["value"] - chosen["value"])
            largest = max(abs(other["value"]), abs(chosen["value"]))

            if (
                difference > CONFLICT_MIN_ABSOLUTE
                and difference > CONFLICT_RELATIVE_TOLERANCE * largest
            ):
                chosen["warnings"].append(
                    "multiple sensors report materially different values "
                    "for this pollutant"
                )
                break

    return chosen


def is_valid(reading):
    return bool(reading) and reading["state"] in (STATE_OK, STATE_STALE)


def is_current(reading):
    return bool(reading) and reading["state"] == STATE_OK


def describe_state(parameter, reading, available_parameters=None):
    """Explicit data state for one pollutant at one station."""
    if reading is None:
        if (
            available_parameters is not None
            and parameter not in available_parameters
        ):
            return {
                "state": STATE_UNSUPPORTED,
                "reason": "station has no sensor for this pollutant",
            }

        return {
            "state": STATE_MISSING,
            "reason": "no measurement reported",
        }

    return {"state": reading["state"], "reason": reading["state_reason"]}


def build_station_reliability(distance_km, readings):
    """
    Reliability evidence per pollutant, each from its OWN timestamp.

    The top-level ``freshness`` / ``confidence`` keys (kept for API
    compatibility) use PM2.5 when it has a valid reading, otherwise PM10;
    ``basis`` says which. A station only becomes "unavailable" when neither
    pollutant has a valid reading.
    """
    by_pollutant = {}

    for parameter in POLLUTANTS:
        reading = readings.get(parameter)

        if is_valid(reading):
            by_pollutant[parameter] = {
                "freshness": {
                    "age_minutes": reading["age_minutes"],
                    "status": reading["freshness"],
                },
                "confidence": calculate_reliability(
                    distance_km,
                    reading["age_minutes"],
                    True,  # a valid reading exists for this pollutant
                ),
            }
        else:
            by_pollutant[parameter] = {
                "freshness": {"age_minutes": None, "status": "unavailable"},
                "confidence": {
                    "confidence_score": 0,
                    "confidence_label": "Insufficient data",
                },
            }

    basis = next(
        (p for p in POLLUTANTS if is_valid(readings.get(p))),
        None,
    )

    top = by_pollutant[basis] if basis else by_pollutant["pm25"]

    return {
        "freshness": top["freshness"],
        "confidence": top["confidence"],
        "basis": basis,
        "by_pollutant": by_pollutant,
    }


def collect_station_issues(readings):
    """Flat list of data-quality issues for one station."""
    issues = []

    for parameter in POLLUTANTS:
        reading = readings.get(parameter)

        if not reading:
            continue

        if reading["state"] == STATE_INVALID:
            issues.append({
                "code": "invalid_reading",
                "parameter": parameter,
                "message": reading["state_reason"],
            })

        for warning in reading["warnings"]:
            issues.append({
                "code": "warning",
                "parameter": parameter,
                "message": warning,
            })

    return issues


def flag_possible_duplicates(comparisons):
    """
    Flag (never merge or remove) stations at near-identical coordinates, so
    the user can see that two readings may come from the same location.
    """
    for i, first in enumerate(comparisons):
        for second in comparisons[i + 1:]:
            distance = calculate_distance(
                first["coordinates"]["latitude"],
                first["coordinates"]["longitude"],
                second["coordinates"]["latitude"],
                second["coordinates"]["longitude"],
            )

            if distance <= DUPLICATE_DISTANCE_KM:
                for station, other in ((first, second), (second, first)):
                    station["data_issues"].append({
                        "code": "possible_duplicate_station",
                        "parameter": None,
                        "message": (
                            "very close to station "
                            f"{other['station_id']} "
                            f"({other['station_name']}); "
                            "readings may overlap"
                        ),
                    })