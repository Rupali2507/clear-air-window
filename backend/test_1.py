"""Phase 1 regression tests: evidence integrity (audit #3 to #8, #12, #14)."""

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

# Allow running this file directly with `python`, not only through pytest.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")

from services import comparison_engine
from services.evidence import (
    evaluate_reading,
    select_reading,
    build_station_reliability,
    describe_state,
)

UG = "\u00b5g/m\u00b3"


def ts(minutes_ago):
    moment = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def obs(parameter, value, minutes_ago, unit=UG):
    return {
        "parameter": parameter,
        "value": value,
        "unit": unit,
        "observed_at": ts(minutes_ago),
    }


# ---------- reading validation (#5, #8) ----------

def test_fresh_valid_reading_is_ok():
    reading = evaluate_reading("pm25", obs("pm25", 40, 5))
    assert reading["state"] == "ok"
    assert reading["freshness"] == "fresh"
    assert reading["source"] == "OpenAQ"


def test_old_reading_is_stale_not_dropped():
    reading = evaluate_reading("pm25", obs("pm25", 40, 200))
    assert reading["state"] == "stale"
    assert reading["value"] == 40  # raw value untouched


@pytest.mark.parametrize("minutes", [10, 60, 90, 120])
def test_hourly_reporting_lag_still_counts_as_current(minutes):
    # Government monitors publish hourly, so 1 to 2 hour old data is normal.
    reading = evaluate_reading("pm25", obs("pm25", 40, minutes))
    assert reading["state"] == "ok"


def test_reading_older_than_a_day_is_inactive():
    reading = evaluate_reading("pm25", obs("pm25", 40, 60 * 30))
    assert reading["state"] == "inactive"
    assert reading["value"] == 40  # still the raw value, just not usable


def test_decade_old_reading_is_inactive_not_ranked():
    reading = evaluate_reading("pm25", obs("pm25", 241, 5315883))
    assert reading["state"] == "inactive"


@pytest.mark.parametrize("value", [None, "12", float("nan"), True])
def test_non_numeric_value_is_invalid(value):
    assert evaluate_reading("pm25", obs("pm25", value, 5))["state"] == "invalid"


def test_negative_value_is_invalid():
    assert evaluate_reading("pm25", obs("pm25", -3, 5))["state"] == "invalid"


def test_wrong_unit_is_invalid():
    reading = evaluate_reading("pm25", obs("pm25", 40, 5, unit="ppm"))
    assert reading["state"] == "invalid"
    assert "unit" in reading["state_reason"]


def test_ascii_and_greek_mu_units_accepted():
    assert evaluate_reading("pm25", obs("pm25", 40, 5, unit="ug/m3"))["state"] == "ok"
    assert evaluate_reading("pm25", obs("pm25", 40, 5, unit="\u03bcg/m\u00b3"))["state"] == "ok"


@pytest.mark.parametrize("bad", [None, "", "not-a-date", "2026-12-19T10:00:00"])
def test_bad_timestamp_is_invalid(bad):
    item = obs("pm25", 40, 5)
    item["observed_at"] = bad
    assert evaluate_reading("pm25", item)["state"] == "invalid"


def test_future_timestamp_is_invalid():
    reading = evaluate_reading("pm25", obs("pm25", 40, -120))
    assert reading["state"] == "invalid"


def test_spike_is_flagged_not_altered():
    reading = evaluate_reading("pm25", obs("pm25", 5000, 5))
    assert reading["value"] == 5000
    assert reading["state"] == "ok"
    assert reading["warnings"]


# ---------- multiple sensors (#6) ----------

def test_latest_valid_sensor_wins_and_conflict_is_flagged():
    chosen = select_reading(
        "pm25",
        [obs("pm25", 20, 40), obs("pm25", 90, 5)],
    )
    assert chosen["value"] == 90
    assert chosen["alternative_readings"][0]["value"] == 20
    assert chosen["warnings"]


