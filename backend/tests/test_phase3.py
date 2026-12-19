"""Phase 3 regression tests: backend reliability and performance (audit #1, #2, #19-#27)."""

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import boto3
import pytest
import requests
from moto import mock_aws

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lambda_function
from services import cache as cache_module
from services import comparison_engine, http_client, station_service
from services import observation_store as store
from services.cache import SharedStore, TieredCache, cache as global_cache
from services.http_client import (
    CircuitBreaker,
    CircuitOpenError,
    Deadline,
    DeadlineExceeded,
    ProviderUnavailable,
    UpstreamError,
    current_deadline,
)
from services.providers import get_provider
from services.providers.base import DataProvider
from services.rate_limit import RateLimiter, client_key

UG = "\u00b5g/m\u00b3"


# ---------- helpers ----------

class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload if payload is not None else {"results": []}
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeSession:
    """Plays back a list of responses / exceptions, recording each call."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(kwargs)
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]

        if isinstance(step, Exception):
            raise step

        return step


class Clock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture(autouse=True)
def clean_state():
    http_client.reset_breakers()
    global_cache.clear_memory()
    comparison_engine._last_known_paused_until = 0.0
    yield
    http_client.reset_breakers()
    global_cache.clear_memory()


NO_SLEEP = lambda seconds: None
URL = "https://api.openaq.org/v3/locations"


# ---------- retries and backoff (#27) ----------

def test_transient_errors_are_retried_then_succeed():
    session = FakeSession([
        FakeResponse(503), FakeResponse(429), FakeResponse(200, {"results": [1]})
    ])

    result = http_client.get_json(URL, session=session, sleep=NO_SLEEP)

    assert result == {"results": [1]}
    assert len(session.calls) == 3


def test_timeouts_and_connection_errors_are_retried():
    session = FakeSession([
        requests.Timeout("slow"), requests.ConnectionError("down"),
        FakeResponse(200, {"ok": True}),
    ])

    assert http_client.get_json(URL, session=session, sleep=NO_SLEEP) == {"ok": True}
    assert len(session.calls) == 3


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_not_retried_and_do_not_trip_the_breaker(status):
    session = FakeSession([FakeResponse(status)])

    with pytest.raises(UpstreamError) as caught:
        http_client.get_json(URL, session=session, sleep=NO_SLEEP)

    assert caught.value.status == status
    assert len(session.calls) == 1
    assert http_client.breaker_for("api.openaq.org").state == CircuitBreaker.CLOSED


def test_gives_up_after_the_retry_cap():
    session = FakeSession([FakeResponse(500)])

    with pytest.raises(UpstreamError):
        http_client.get_json(URL, session=session, sleep=NO_SLEEP, max_retries=2)

    assert len(session.calls) == 3  # first try + 2 retries


def test_retry_after_header_is_respected_but_bounded():
    waits = []
    session = FakeSession([
        FakeResponse(429, headers={"Retry-After": "2"}),
        FakeResponse(429, headers={"Retry-After": "9999"}),
        FakeResponse(200, {"ok": 1}),
    ])

    http_client.get_json(URL, session=session, sleep=waits.append)

    assert waits[0] == 2.0
    assert waits[1] == http_client.RETRY_AFTER_MAX_SECONDS


def test_backoff_grows_with_jitter_and_is_capped():
    assert http_client.backoff_delay(0, rng=lambda: 1.0) == http_client.BACKOFF_BASE_SECONDS
    assert http_client.backoff_delay(1, rng=lambda: 1.0) == http_client.BACKOFF_BASE_SECONDS * 2
    assert http_client.backoff_delay(20, rng=lambda: 1.0) == http_client.BACKOFF_MAX_SECONDS
    assert http_client.backoff_delay(3, rng=lambda: 0.0) == 0.0  # full jitter


# ---------- deadline (#21) ----------

def test_expired_deadline_stops_before_calling_upstream():
    session = FakeSession([FakeResponse(200)])
    token = http_client.set_deadline(Deadline(0))

    try:
        with pytest.raises(DeadlineExceeded):
            http_client.get_json(URL, session=session, sleep=NO_SLEEP)
    finally:
        http_client.reset_deadline(token)

    assert session.calls == []


def test_request_timeout_is_capped_by_the_remaining_deadline():
    session = FakeSession([FakeResponse(200, {"ok": 1})])
    token = http_client.set_deadline(Deadline(2.0))

    try:
        http_client.get_json(URL, session=session, sleep=NO_SLEEP)
    finally:
        http_client.reset_deadline(token)

    connect, read = session.calls[0]["timeout"]
    assert read <= 2.0 and connect <= 2.0
    assert read < http_client.READ_TIMEOUT + 0.001


def test_retry_is_skipped_when_it_cannot_finish_inside_the_deadline():
    session = FakeSession([FakeResponse(503)])
    token = http_client.set_deadline(Deadline(0.3))

    try:
        with pytest.raises(DeadlineExceeded):
            http_client.get_json(URL, session=session, sleep=NO_SLEEP)
    finally:
        http_client.reset_deadline(token)

    assert len(session.calls) == 1


# ---------- circuit breaker (#27) ----------

def test_breaker_opens_then_fails_fast_then_recovers():
    clock = Clock()
    breaker = CircuitBreaker(failure_threshold=3, cooldown_seconds=30, clock=clock)

    for _ in range(3):
        breaker.before_call()
        breaker.record_failure()

    assert breaker.state == CircuitBreaker.OPEN

    with pytest.raises(CircuitOpenError):
        breaker.before_call()

    clock.advance(31)
    assert breaker.state == CircuitBreaker.HALF_OPEN

    breaker.before_call()                      # the single trial request
    with pytest.raises(CircuitOpenError):
        breaker.before_call()                  # others still blocked

    breaker.record_success()
    assert breaker.state == CircuitBreaker.CLOSED
    breaker.before_call()


def test_failed_trial_reopens_the_breaker():
    clock = Clock()
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=10, clock=clock)

    breaker.before_call()
    breaker.record_failure()
    clock.advance(11)
    breaker.before_call()
    breaker.record_failure()

    assert breaker.state == CircuitBreaker.OPEN


def test_open_breaker_stops_http_calls_entirely():
    breaker = http_client.breaker_for("api.openaq.org")
    for _ in range(http_client.BREAKER_FAILURE_THRESHOLD):
        breaker.record_failure()

    session = FakeSession([FakeResponse(200)])

    with pytest.raises(CircuitOpenError):
        http_client.get_json(URL, session=session, sleep=NO_SLEEP)

    assert session.calls == []


# ---------- shared cache (#2, #24) ----------

class MemoryShared:
    """In-memory stand-in for the DynamoDB layer."""

    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def put(self, key, value, ttl_seconds, clock=time.time):
        now = clock()
        self.data[key] = (value, now, now + ttl_seconds)


def make_cache(clock, shared=None):
    shared = shared or MemoryShared()
    shared.put = lambda key, value, ttl, _s=shared, _c=clock: MemoryShared.put(_s, key, value, ttl, _c)
    return TieredCache(shared=shared, clock=clock), shared


def test_memory_hit_avoids_the_upstream():
    clock = Clock()
    tiered, _ = make_cache(clock)
    calls = []

    fetch = lambda: calls.append(1) or {"v": 1}

    value, meta = tiered.get_or_fetch("k", 60, fetch)
    assert meta["source"] == "upstream"
    value, meta = tiered.get_or_fetch("k", 60, fetch)
    assert meta["source"] == "memory" and len(calls) == 1


def test_a_second_environment_reuses_the_shared_copy():
    """Cold start / parallel Lambda: no repeat upstream call."""
    clock = Clock()
    shared = MemoryShared()
    first, _ = make_cache(clock, shared)
    second, _ = make_cache(clock, shared)
    calls = []

    first.get_or_fetch("k", 60, lambda: calls.append(1) or {"v": 1})
    value, meta = second.get_or_fetch("k", 60, lambda: calls.append(1) or {"v": 2})

    assert value == {"v": 1}
    assert meta["source"] == "shared_cache"
    assert len(calls) == 1


def test_expired_entry_is_refetched():
    clock = Clock()
    tiered, _ = make_cache(clock)
    calls = []
    fetch = lambda: calls.append(1) or {"n": len(calls)}

    tiered.get_or_fetch("k", 60, fetch)
    clock.advance(61)
    value, meta = tiered.get_or_fetch("k", 60, fetch)

    assert value == {"n": 2} and meta["source"] == "upstream"


def test_stale_copy_is_served_and_labelled_when_the_upstream_fails():
    clock = Clock()
    tiered, _ = make_cache(clock)
    tiered.get_or_fetch("k", 60, lambda: {"v": "old"})
    clock.advance(3600)

    def down():
        raise UpstreamError("HTTP 503")

    value, meta = tiered.get_or_fetch("k", 60, down)

    assert value == {"v": "old"}
    assert meta["stale"] is True and meta["source"] == "stale_cache"
    assert meta["age_seconds"] == 3600


def test_upstream_failure_with_nothing_cached_propagates():
    tiered, _ = make_cache(Clock())

    def down():
        raise UpstreamError("HTTP 503")

    with pytest.raises(ProviderUnavailable):
        tiered.get_or_fetch("k", 60, down)


def test_shared_store_round_trips_through_dynamodb_with_a_ttl():
    with mock_aws():
        boto3.resource("dynamodb", region_name="ap-southeast-2").create_table(
            TableName="TestCache",
            KeySchema=[{"AttributeName": "cache_key", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "cache_key", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        shared = SharedStore("TestCache")

        shared.put("sensors:1", {"results": [{"id": 5, "x": 1.5}]}, 3600)
        value, stored_at, fresh_until = shared.get("sensors:1")

        assert value == {"results": [{"id": 5, "x": 1.5}]}
        assert fresh_until - stored_at == 3600

        raw = shared._handle().get_item(Key={"cache_key": "sensors:1"})["Item"]
        assert int(raw["expires_at"]) > int(raw["fresh_until"])   # stale grace for DynamoDB TTL


def test_shared_store_failure_is_a_miss_not_an_error():
    with mock_aws():                       # table does not exist
        shared = SharedStore("MissingTable")
        assert shared.get("k") is None     # swallowed
        assert shared.enabled is False     # paused after the failure
        shared.put("k", {"v": 1}, 60)      # also swallowed


def test_shared_store_is_disabled_by_an_empty_table_name():
    assert SharedStore("").enabled is False


# ---------- station discovery cap and cache (#19) ----------

def locations(n):
    return {"results": [
        {"id": i, "name": f"S{i}", "coordinates": {"latitude": 25.6 + i * 0.01, "longitude": 85.1},
         "datetimeLast": {"utc": "2026-12-19T06:00:00Z"}}
        for i in range(n)
    ]}


def test_discovery_applies_the_cap_and_reports_it(monkeypatch):
    monkeypatch.setattr(station_service, "MAX_STATIONS", 5)
    monkeypatch.setattr(station_service, "get_json", lambda *a, **k: locations(20))

    stations = station_service.discover_stations(25.6, 85.1, 25000)

    assert len(stations) == 5
    assert stations.total_found == 20
    assert stations.cap == 5 and stations.cap_applied is True
    assert [s["station_id"] for s in stations] == [0, 1, 2, 3, 4]      # nearest first


def test_discovery_below_the_cap_is_not_flagged(monkeypatch):
    monkeypatch.setattr(station_service, "MAX_STATIONS", 15)
    monkeypatch.setattr(station_service, "get_json", lambda *a, **k: locations(3))

    stations = station_service.discover_stations(25.6, 85.1, 25000)
    assert stations.cap_applied is False


def test_discovery_is_cached_and_distances_use_the_exact_point(monkeypatch):
    calls = []
    monkeypatch.setattr(
        station_service, "get_json", lambda *a, **k: calls.append(1) or locations(3)
    )

    near = station_service.discover_stations(25.6000, 85.1000, 25000)
    again = station_service.discover_stations(25.6004, 85.1003, 25000)   # same ~1 km cell

    assert len(calls) == 1
    assert again.cache["source"] == "memory"
    assert again[0]["distance_km"] == station_service.calculate_distance(
        25.6004, 85.1003, again[0]["latitude"], again[0]["longitude"]
    )


# ---------- compare path (#19-#23, #26) ----------

def obs(parameter, value, minutes_ago):
    moment = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return {"parameter": parameter, "value": value, "unit": UG,
            "observed_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}


def station(sid, lat=25.6):
    return {"station_id": sid, "station_name": f"Station {sid}", "latitude": lat,
            "longitude": 85.1, "distance_km": 1.0 + sid}


def good():
    return {"available_parameters": ["pm25", "pm10"],
            "observations": [obs("pm25", 40, 5), obs("pm10", 80, 5)]}


@pytest.fixture
def engine(monkeypatch):
    def _install(stations, get):
        monkeypatch.setattr(comparison_engine, "discover_stations", lambda *a: stations)
        monkeypatch.setattr(comparison_engine, "get_station_data", get)

    return _install


def test_complete_run_reports_status_and_selection(engine):
    engine([station(1), station(2)], lambda sid: good())

    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert result["status"] == "complete"
    assert result["failed_stations"] == []
    assert result["station_selection"]["cap_applied"] is False
    assert result["request"]["deadline_reached"] is False
    assert result["data_sources"]["provider"] == "OpenAQ"


def test_cap_is_explained_to_the_user(engine):
    stations = station_service.StationList([station(1), station(2)])
    stations.total_found, stations.cap = 12, 2
    engine(stations, lambda sid: good())

    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert result["station_selection"] == {
        "stations_available": 12, "stations_compared_limit": 2, "cap_applied": True}
    assert any("12 stations" in w for w in result["warnings"])


def test_partial_failure_contract_keeps_good_stations(engine):
    def get(sid):
        if sid == 2:
            raise UpstreamError("HTTP 503", status=503)
        if sid == 3:
            raise CircuitOpenError("open")
        return good()

    engine([station(1), station(2), station(3)], get)

    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert result["status"] == "partial"
    assert result["stations_compared"] == 1
    codes = {f["station_id"]: f["code"] for f in result["failed_stations"]}
    assert codes == {2: "upstream_error", 3: "circuit_open"}
    assert all(f["reason"] for f in result["failed_stations"])


def test_a_slow_station_cannot_blow_the_request_budget(engine, monkeypatch):
    monkeypatch.setattr(comparison_engine, "REQUEST_DEADLINE_SECONDS", 1.2)
    monkeypatch.setattr(comparison_engine, "PROCESSING_RESERVE_SECONDS", 1.0)

    def get(sid):
        if sid == 2:
            time.sleep(1.5)                    # far beyond the budget
        return good()

    engine([station(1), station(2)], get)

    started = time.perf_counter()
    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)
    elapsed = time.perf_counter() - started

    assert elapsed < 1.2                       # returned without waiting for the slow one
    assert result["status"] == "partial"
    assert result["request"]["deadline_reached"] is True
    assert [s["station_id"] for s in result["reliability_ranking"]] == [1]
    missed = result["failed_stations"][0]
    assert (missed["station_id"], missed["code"]) == (2, "timeout")


def test_worker_threads_see_the_request_deadline(engine):
    seen = []

    def get(sid):
        seen.append(current_deadline())
        return good()

    engine([station(1), station(2)], get)
    comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert len(seen) == 2 and all(isinstance(d, Deadline) for d in seen)
    assert current_deadline() is None          # and it is cleaned up afterwards


def test_request_path_does_not_write_to_dynamodb_by_default(engine, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("the compare path must not persist observations")

    monkeypatch.setattr(comparison_engine, "save_observations", forbidden)
    engine([station(1)], lambda sid: good())

    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)
    assert result["status"] == "complete"


def test_no_data_source_means_a_clear_error_not_a_fake_result(monkeypatch):
    def down(*a):
        raise UpstreamError("HTTP 503")

    monkeypatch.setattr(comparison_engine, "discover_stations", down)

    with pytest.raises(ProviderUnavailable):
        comparison_engine.compare_ground("G", 25.6, 85.1, 10000)


@pytest.fixture
def readings_table(monkeypatch):
    with mock_aws():
        boto3.resource("dynamodb", region_name="ap-southeast-2").create_table(
            TableName="TestReadings",
            KeySchema=[{"AttributeName": "station_id", "KeyType": "HASH"},
                       {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "station_id", "AttributeType": "S"},
                                  {"AttributeName": "sk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        monkeypatch.setattr(store, "READINGS_TABLE", "TestReadings")
        store._tables.clear()
        yield
        store._tables.clear()


def test_failed_station_gets_a_labelled_last_known_reading(engine, monkeypatch, readings_table):
    monkeypatch.setattr(comparison_engine, "LAST_KNOWN_FALLBACK", True)

    two_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    store.write_reading(store.build_reading_item(
        2, "Station 2", "pm25", {"value": 55, "unit": UG, "observed_at": two_hours_ago}))

    def get(sid):
        if sid == 2:
            raise UpstreamError("HTTP 503")
        return good()

    engine([station(1), station(2)], get)
    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    failed = result["failed_stations"][0]
    last = failed["last_known"]["readings"]["pm25"]

    assert last["value"] == 55 and 110 <= last["age_minutes"] <= 130
    assert "not a current reading" in failed["last_known"]["note"]
    assert [s["station_id"] for s in result["pollution_ranking"]] == [1]   # never ranked


def test_last_known_lookup_failure_never_breaks_the_response(engine, monkeypatch):
    monkeypatch.setattr(comparison_engine, "LAST_KNOWN_FALLBACK", True)
    monkeypatch.setattr(store, "latest_readings",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("dynamo down")))

    def get(sid):
        raise UpstreamError("HTTP 503")

    engine([station(1)], get)
    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert result["status"] == "partial"
    assert "last_known" not in result["failed_stations"][0]


# ---------- provider abstraction (#1) ----------

def test_provider_registry_returns_the_openaq_adapter():
    provider = get_provider()
    assert isinstance(provider, DataProvider) and provider.name == "OpenAQ"


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError):
        get_provider("nope")


def test_engine_works_with_any_provider_implementation(monkeypatch):
    class Fake(DataProvider):
        name = "FakeSource"

        def discover_stations(self, lat, lon, radius=25000):
            return [station(1)]

        def get_station_data(self, station_id):
            return good()

    monkeypatch.setattr(comparison_engine, "get_provider", lambda *a: Fake())

    result = comparison_engine.compare_ground("G", 25.6, 85.1, 10000)

    assert result["data_sources"]["provider"] == "FakeSource"
    assert result["stations_compared"] == 1


# ---------- rate limiting (#25) ----------

def test_rate_limiter_allows_a_burst_then_blocks_then_refills():
    clock = Clock()
    limiter = RateLimiter(per_minute=60, burst=3, clock=clock)

    assert [limiter.allow("a")[0] for _ in range(3)] == [True, True, True]
    allowed, retry_after = limiter.allow("a")
    assert allowed is False and retry_after >= 1

    clock.advance(1.0)                         # 1 token per second
    assert limiter.allow("a")[0] is True
    assert limiter.allow("a")[0] is False


def test_rate_limits_are_per_client():
    limiter = RateLimiter(per_minute=1, burst=1, clock=Clock())
    assert limiter.allow("a")[0] is True
    assert limiter.allow("a")[0] is False
    assert limiter.allow("b")[0] is True


def test_rate_limit_of_zero_disables_it():
    limiter = RateLimiter(per_minute=0, burst=1)
    assert all(limiter.allow("a")[0] for _ in range(50))


def test_client_key_from_http_api_and_rest_api_events():
    assert client_key({"requestContext": {"http": {"sourceIp": "1.2.3.4"}}}) == "1.2.3.4"
    assert client_key({"requestContext": {"identity": {"sourceIp": "5.6.7.8"}}}) == "5.6.7.8"
    assert client_key({}) == "unknown"


# ---------- Lambda handler contract ----------

def event(ip="9.9.9.9", **overrides):
    body = {"ground_name": "G", "latitude": 25.6, "longitude": 85.1, "radius": 10000, **overrides}
    return {"requestContext": {"http": {"sourceIp": ip}}, "body": json.dumps(body)}


@pytest.fixture
def handler(monkeypatch):
    monkeypatch.setattr(lambda_function, "limiter", RateLimiter(per_minute=1, burst=2, clock=Clock()))
    monkeypatch.setattr(lambda_function, "compare_ground", lambda *a: {"status": "complete"})


def test_handler_returns_429_with_retry_after_when_rate_limited(handler):
    assert lambda_function.lambda_handler(event(), None)["statusCode"] == 200
    assert lambda_function.lambda_handler(event(), None)["statusCode"] == 200

    blocked = lambda_function.lambda_handler(event(), None)

    assert blocked["statusCode"] == 429
    assert int(blocked["headers"]["Retry-After"]) >= 1
    assert json.loads(blocked["body"])["code"] == "rate_limited"
    assert lambda_function.lambda_handler(event(ip="1.1.1.1"), None)["statusCode"] == 200


def test_every_handler_response_carries_cors_headers(handler):
    bad = lambda_function.lambda_handler(event(latitude=200), None)
    assert bad["statusCode"] == 400
    assert bad["headers"]["Access-Control-Allow-Origin"] == "*"
    assert json.loads(bad["body"])["code"] == "bad_request"


def test_handler_maps_provider_outage_to_503(monkeypatch):
    monkeypatch.setattr(lambda_function, "limiter", RateLimiter(per_minute=0))

    def down(*a):
        raise UpstreamError("HTTP 503")

    monkeypatch.setattr(lambda_function, "compare_ground", down)

    response = lambda_function.lambda_handler(event(), None)
    body = json.loads(response["body"])

    assert response["statusCode"] == 503
    assert body["code"] == "upstream_unavailable"
    assert "Retry-After" in response["headers"]


def test_simulated_openaq_outage_returns_a_fast_structured_503(monkeypatch):
    """End to end through the real HTTP client: no hang, no fabricated data."""
    monkeypatch.setattr(lambda_function, "limiter", RateLimiter(per_minute=0))
    monkeypatch.setattr(http_client, "_session", FakeSession([requests.ConnectionError("down")]))
    monkeypatch.setattr(http_client, "BACKOFF_BASE_SECONDS", 0.001)
    monkeypatch.setattr(comparison_engine, "REQUEST_DEADLINE_SECONDS", 5.0)

    started = time.perf_counter()
    response = lambda_function.lambda_handler(event(), None)
    elapsed = time.perf_counter() - started

    body = json.loads(response["body"])

    assert response["statusCode"] == 503
    assert body["code"] == "upstream_unavailable"
    assert "ground_name" not in body                      # no invented result
    assert elapsed < 3
