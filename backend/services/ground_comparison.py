"""Multi-ground comparison (Task 2)."""
import os
import time

from services.cache import cache
from services.comparison_engine import compare_ground
from services.evidence import is_valid
from services.hourly_profile import profile_for_station
from services.http_client import ProviderUnavailable
from services.decision import decide
MAX_GROUNDS = 4
TOTAL_BUDGET_SECONDS = float(os.getenv("MULTI_GROUND_BUDGET_SECONDS", "24"))
MIN_GROUND_SECONDS = 4.0
PROFILE_TTL_SECONDS = 3600
PROFILE_STATIONS_PER_GROUND = 3


def validate_grounds(grounds):
    if not isinstance(grounds, list) or not 1 <= len(grounds) <= MAX_GROUNDS:
        raise ValueError(f"Provide between 1 and {MAX_GROUNDS} grounds")

    clean = []
    for index, ground in enumerate(grounds, start=1):
        try:
            name = str(ground["ground_name"]).strip()
            latitude = float(ground["latitude"])
            longitude = float(ground["longitude"])
            radius = int(ground.get("radius", 25000))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError(
                f"Ground {index} needs ground_name, latitude and longitude"
            ) from None

        if not name:
            raise ValueError(f"Ground {index} needs a name")
        if not -90 <= latitude <= 90:
            raise ValueError(f"Ground {index}: invalid latitude")
        if not -180 <= longitude <= 180:
            raise ValueError(f"Ground {index}: invalid longitude")
        if not 1000 <= radius <= 50000:
            raise ValueError(
                f"Ground {index}: radius must be between 1000 and 50000 metres"
            )

        clean.append({
            "ground_name": name,
            "latitude": latitude,
            "longitude": longitude,
            "radius": radius,
        })
    return clean


def _compute_window(station_id):
    result = profile_for_station(station_id, "pm25", days=14)
    return {
        "status": result["status"],
        "days_of_history": result["days_of_history"],
        "observations": result["observations"],
        "best_window": result["best_window"],
        "runner_up": result["runner_up"],
        "hourly": [
            {"hour": hour, **values}
            for hour, values in sorted(result["profile"].items())
        ],
    }


def station_window(station_id):
    """Best practice window for a station, cached for an hour."""
    try:
        value, meta = cache.get_or_fetch(
            f"profile:pm25:{station_id}",
            PROFILE_TTL_SECONDS,
            lambda: _compute_window(station_id),
        )
        return {**value, "cache": meta}
    except Exception as error:
        print(f"[PROFILE ERROR] station {station_id}: {error}")
        return {
            "status": "unavailable",
            "days_of_history": 0,
            "observations": 0,
            "best_window": None,
            "runner_up": None,
            "hourly": [],
            "cache": None,
        }


def _station_view(item):
    pm25 = item["pollution"].get("pm25")
    reliability = item["data_reliability"]
    return {
        "station_id": item["station_id"],
        "station_name": item["station_name"],
        "distance_km": item["distance_km"],
        "pm25": (
            {
                "value": pm25.get("value"),
                "unit": pm25.get("unit"),
                "observed_at": pm25.get("observed_at"),
                "age_minutes": pm25.get("age_minutes"),
                "freshness": pm25.get("freshness"),
                "state": pm25.get("state"),
            }
            if is_valid(pm25) else None
        ),
        "freshness": reliability["freshness"]["status"],
        "age_minutes": reliability["freshness"]["age_minutes"],
        "confidence_score": reliability["confidence"]["confidence_score"],
    }


def _summarise(comparison):
    views = [_station_view(i) for i in comparison["reliability_ranking"]]
    candidates = [v for v in views if v["pm25"]][:PROFILE_STATIONS_PER_GROUND]

    for view in candidates:
        view["window"] = station_window(view["station_id"])

    nearest = min(views, key=lambda v: v["distance_km"], default=None)

    return {
        "ground_name": comparison["ground_name"],
        "status": comparison["status"],
        "warnings": comparison["warnings"],
        "coordinates": comparison["ground_coordinates"],
        "stations_found": comparison["stations_found"],
        "stations_compared": comparison["stations_compared"],
        "stations": views,
        "nearest_station": nearest,
        "evidence_station": candidates[0] if candidates else None,
        "failed_stations": comparison["failed_stations"],
        "inactive_stations": comparison["inactive_stations"],
    }


def compare_grounds(grounds):
    grounds = validate_grounds(grounds)
    start = time.monotonic()
    results = []
    last_unavailable = None
    for index, ground in enumerate(grounds):
        remaining = TOTAL_BUDGET_SECONDS - (time.monotonic() - start)
        budget = remaining / (len(grounds) - index)

        if budget < MIN_GROUND_SECONDS:
            results.append({
                "ground_name": ground["ground_name"],
                "status": "skipped",
                "reason": "The request time budget was used up.",
            })
            continue

        try:
            comparison = compare_ground(
                ground["ground_name"],
                ground["latitude"],
                ground["longitude"],
                ground["radius"],
                deadline_seconds=budget,
            )
            results.append(_summarise(comparison))
        except ProviderUnavailable as error:
            print(f"[GROUND UNAVAILABLE] {ground['ground_name']}: {error}")
            last_unavailable = error
            results.append({
                "ground_name": ground["ground_name"],
                "status": "error",
                "code": "upstream_unavailable",
                "reason": "The air-quality data source could not be reached.",
            })
        except Exception as error:
            print(f"[GROUND ERROR] {ground['ground_name']}: {error}")
            results.append({
                "ground_name": ground["ground_name"],
                "status": "error",
                "reason": "Could not compare this ground.",
            })
    attempted = [r for r in results if r["status"] != "skipped"]
    if attempted and all(
        r.get("code") == "upstream_unavailable" for r in attempted
    ):
        raise last_unavailable        

    try:
        decision = decide(results)
    except Exception as error:
        print(f"[DECISION ERROR] {error}")
        decision = None

    return {
        "grounds": results,
        "decision": decision,
        "request": {
            "grounds_requested": len(grounds),
            "budget_seconds": TOTAL_BUDGET_SECONDS,
            "elapsed_seconds": round(time.monotonic() - start, 2),
        },
    }