def test_close_sensor_values_are_not_flagged():
    chosen = select_reading(
        "pm25",
        [obs("pm25", 40, 40), obs("pm25", 42, 5)],
    )
    assert not chosen["warnings"]


def test_invalid_reading_does_not_hide_a_valid_one():
    chosen = select_reading(
        "pm25",
        [obs("pm25", -5, 1), obs("pm25", 30, 10)],
    )
    assert chosen["state"] == "ok" and chosen["value"] == 30


def test_only_invalid_reading_keeps_its_reason():
    chosen = select_reading("pm25", [obs("pm25", -5, 1)])
    assert chosen["state"] == "invalid" and chosen["state_reason"]


# ---------- independent pollutant freshness (#3, #12) ----------

def test_pm10_freshness_is_independent_of_pm25():
    readings = {
        "pm25": evaluate_reading("pm25", obs("pm25", 40, 600)),  # very stale
        "pm10": evaluate_reading("pm10", obs("pm10", 80, 5)),    # fresh
    }
    result = build_station_reliability(1.0, readings)
    assert result["by_pollutant"]["pm25"]["freshness"]["status"] == "very_stale"
    assert result["by_pollutant"]["pm10"]["freshness"]["status"] == "fresh"
    assert result["basis"] == "pm25"


def test_missing_pm25_does_not_zero_confidence_when_pm10_present():
    readings = {
        "pm25": None,
        "pm10": evaluate_reading("pm10", obs("pm10", 80, 5)),
    }
    result = build_station_reliability(1.0, readings)
    assert result["basis"] == "pm10"
    assert result["confidence"]["confidence_score"] > 0
    assert result["freshness"]["status"] == "fresh"


def test_no_valid_reading_is_unavailable():
    result = build_station_reliability(1.0, {"pm25": None, "pm10": None})
    assert result["basis"] is None
    assert result["freshness"]["status"] == "unavailable"
    assert result["confidence"]["confidence_score"] == 0


# ---------- explicit states (#4) ----------

def test_missing_vs_unsupported():
    assert describe_state("pm10", None, ["pm25"])["state"] == "unsupported"
    assert describe_state("pm10", None, ["pm25", "pm10"])["state"] == "missing"
    assert describe_state("pm10", None, None)["state"] == "missing"


# ---------- end to end through compare_ground (#14, #26) ----------

def station(station_id, lat=25.60, lon=85.14, name=None):
    return {
        "station_id": station_id,
        "station_name": name or f"Station {station_id}",
        "latitude": lat,
        "longitude": lon,
    }


@pytest.fixture
def run(monkeypatch):
    saved = []

    def _run(stations, data_by_id, failing=()):
        def fake_get(station_id):
            if station_id in failing:
                raise RuntimeError("boom")
            return data_by_id[station_id]

        monkeypatch.setattr(comparison_engine, "discover_stations", lambda *a: stations)
        monkeypatch.setattr(comparison_engine, "get_station_data", fake_get)
        monkeypatch.setattr(
            comparison_engine,
            "save_observations",
            lambda obs_list: saved.extend(obs_list) or {"written": len(obs_list)},
        )
        return comparison_engine.compare_ground("Test", 25.6, 85.14, 10000)

    _run.saved = saved
    return _run


def test_stale_pm25_never_ranks_as_best_current(run):
    stations = [station(1), station(2, lat=25.61)]
    data = {
        1: {"observations": [obs("pm25", 5, 300)], "available_parameters": ["pm25"]},   # stale, lowest
        2: {"observations": [obs("pm25", 60, 5)], "available_parameters": ["pm25"]},    # fresh
    }
    result = run(stations, data)

    ranked_ids = [s["station_id"] for s in result["pollution_ranking"]]
    assert ranked_ids == [2]
    assert result["practice_decision"]["best_reported_pm25"]["value"] == 60
    assert [r["station_id"] for r in result["older_pm25_readings"]] == [1]


