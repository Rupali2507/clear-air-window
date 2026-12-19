from datetime import datetime, timezone

from services.demo_scenario import demo_response

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)


def test_demo_recommends_the_near_fresh_ground_with_a_time():
    out = demo_response(NOW)
    decision = out["decision"]
    assert out["demo"] is True
    assert decision["status"] == "recommended"
    assert decision["recommended"]["ground_name"] == "NIT Patna Cricket Ground"
    assert decision["recommended"]["confidence"] == "High"
    assert "2 pm to 4 pm" in decision["headline"]


def test_far_stale_ground_reads_lower_but_is_flagged_and_not_chosen():
    decision = demo_response(NOW)["decision"]
    far = next(e for e in decision["ranking"]
               if e["ground_name"] == "Danapur Cantonment Ground")
    assert far["confidence"] == "Low"
    assert far["value"] < decision["recommended"]["value"]
    assert "note" in far
    assert far["rank"] == 3


def test_closest_station_without_pm25_is_not_the_evidence_station():
    ground = demo_response(NOW)["grounds"][2]
    assert ground["nearest_station"]["pm25"] is None
    assert ground["evidence_station"]["station_id"] == "demo-6"