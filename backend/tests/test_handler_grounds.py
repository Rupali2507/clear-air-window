import json

import pytest

import lambda_function
from services.http_client import ProviderUnavailable

GROUND = {"ground_name": "A", "latitude": 25.6, "longitude": 85.1}


class FakeLimiter:
    def __init__(self, allow_first=1000):
        self.calls = 0
        self.allow_first = allow_first

    def allow(self, key):
        self.calls += 1
        return self.calls <= self.allow_first, 7


@pytest.fixture
def limiter(monkeypatch):
    fake = FakeLimiter()
    monkeypatch.setattr(lambda_function, "limiter", fake)
    monkeypatch.setattr(lambda_function, "client_key", lambda event: "test")
    return fake


def post(payload):
    return lambda_function.lambda_handler({"body": json.dumps(payload)}, None)


def test_grounds_request_is_routed_and_returns_200(monkeypatch, limiter):
    monkeypatch.setattr(
        lambda_function, "compare_grounds", lambda g: {"grounds": [1, 2]})
    out = post({"grounds": [GROUND, GROUND]})
    assert out["statusCode"] == 200
    assert json.loads(out["body"]) == {"grounds": [1, 2]}
    assert out["headers"]["Access-Control-Allow-Origin"] == "*"


def test_each_ground_spends_one_rate_limit_token(monkeypatch, limiter):
    monkeypatch.setattr(lambda_function, "compare_grounds", lambda g: {})
    post({"grounds": [GROUND, GROUND, GROUND]})
    assert limiter.calls == 3


def test_multi_ground_is_rate_limited(monkeypatch):
    fake = FakeLimiter(allow_first=1)
    monkeypatch.setattr(lambda_function, "limiter", fake)
    monkeypatch.setattr(lambda_function, "client_key", lambda event: "test")
    monkeypatch.setattr(lambda_function, "compare_grounds", lambda g: {})
    out = post({"grounds": [GROUND, GROUND, GROUND]})
    assert out["statusCode"] == 429
    assert out["headers"]["Retry-After"] == "7"
    assert out["headers"]["Access-Control-Allow-Origin"] == "*"


def test_too_many_grounds_is_a_400(limiter):
    out = post({"grounds": [GROUND] * 5})
    assert out["statusCode"] == 400


def test_outage_on_every_ground_maps_to_503(monkeypatch, limiter):
    def boom(*args, **kwargs):
        raise ProviderUnavailable("down")

    from services import ground_comparison
    monkeypatch.setattr(ground_comparison, "compare_ground", boom)
    out = post({"grounds": [GROUND, GROUND]})
    assert out["statusCode"] == 503
    assert out["headers"]["Retry-After"] == "15"

def test_demo_flag_returns_the_seeded_scenario(limiter):
    out = post({"demo": True})
    assert out["statusCode"] == 200
    assert json.loads(out["body"])["demo"] is True    