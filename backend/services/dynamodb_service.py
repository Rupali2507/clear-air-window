"""
Compatibility layer for the request path (compare_ground).

Observations are now stored one item per pollutant (see
services/observation_store.py), so PM2.5 and PM10 each keep their own
timestamp. The public functions below keep their old names and call
signatures so existing callers keep working.

The deterministic keys make writes idempotent: if the scheduled collector
and a user request see the same observation, it is stored once.
(Phase 3 moves this write out of the request path entirely.)
"""

from services.observation_store import (
    build_items_from_observation,
    write_readings,
)


def save_observations(observations):

    if not observations:
        return {"success": True, "written": 0, "duplicates": 0, "failed": 0}

    items = []

    for observation in observations:
        items.extend(
            build_items_from_observation(observation, collected_by="compare")
        )

    result = write_readings(items)

    return {
        "success": result["failed"] == 0,
        "written": result["new"],          # newly stored observations
        "duplicates": result["duplicate"],  # already stored, left untouched
        "failed": result["failed"],
    }


def save_observation(observation):
    """Retained for compatibility with code that writes a single observation."""

    result = save_observations([observation])

    return {
        "success": result["success"],
        "station_id": str(observation["station_id"]),
    }