def test_all_stale_gives_insufficient_evidence(run):
    data = {1: {"observations": [obs("pm25", 5, 300)], "available_parameters": ["pm25"]}}
    result = run([station(1)], data)
    assert result["pollution_ranking"] == []
    assert result["practice_decision"]["decision_status"] == "INSUFFICIENT_EVIDENCE"
    assert result["practice_decision"]["best_reported_pm25"] is None


def test_station_failure_is_reported_not_silent(run):
    stations = [station(1), station(2, lat=25.61)]
    data = {1: {"observations": [obs("pm25", 30, 5)], "available_parameters": ["pm25"]}}
    result = run(stations, data, failing=(2,))

    assert result["stations_compared"] == 1
    assert result["failed_stations"][0]["station_id"] == 2
    assert result["failed_stations"][0]["state"] == "upstream_error"
    assert result["data_coverage"]["stations_failed"] == 1


def test_invalid_readings_are_never_ranked_or_saved(run):
    data = {
        1: {"observations": [obs("pm25", -9, 5), obs("pm10", 70, 5)],
            "available_parameters": ["pm25", "pm10"]},
    }
    result = run([station(1)], data)

    assert result["pollution_ranking"] == []
    saved = run.saved[0]
    assert saved["pm25"] is None and saved["pm10"]["value"] == 70
    issues = result["reliability_ranking"][0]["data_issues"]
    assert any(i["code"] == "invalid_reading" for i in issues)


def test_pm10_only_station_is_still_compared_with_reliability(run):
    data = {1: {"observations": [obs("pm10", 70, 5)], "available_parameters": ["pm10"]}}
    result = run([station(1)], data)

    s = result["reliability_ranking"][0]
    assert s["data_reliability"]["basis"] == "pm10"
    assert s["data_reliability"]["confidence"]["confidence_score"] > 0
    assert s["pollution"]["data_states"]["pm25"]["state"] == "unsupported"


def test_possible_duplicate_stations_are_flagged_not_merged(run):
    stations = [station(1), station(2)]  # identical coordinates
    data = {
        i: {"observations": [obs("pm25", 30, 5)], "available_parameters": ["pm25"]}
        for i in (1, 2)
    }
    result = run(stations, data)

    assert result["stations_compared"] == 2
    for s in result["reliability_ranking"]:
        assert any(i["code"] == "possible_duplicate_station" for i in s["data_issues"])


def test_inactive_station_is_listed_separately_not_ranked_or_saved(run):
    stations = [station(1), station(2, lat=25.61)]
    data = {
        1: {"observations": [obs("pm25", 241, 5315883)], "available_parameters": ["pm25"]},
        2: {"observations": [obs("pm25", 60, 90)], "available_parameters": ["pm25"]},
    }
    result = run(stations, data)

    assert [s["station_id"] for s in result["pollution_ranking"]] == [2]
    assert [s["station_id"] for s in result["inactive_stations"]] == [1]
    assert result["stations_compared"] == 1
    assert result["data_coverage"]["stations_inactive"] == 1
    assert result["older_pm25_readings"] == []
    # the decade-old reading must not be written to the database
    assert [o["station_id"] for o in run.saved] == [2]


def test_ninety_minute_old_hourly_reading_is_ranked(run):
    data = {1: {"observations": [obs("pm25", 120, 93)], "available_parameters": ["pm25"]}}
    result = run([station(1)], data)
    assert [s["station_id"] for s in result["pollution_ranking"]] == [1]
    assert result["older_pm25_readings"] == []


def test_response_includes_freshness_policy(run):
    result = run([station(1)], {1: {"observations": [], "available_parameters": []}})
    policy = result["freshness_policy"]
    assert policy["current_max_minutes"] == 150
    assert policy["inactive_after_minutes"] == 1440


if __name__ == "__main__":
    # `python tests/test_phase1_evidence.py` now runs the tests and prints results.
    sys.exit(pytest.main([__file__, "-v"]))