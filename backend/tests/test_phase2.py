"""Phase 2 regression tests: historical collection foundation (audit #28-#30, #32-#35)."""

import os
import sys
from datetime import datetime, timedelta, timezone

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")

import collector_handler
from services import collector, coverage, dynamodb_service, observation_store as store

UG = "\u00b5g/m\u00b3"
NOW = datetime(2026, 12, 19, 6, 30, tzinfo=timezone.utc)


def iso(minutes_ago, now=None):
    moment = (now or datetime.now(timezone.utc)) - timedelta(minutes=minutes_ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def reading(value, minutes_ago, unit=UG, now=None):
    return {"value": value, "unit": unit, "observed_at": iso(minutes_ago, now)}


def obs(parameter, value, minutes_ago, unit=UG):
    return {"parameter": parameter, "value": value, "unit": unit,
            "observed_at": iso(minutes_ago)}


@pytest.fixture
def tables(monkeypatch):
    """Both tables, created exactly as infra/phase2-template.yaml defines them."""
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="ap-southeast-2")

        readings = db.create_table(
            TableName="TestReadings",
            KeySchema=[
                {"AttributeName": "station_id", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "station_id", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        runs = db.create_table(
            TableName="TestRuns",
            KeySchema=[
                {"AttributeName": "job", "KeyType": "HASH"},
                {"AttributeName": "started_at", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "job", "AttributeType": "S"},
                {"AttributeName": "started_at", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        monkeypatch.setattr(store, "READINGS_TABLE", "TestReadings")
        monkeypatch.setattr(store, "RUNS_TABLE", "TestRuns")
        store._tables.clear()

        yield readings, runs

        store._tables.clear()


def item(station, pollutant, value, observed_at, **kw):
    return store.build_reading_item(
        station, "Test Station", pollutant,
        {"value": value, "unit": UG, "observed_at": observed_at}, **kw,
    )


# ---------- record model (#30) ----------

def test_pm25_and_pm10_keep_their_own_timestamps(tables):
    """The legacy model keyed on the newest timestamp and overwrote the other pollutant."""
    # run 1: PM2.5 at 10:00, PM10 an hour older
    run1 = {"station_id": 1, "station_name": "S",
            "pm25": reading(40, 0, now=NOW), "pm10": reading(80, 60, now=NOW)}
    # run 2: PM10 catches up to the SAME newest timestamp as PM2.5
    run2 = {"station_id": 1, "station_name": "S",
            "pm25": reading(40, 0, now=NOW), "pm10": reading(90, 0, now=NOW)}

    dynamodb_service.save_observations([run1])
    result = dynamodb_service.save_observations([run2])

    stored = store.query_readings(1, "pm10", NOW - timedelta(hours=3), NOW + timedelta(hours=1))

    assert [r["value"] for r in stored] == [80, 90]   # the older PM10 was NOT lost
    assert result["written"] == 1                      # only the new PM10
    assert result["duplicates"] == 1                   # the repeated PM2.5


def test_each_pollutant_item_has_its_own_sort_key():
    a = item(1, "pm25", 10, "2026-12-19T06:00:00Z")
    b = item(1, "pm10", 20, "2026-12-19T06:00:00Z")
    assert a["sk"] == "pm25#2026-12-19T06:00:00Z"
    assert b["sk"] == "pm10#2026-12-19T06:00:00Z"
    assert a["sk"] != b["sk"]


def test_writes_are_idempotent_and_never_overwrite(tables):
    first = item(1, "pm25", 40, "2026-12-19T06:00:00Z")
    changed = item(1, "pm25", 99, "2026-12-19T06:00:00Z")

    assert store.write_reading(first) == store.WRITE_NEW
    assert store.write_reading(changed) == store.WRITE_DUPLICATE

    stored = store.latest_readings(1, "pm25", 5)
    assert [r["value"] for r in stored] == [40]


def test_timestamps_are_normalised_to_utc():
    assert store.normalise_timestamp("2026-12-19T12:00:00+05:30") == "2026-12-19T06:30:00Z"
    assert store.normalise_timestamp("2026-12-19T06:30:00Z") == "2026-12-19T06:30:00Z"


@pytest.mark.parametrize("bad", [None, "", "not a time", "2026-12-19T06:30:00"])
def test_unusable_timestamps_are_rejected(bad):
    with pytest.raises(ValueError):
        store.normalise_timestamp(bad)


def test_values_are_stored_exactly_as_received(tables):
    store.write_reading(item(1, "pm25", 12.34, "2026-12-19T06:00:00Z"))
    got = store.latest_readings(1, "pm25", 1)[0]
    assert got["value"] == 12.34
    assert got["unit"] == UG
    assert got["source"] == "OpenAQ"


# ---------- queries without scans (#33) ----------

class NoScan:
    """Wraps a table and fails the test if anything scans."""

    def __init__(self, table):
        self._table = table
        self.queries = 0

    def scan(self, **kwargs):
        raise AssertionError("Scan used; history queries must be Query calls")

    def query(self, **kwargs):
        self.queries += 1
        return self._table.query(**kwargs)

    def __getattr__(self, name):
        return getattr(self._table, name)


def seed_hourly(table, station, pollutant, hours, end=NOW):
    items = [
        item(station, pollutant, 10 + h, iso(h * 60, end))
        for h in range(hours)
    ]
    store.write_readings(items, table)


def test_window_query_returns_only_that_station_pollutant_and_window(tables):
    table, _ = tables
    guard = NoScan(table)

    seed_hourly(table, 1, "pm25", 48)
    seed_hourly(table, 1, "pm10", 48)
    seed_hourly(table, 2, "pm25", 48)

    got = store.query_readings(1, "pm25", NOW - timedelta(hours=24), NOW, table=guard)

    assert len(got) == 25                                  # 24h inclusive, hourly
    assert {r["station_id"] for r in got} == {"1"}
    assert {r["pollutant"] for r in got} == {"pm25"}
    assert [r["observed_at"] for r in got] == sorted(r["observed_at"] for r in got)
    assert guard.queries >= 1


def test_latest_n_is_newest_first(tables):
    table, _ = tables
    seed_hourly(table, 1, "pm25", 30)

    got = store.latest_readings(1, "pm25", 5, table=NoScan(table))

    assert len(got) == 5
    assert got[0]["observed_at"] == iso(0, NOW)
    assert [r["observed_at"] for r in got] == sorted(
        (r["observed_at"] for r in got), reverse=True
    )


def test_query_follows_pagination(tables, monkeypatch):
    table, _ = tables
    seed_hourly(table, 1, "pm25", 40)

    class Tiny(NoScan):
        def query(self, **kwargs):
            kwargs["Limit"] = 7  # force many pages
            return super().query(**kwargs)

    got = store.query_readings(1, "pm25", NOW - timedelta(hours=60), NOW, table=Tiny(table))
    assert len(got) == 40


# ---------- retention (#32) ----------

def test_items_carry_a_ttl_based_on_observation_age():
    built = item(1, "pm25", 10, "2026-12-19T06:00:00Z", retention_days=30)
    expected = int(datetime(2027, 1, 18, 6, 0, tzinfo=timezone.utc).timestamp())
    assert built["expires_at"] == expected
    assert isinstance(built["expires_at"], int)


def test_default_retention_is_configured():
    assert store.RETENTION_DAYS == 365


# ---------- compare path compatibility ----------

def test_save_observations_skips_missing_pollutants(tables):
    only_pm25 = {"station_id": 7, "station_name": "S", "pm25": reading(30, 5), "pm10": None}
    result = dynamodb_service.save_observations([only_pm25])
    assert result == {"success": True, "written": 1, "duplicates": 0, "failed": 0}
    assert store.latest_readings(7, "pm10", 5) == []


def test_save_observations_reports_failures_without_raising(monkeypatch, tables):
    def boom(*a, **k):
        raise RuntimeError("dynamo down")

    monkeypatch.setattr(store, "write_reading", boom)
    result = dynamodb_service.save_observations(
        [{"station_id": 7, "station_name": "S", "pm25": reading(30, 5), "pm10": None}]
    )
    assert result["success"] is False
    assert result["failed"] == 1


# ---------- collector (#28, #29, #34) ----------

def station(sid, lat=25.6, lon=85.1):
    return {"station_id": sid, "station_name": f"Station {sid}", "latitude": lat,
            "longitude": lon, "distance_km": 1.0}


@pytest.fixture
def fake_openaq(monkeypatch):
    state = {"stations": [], "data": {}, "failing": set(), "discovery_error": None}

    def fake_discover(lat, lon, radius=25000):
        if state["discovery_error"]:
            raise state["discovery_error"]
        return list(state["stations"])

    def fake_get(station_id):
        if station_id in state["failing"]:
            raise RuntimeError("OpenAQ 500")
        return state["data"][station_id]

    monkeypatch.setattr(collector, "discover_stations", fake_discover)
    monkeypatch.setattr(collector, "get_station_data", fake_get)
    monkeypatch.setattr(collector, "load_locations", lambda event=None: [
        {"name": "A", "latitude": 25.6, "longitude": 85.1, "radius": 10000}])
    return state


def both(pm25=40, pm10=80, a=5, b=65):
    return {"available_parameters": ["pm25", "pm10"],
            "observations": [obs("pm25", pm25, a), obs("pm10", pm10, b)]}


def test_collection_run_stores_each_pollutant_on_its_own_time(tables, fake_openaq):
    fake_openaq["stations"] = [station(1)]
    fake_openaq["data"] = {1: both()}

    run = collector.run_collection()

    assert run["status"] == "success"
    assert run["readings_new"] == 2

    end = datetime.now(timezone.utc) + timedelta(minutes=1)
    pm25 = store.query_readings(1, "pm25", end - timedelta(hours=3), end)
    pm10 = store.query_readings(1, "pm10", end - timedelta(hours=3), end)
    assert pm25[0]["observed_at"] != pm10[0]["observed_at"]
    assert pm25[0]["collected_by"] == "collector"


def test_second_run_adds_nothing_when_nothing_changed(tables, fake_openaq):
    fake_openaq["stations"] = [station(1)]
    fake_openaq["data"] = {1: both()}

    collector.run_collection()
    again = collector.run_collection()

    assert again["readings_new"] == 0
    assert again["readings_duplicate"] == 2


def test_partial_run_records_which_station_failed(tables, fake_openaq):
    fake_openaq["stations"] = [station(1), station(2)]
    fake_openaq["data"] = {1: both(), 2: both()}
    fake_openaq["failing"] = {2}

    run = collector.run_collection()

    assert run["status"] == "partial"
    assert (run["stations_attempted"], run["stations_succeeded"], run["stations_failed"]) == (2, 1, 1)
    assert any(e["scope"] == "station:2" for e in run["errors"])
    assert store.latest_readings(1, "pm25", 1)       # the good station was still stored


def test_all_stations_failing_is_a_failed_run_and_raises_in_lambda(tables, fake_openaq):
    fake_openaq["stations"] = [station(1), station(2)]
    fake_openaq["failing"] = {1, 2}

    with pytest.raises(RuntimeError):
        collector_handler.lambda_handler({}, None)

    runs = store.recent_runs(datetime.now(timezone.utc) - timedelta(hours=1))
    assert runs[0]["status"] == "failed"             # the failure was still recorded
    assert runs[0]["stations_failed"] == 2


def test_discovery_failure_is_recorded_not_hidden(tables, fake_openaq):
    fake_openaq["discovery_error"] = RuntimeError("discovery down")

    run = collector.run_collection()

    assert run["status"] == "failed"
    assert run["stations_attempted"] == 0
    assert run["errors"][0]["scope"].startswith("discovery")


def test_invalid_readings_are_counted_but_never_stored(tables, fake_openaq):
    fake_openaq["stations"] = [station(1)]
    fake_openaq["data"] = {1: {
        "available_parameters": ["pm25", "pm10"],
        "observations": [obs("pm25", 40, 5, unit="ppm"), obs("pm10", 80, 5)],
    }}

    run = collector.run_collection()

    assert run["readings_new"] == 1
    assert run["readings_rejected"] == 1
    assert store.latest_readings(1, "pm25", 5) == []
    assert any(e["scope"] == "rejected" for e in run["errors"])


def test_station_with_no_readings_is_noted_not_faked(tables, fake_openaq):
    fake_openaq["stations"] = [station(1)]
    fake_openaq["data"] = {1: {"available_parameters": ["pm25"], "observations": []}}

    run = collector.run_collection()

    assert run["readings_new"] == 0
    assert run["stations_without_data"] == 1


def test_duplicate_stations_across_locations_are_collected_once():
    stations = [station(1), station(1), station(2)]
    errors = []
    original = collector.discover_stations
    try:
        collector.discover_stations = lambda *a, **k: stations
        resolved = collector.resolve_stations(
            [{"latitude": 1, "longitude": 1}, {"latitude": 2, "longitude": 2}],
            ["2", "3"], errors,
        )
    finally:
        collector.discover_stations = original

    assert sorted(str(s["station_id"]) for s in resolved) == ["1", "2", "3"]


def test_run_record_is_queryable_with_float_free_fields(tables, fake_openaq):
    fake_openaq["stations"] = [station(1)]
    fake_openaq["data"] = {1: both()}

    run = collector.run_collection()
    saved = store.recent_runs(datetime.now(timezone.utc) - timedelta(hours=1))

    assert len(saved) == 1
    assert saved[0]["run_id"] == run["run_id"]
    assert saved[0]["stations_attempted"] == 1
    assert "finished_at" in saved[0] and "duration_seconds" in saved[0]


# ---------- coverage (#35) ----------

def test_coverage_counts_observations_and_gaps():
    start, end = NOW - timedelta(hours=24), NOW
    hours_present = [0, 1, 2, 3, 10, 11, 12]            # a 7 hour hole between 3h and 10h ago
    observations = [{"observed_at": iso(h * 60, NOW)} for h in hours_present]

    summary = coverage.summarize_coverage(observations, start, end)

    assert summary["observations"] == 7
    assert summary["expected_observations"] == 24
    assert summary["coverage_percent"] == round(7 / 24 * 100, 1)
    assert summary["largest_gap_minutes"] == 420.0
    assert summary["median_interval_minutes"] == 60.0
    assert summary["last_observation_age_minutes"] == 0.0


def test_coverage_is_capped_at_100_percent():
    observations = [{"observed_at": iso(m, NOW)} for m in range(0, 24 * 60, 10)]
    summary = coverage.summarize_coverage(observations, NOW - timedelta(hours=24), NOW)
    assert summary["coverage_percent"] == 100.0


def test_coverage_with_no_data_reports_none_not_zero_age():
    summary = coverage.summarize_coverage([], NOW - timedelta(hours=24), NOW)
    assert summary["observations"] == 0
    assert summary["coverage_percent"] == 0.0
    assert summary["last_observed_at"] is None
    assert summary["last_observation_age_minutes"] is None


def test_station_coverage_reads_from_the_store(tables):
    table, _ = tables
    seed_hourly(table, 1, "pm25", 48)

    result = coverage.station_coverage(1, hours=24, now=NOW)

    assert result["by_pollutant"]["pm25"]["observations"] == 25
    assert result["by_pollutant"]["pm10"]["observations"] == 0


def test_run_summary_success_rate():
    runs = [
        {"started_at": "2026-12-19T06:00:00Z", "status": "success", "stations_attempted": 10, "stations_succeeded": 10, "readings_new": 5},
        {"started_at": "2026-12-19T05:30:00Z", "status": "partial", "stations_attempted": 10, "stations_succeeded": 8, "readings_new": 3},
        {"started_at": "2026-12-19T05:00:00Z", "status": "failed", "stations_attempted": 10, "stations_succeeded": 0, "readings_new": 0},
        {"started_at": "2026-12-19T04:30:00Z", "status": "success", "stations_attempted": 10, "stations_succeeded": 10, "readings_new": 4},
    ]
    summary = coverage.summarize_runs(runs)

    assert summary["runs"] == 4
    assert summary["run_success_rate_percent"] == 50.0
    assert summary["station_success_rate_percent"] == 70.0
    assert summary["by_status"] == {"success": 2, "partial": 1, "failed": 1}
    assert summary["last_success_at"] == "2026-12-19T06:00:00Z"
    assert summary["readings_new"] == 12


def test_run_summary_with_no_runs_does_not_invent_a_rate():
    summary = coverage.summarize_runs([])
    assert summary["runs"] == 0
    assert summary["run_success_rate_percent"] is None
