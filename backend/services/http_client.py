"""
Resilient HTTP access to the upstream data source (Roadmap Phase 3: #21, #27).

* One shared ``requests.Session`` (connection reuse across threads).
* Short per-request timeouts, always capped by the request-wide DEADLINE so a
  slow upstream can never push the Lambda past the API Gateway limit.
* Retries ONLY transient failures (429, 5xx, timeouts, connection errors) with
  exponential backoff and full jitter, a small retry cap, and never beyond the
  deadline. 4xx other than 429 are not retried.
* A small circuit breaker per host: after repeated failures calls fail fast
  for a cool-down, then one trial request is allowed through.

The deadline travels in a ContextVar so existing function signatures stay
unchanged (compare_ground sets it; worker threads receive a copy of the
context).
"""

import contextvars
import os
import random
import threading
import time
from urllib.parse import urlparse

import requests

CONNECT_TIMEOUT = float(os.getenv("UPSTREAM_CONNECT_TIMEOUT", "3"))
READ_TIMEOUT = float(os.getenv("UPSTREAM_READ_TIMEOUT", "8"))
MAX_RETRIES = int(os.getenv("UPSTREAM_MAX_RETRIES", "2"))
BACKOFF_BASE_SECONDS = float(os.getenv("UPSTREAM_BACKOFF_BASE", "0.4"))
BACKOFF_MAX_SECONDS = float(os.getenv("UPSTREAM_BACKOFF_MAX", "3"))
RETRY_AFTER_MAX_SECONDS = 5.0
MIN_RETRY_ATTEMPT_SECONDS = 0.5
BREAKER_FAILURE_THRESHOLD = int(os.getenv("BREAKER_FAILURE_THRESHOLD", "5"))
BREAKER_COOLDOWN_SECONDS = float(os.getenv("BREAKER_COOLDOWN_SECONDS", "30"))

TRANSIENT_STATUS = {429, 500, 502, 503, 504}


# ---------- errors ----------

class ProviderUnavailable(Exception):
    """The upstream data source could not be used for this request."""


class UpstreamError(ProviderUnavailable):
    """The upstream returned an error or could not be reached (after retries)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class DeadlineExceeded(ProviderUnavailable):
    """The request-wide deadline ran out."""


class CircuitOpenError(ProviderUnavailable):
    """Calls are being short-circuited after repeated upstream failures."""


# ---------- request deadline ----------

class Deadline:
    def __init__(self, seconds, clock=time.monotonic):
        self._clock = clock
        self.seconds = seconds
        self._end = clock() + seconds

    def remaining(self):
        return self._end - self._clock()

    def expired(self):
        return self.remaining() <= 0


_deadline = contextvars.ContextVar("request_deadline", default=None)


def set_deadline(deadline):
    """Returns a token for reset_deadline()."""
    return _deadline.set(deadline)


def reset_deadline(token):
    _deadline.reset(token)


def current_deadline():
    return _deadline.get()


# ---------- circuit breaker ----------

class CircuitBreaker:
    CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"

    def __init__(
        self,
        failure_threshold=BREAKER_FAILURE_THRESHOLD,
        cooldown_seconds=BREAKER_COOLDOWN_SECONDS,
        clock=time.monotonic,
    ):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at = None
        self._trial_in_flight = False

    @property
    def state(self):
        with self._lock:
            return self._state_locked()

    def _state_locked(self):
        if self._opened_at is None:
            return self.CLOSED

        if self._clock() - self._opened_at >= self.cooldown_seconds:
            return self.HALF_OPEN

        return self.OPEN

    def retry_after_seconds(self):
        with self._lock:
            if self._opened_at is None:
                return 0

            return max(
                0, self.cooldown_seconds - (self._clock() - self._opened_at)
            )

    def before_call(self):
        """Raise CircuitOpenError if the call must not be attempted."""
        with self._lock:
            state = self._state_locked()

            if state == self.CLOSED:
                return

            if state == self.HALF_OPEN and not self._trial_in_flight:
                self._trial_in_flight = True  # exactly one trial request
                return

        raise CircuitOpenError(
            "upstream temporarily disabled after repeated failures"
        )

    def record_success(self):
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._trial_in_flight = False

    def record_failure(self):
        with self._lock:
            self._trial_in_flight = False
            self._failures += 1

            if self._failures >= self.failure_threshold:
                self._opened_at = self._clock()


_breakers = {}
_breakers_lock = threading.Lock()


def breaker_for(host):
    with _breakers_lock:
        if host not in _breakers:
            _breakers[host] = CircuitBreaker()

        return _breakers[host]


def reset_breakers():
    with _breakers_lock:
        _breakers.clear()


# ---------- session ----------

_session = requests.Session()
_session.mount(
    "https://",
    requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=16),
)


def backoff_delay(attempt, rng=random.random):
    """Exponential backoff with full jitter; attempt starts at 0."""
    ceiling = min(BACKOFF_MAX_SECONDS, BACKOFF_BASE_SECONDS * (2 ** attempt))
    return rng() * ceiling


def _retry_after(response):
    value = response.headers.get("Retry-After")

    try:
        return min(float(value), RETRY_AFTER_MAX_SECONDS)
    except (TypeError, ValueError):
        return None


def get_json(
    url,
    *,
    headers=None,
    params=None,
    max_retries=None,
    sleep=time.sleep,
    session=None,
):
    """
    GET ``url`` and return the parsed JSON body.

    Raises ProviderUnavailable subclasses; never blocks past the request
    deadline (when one is set).
    """
    session = session or _session
    retries = MAX_RETRIES if max_retries is None else max_retries
    breaker = breaker_for(urlparse(url).netloc)
    deadline = current_deadline()

    last_error = None

    for attempt in range(retries + 1):

        remaining = deadline.remaining() if deadline else None

        if remaining is not None and remaining <= 0.05:
            raise DeadlineExceeded(
                "request deadline reached before the upstream responded"
            )

        breaker.before_call()

        read_timeout = (
            READ_TIMEOUT if remaining is None else min(READ_TIMEOUT, remaining)
        )
        connect_timeout = (
            CONNECT_TIMEOUT if remaining is None else min(CONNECT_TIMEOUT, remaining)
        )

        wait = None

        try:
            response = session.get(
                url,
                headers=headers,
                params=params,
                timeout=(connect_timeout, read_timeout),
            )
        except (requests.Timeout, requests.ConnectionError) as error:
            breaker.record_failure()
            last_error = UpstreamError(
                f"{type(error).__name__}: {str(error)[:150]}"
            )
        else:
            if response.status_code in TRANSIENT_STATUS:
                breaker.record_failure()
                last_error = UpstreamError(
                    f"upstream returned HTTP {response.status_code}",
                    status=response.status_code,
                )
                wait = _retry_after(response)
            elif response.status_code >= 400:
                # Client errors (bad key, bad id) are our problem, not the
                # upstream being down: do not retry and do not trip the breaker.
                breaker.record_success()
                raise UpstreamError(
                    f"upstream returned HTTP {response.status_code}",
                    status=response.status_code,
                )
            else:
                breaker.record_success()
                return response.json()

        if attempt >= retries:
            break

        delay = wait if wait is not None else backoff_delay(attempt)

        if deadline is not None:
            # Leave time for the retry itself; otherwise give up now.
            if deadline.remaining() <= delay + MIN_RETRY_ATTEMPT_SECONDS:
                raise DeadlineExceeded(
                    "request deadline reached while retrying the upstream"
                ) from last_error

        sleep(delay)

    raise last_error
