"""Seeded demo scenario (Task 6).

Fixed, clearly labelled demo data that runs through the REAL decision logic,
so a demo shows the hard case from the problem statement: a ground with a
station next door versus a ground with only a distant, hours-old reading
that happens to read lower.
"""
from datetime import datetime, timedelta, timezone

from services.decision import decide
from services.intelligence import (
    AGING_MAX_MINUTES,
    calculate_reliability,
    freshness_status,
)

NOTICE = "Demo data: a seeded scenario, not live readings."


def _stamp(now, age_minutes):
    return (now - timedelta(minutes=age_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _view(station_id, name, distance_km, value, age_minutes, now):
    if value is None:
        return {
            "station_id": station_id,
            "station_name": name,
            "distance_km": distance_km,
            "pm25": None,
            "freshness": "unavailable",
            "age_minutes": None,
            "confidence_score": calculate_reliability(
                distance_km, 99999, False)["confidence_score"],
        }

    freshness = freshness_status(age_minutes)
    return {
        "station_id": station_id,
        "station_name": name,
        "distance_km": distance_km,
        "pm25": {
            "value": value,
            "unit": "µg/m³",
            "observed_at": _stamp(now, age_minutes),
            "age_minutes": age_minutes,
            "freshness": freshness,
            "state": "current" if age_minutes <= AGING_MAX_MINUTES else "stale",
        },
        "freshness": freshness,
        "age_minutes": age_minutes,
        "confidence_score": calculate_reliability(
            distance_km, age_minutes, True)["confidence_score"],
    }


def _window(start, median, p75, days=9):
    return {
        "status": "ok",
        "days_of_history": days,
        "observations": days * 24,
        "best_window": {
            "start_hour": start,
            "end_hour": start + 2,
            "median": median,
            "p75": p75,
            "min_days": days,
        },
        "runner_up": None,
        "hourly": [],
        "cache": None,
    }


def _ground(name, stations, evidence_id, window, warnings=()):
    nearest = min(stations, key=lambda s: s["distance_km"])
    evidence = {
        **next(s for s in stations if s["station_id"] == evidence_id),
        "window": window,
    }
    return {
        "ground_name": name,
        "status": "complete",
        "warnings": list(warnings),
        "coordinates": None,
        "stations_found": len(stations),
        "stations_compared": len(stations),
        "stations": stations,
        "nearest_station": nearest,
        "evidence_station": evidence,
        "failed_stations": [],
        "inactive_stations": [],
    }


def demo_response(now=None):
    now = now or datetime.now(timezone.utc)

    grounds = [
        _ground(
            "NIT Patna Cricket Ground",
            [
                _view("demo-1", "Demo Station 1", 0.8, 78.0, 25, now),
                _view("demo-2", "Demo Station 2", 6.4, 85.0, 40, now),
            ],
            "demo-1",
            _window(14, 55.0, 62.0),
        ),
        _ground(
            "Gandhi Maidan",
            [_view("demo-3", "Demo Station 3", 4.2, 91.0, 200, now)],
            "demo-3",
            _window(15, 78.0, 85.0),
        ),
        _ground(
            "Danapur Cantonment Ground",
            [
                _view("demo-5", "Demo Station 5", 5.5, None, None, now),
                _view("demo-6", "Demo Station 6", 14.0, 41.0, 480, now),
            ],
            "demo-6",
            _window(13, 34.0, 38.0),
            warnings=["Only a distant station has a PM2.5 reading for this ground."],
        ),
    ]

    return {
        "demo": True,
        "notice": NOTICE,
        "grounds": grounds,
        "decision": decide(grounds),
        "request": {
            "grounds_requested": len(grounds),
            "budget_seconds": 0,
            "elapsed_seconds": 0,
        },
    }