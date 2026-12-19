import pytest

from services.practice_decision import generate_practice_decision


def make_reading(value, state, freshness, age_minutes):
    return {
        "value": value,
        "unit": "µg/m³",
        "observed_at": "2026-12-19T10:00:00Z",
        "age_minutes": age_minutes,
        "freshness": freshness,
        "source": "OpenAQ",
        "state": state,
        "state_reason": None,
        "warnings": [],
    }


def make_station(name, value, state, freshness, age, score, label):
    return {
        "station_name": name,
        "pollution": {
            "pm25": make_reading(value, state, freshness, age),
            "pm10": None,
        },
        "data_reliability": {
            "freshness": {
                "status": freshness,
                "age_minutes": age,
            },
            "confidence": {
                "confidence_score": score,
                "confidence_label": label,
            },
            "basis": "pm25",
            "by_pollutant": {},
        },
    }


@pytest.fixture
def sample_comparisons():
    return [
        make_station(
            "Rajbansi Nagar",
            46.0,
            "stale",
            "stale",
            240,
            62.72,
            "Medium",
        ),
        make_station(
            "Muradpur",
            77.0,
            "ok",
            "fresh",
            20,
            73.0,
            "Medium",
        ),
    ]


def test_counts_valid_current_and_fresh_readings(sample_comparisons):
    result = generate_practice_decision(sample_comparisons)

    assert result["stations_with_pm25"] == 2
    assert result["stations_with_current_pm25"] == 1
    assert result["fresh_stations"] == 1


def test_best_pm25_uses_current_readings_only(sample_comparisons):
    result = generate_practice_decision(sample_comparisons)

    assert result["best_reported_pm25"]["station"] == "Muradpur"
    assert result["best_reported_pm25"]["value"] == 77.0


def test_strongest_evidence_uses_highest_confidence(sample_comparisons):
    result = generate_practice_decision(sample_comparisons)

    assert result["strongest_evidence"]["station"] == "Muradpur"
    assert result["strongest_evidence"]["score"] == 73.0
    assert result["strongest_evidence"]["basis"] == "pm25"


def test_stale_only_readings_produce_insufficient_evidence():
    comparisons = [
        make_station(
            "Rajbansi Nagar",
            46.0,
            "stale",
            "stale",
            240,
            62.72,
            "Medium",
        )
    ]

    result = generate_practice_decision(comparisons)

    assert result["decision_status"] == "INSUFFICIENT_EVIDENCE"
    assert result["stations_with_pm25"] == 1
    assert result["stations_with_current_pm25"] == 0
    assert result["fresh_stations"] == 0
    assert result["best_reported_pm25"] is None


def test_empty_comparisons_produce_insufficient_evidence():
    result = generate_practice_decision([])

    assert result["decision_status"] == "INSUFFICIENT_EVIDENCE"
    assert result["stations_with_pm25"] == 0
    assert result["stations_with_current_pm25"] == 0
    assert result["fresh_stations"] == 0
    assert result["best_reported_pm25"] is None
    assert result["strongest_evidence"] is None
