import pytest

from services import ground_comparison as gc


def item(station_id, distance, value, score, freshness="fresh", age=10):
    pm25 = None
    if value is not None:
        pm25 = {
            "value": value, "unit": "µg/m³",
            "observed_at": "2026-12-19T07:00:00Z", "age_minutes": age,
            "state": "current", "freshness": freshness,
        }
    return {
        "station_id": station_id,
        "station_name": f"Station {station_id}",
        "distance_km": distance,
        "pollution": {"pm25": pm25, "pm10": None},
        "data_reliability": {
            "freshness": {"status": freshness, "age_minutes": age},
            "confidence": {"confidence_score": score},
        },
    }


def comparison(name, items):
    return {
        "ground_name": name, "status": "complete", "warnings": [],
        "ground_coordinates": {"latitude": 25.6, "longitude": 85.1},
        "stations_found": len(items), "stations_compared": len(items),
        "reliability_ranking": items,
        "failed_stations": [], "inactive_stations": [],
    }


@pytest.fixture(autouse=True)
def patches(monkeypatch):
    monkeypatch.setattr(
        gc, "is_valid", lambda r: bool(r) and r.get("value") is not None)
    monkeypatch.setattr(
        gc, "station_window",
        lambda sid: {"status": "ok", "best_window": {"start_hour": 14}})


GROUND = {"ground_name": "A", "latitude": 25.6, "longitude": 85.1}


@pytest.mark.parametrize("bad", [
    [], [GROUND] * 5, [{"ground_name": "A"}],
    [{**GROUND, "latitude": 99}], [{**GROUND, "radius": 10}],
    [{**GROUND, "ground_name": " "}], "not a list",
])
def test_validation_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        gc.validate_grounds(bad)


def test_near_fresh_vs_far_stale(monkeypatch):
    data = {
        "Near": [item("1", 0.8, 90.0, 0.9, "fresh", 12)],
        "Far": [item("2", 14.0, 40.0, 0.2, "very_stale", 300)],
    }
    monkeypatch.setattr(
        gc, "compare_ground",
        lambda name, lat, lon, radius=25000, deadline_seconds=None:
            comparison(name, data[name]))

    out = gc.compare_grounds([
        {**GROUND, "ground_name": "Near"}, {**GROUND, "ground_name": "Far"}])
    near, far = out["grounds"]

    assert near["evidence_station"]["freshness"] == "fresh"
    assert far["evidence_station"]["freshness"] == "very_stale"
    assert far["evidence_station"]["distance_km"] == 14.0
    assert near["evidence_station"]["window"]["status"] == "ok"


def test_evidence_station_differs_from_nearest(monkeypatch):
    items = [
        item("far", 9.0, 60.0, 0.8),
        item("near", 1.0, None, 0.1, "very_stale", 600),
    ]
    monkeypatch.setattr(
        gc, "compare_ground",
        lambda name, lat, lon, radius=25000, deadline_seconds=None:
            comparison(name, items))

    result = gc.compare_grounds([GROUND])["grounds"][0]
    assert result["nearest_station"]["station_id"] == "near"
    assert result["evidence_station"]["station_id"] == "far"


def test_budget_exhausted_skips_grounds(monkeypatch):
    monkeypatch.setattr(gc, "TOTAL_BUDGET_SECONDS", 0)
    out = gc.compare_grounds([GROUND, GROUND])
    assert [g["status"] for g in out["grounds"]] == ["skipped", "skipped"]


def test_one_failing_ground_does_not_break_the_rest(monkeypatch):
    def fake(name, lat, lon, radius=25000, deadline_seconds=None):
        if name == "Bad":
            raise RuntimeError("boom")
        return comparison(name, [item("1", 1.0, 50.0, 0.9)])

    monkeypatch.setattr(gc, "compare_ground", fake)
    out = gc.compare_grounds([
        {**GROUND, "ground_name": "Bad"}, {**GROUND, "ground_name": "Good"}])
    assert out["grounds"][0]["status"] == "error"
    assert out["grounds"][1]["status"] == "complete"