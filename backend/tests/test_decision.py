from services.decision import decide


def ground(name, distance, value, age, window=None):
    ev = {
        "station_id": name,
        "station_name": f"{name} station",
        "distance_km": distance,
        "age_minutes": age,
        "pm25": {"value": value},
        "window": {"status": "ok", "best_window": window} if window
        else {"status": "insufficient_history", "best_window": None},
    }
    return {"ground_name": name, "evidence_station": ev}


def w(start, p75):
    return {"start_hour": start, "end_hour": start + 2,
            "median": p75 - 5, "p75": p75, "min_days": 7}


def test_near_fresh_beats_far_stale_even_when_far_reads_lower():
    out = decide([
        ground("Near", 0.8, 90.0, 12),
        ground("Far", 14.0, 40.0, 500),
    ])
    assert out["recommended"]["ground_name"] == "Near"
    assert out["status"] == "recommended"
    far = [e for e in out["ranking"] if e["ground_name"] == "Far"][0]
    assert far["confidence"] == "Low"
    assert "note" in far


def test_only_weak_evidence_is_tentative():
    out = decide([ground("Far", 14.0, 40.0, 500)])
    assert out["status"] == "tentative"
    assert "Tentative" in out["headline"]


def test_no_evidence():
    out = decide([{"ground_name": "X", "status": "error", "reason": "boom"}])
    assert out["status"] == "no_evidence"
    assert out["recommended"] is None


def test_window_basis_gives_a_time():
    out = decide([
        ground("A", 1.0, 80.0, 30, w(14, 70)),
        ground("B", 2.0, 60.0, 30, w(12, 90)),
    ])
    assert out["basis"] == "typical_window"
    assert out["recommended"]["ground_name"] == "A"
    assert out["recommended"]["window"]["start_hour"] == 14
    assert "2 pm to 4 pm" in out["headline"]
    assert out["recommended"]["confidence"] == "High"


def test_no_history_gives_no_time_and_is_not_high_confidence():
    out = decide([ground("A", 1.0, 80.0, 30)])
    assert out["basis"] == "current_reading"
    assert out["recommended"]["window"] is None
    assert out["recommended"]["confidence"] == "Medium"


def test_deterministic():
    gs = [ground("A", 1.0, 80.0, 30), ground("B", 2.0, 60.0, 30)]
    assert decide(gs) == decide(gs)

def test_age_bands_follow_the_shared_freshness_policy():
    from services.intelligence import AGING_MAX_MINUTES, STALE_MAX_MINUTES

    current = decide([ground("A", 1.0, 50.0, AGING_MAX_MINUTES)])
    older = decide([ground("A", 1.0, 50.0, AGING_MAX_MINUTES + 1)])
    old = decide([ground("A", 1.0, 50.0, STALE_MAX_MINUTES + 1)])

    top = lambda out: out["ranking"][0]
    assert any("current" in r for r in top(current)["confidence_reasons"])
    assert any("few hours" in r for r in top(older)["confidence_reasons"])
    assert any("old" in r for r in top(old)["confidence_reasons"])
    assert old["status"] == "tentative"   


def test_decision_carries_a_band():
    out = decide([ground("A", 1.0, 106.0, 30)])
    assert out["ranking"][0]["band"]["key"] == "poor"
    assert out["recommended"]["band"]["key"] == "poor"

def test_near_tie_prefers_the_closer_station():
    out = decide([ground("Far", 5.7, 58.5, 133), ground("Close", 0.3, 60.5, 103)])
    assert out["recommended"]["ground_name"] == "Close"
    assert out["tied_with"] == ["Far"]
    assert "about the same" in out["headline"]


def test_a_clear_difference_is_not_a_tie():
    out = decide([ground("Low", 5.0, 30.0, 100), ground("Close", 0.5, 60.0, 100)])
    assert out["recommended"]["ground_name"] == "Low"
    assert out["tied_with"] == []         