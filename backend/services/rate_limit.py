"""
Per-client rate limiting inside the Lambda (Roadmap Phase 3: #25).

A token bucket per client IP, held in memory. This is a SECOND layer only:
each Lambda execution environment keeps its own counters, so it limits bursts
from one client hitting one environment. The real quota lives at API Gateway
(usage plan / throttling, Phase 4).
"""

import os
import threading
import time

RATE_LIMIT_PER_MINUTE = float(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
RATE_LIMIT_BURST = float(os.getenv("RATE_LIMIT_BURST", "10"))

MAX_TRACKED_CLIENTS = 5000
IDLE_PURGE_SECONDS = 600


class RateLimiter:
    def __init__(
        self,
        per_minute=RATE_LIMIT_PER_MINUTE,
        burst=RATE_LIMIT_BURST,
        clock=time.monotonic,
    ):
        self.rate = per_minute / 60.0  # tokens per second
        self.burst = burst
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets = {}  # key -> [tokens, last_seen]

    def allow(self, key):
        """Returns (allowed, retry_after_seconds)."""
        if self.rate <= 0:
            return True, 0  # disabled

        now = self._clock()

        with self._lock:
            if len(self._buckets) > MAX_TRACKED_CLIENTS:
                self._purge(now)

            tokens, last = self._buckets.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)

            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                return True, 0

            self._buckets[key] = (tokens, now)
            return False, max(1, int((1 - tokens) / self.rate) + 1)

    def _purge(self, now):
        cutoff = now - IDLE_PURGE_SECONDS
        self._buckets = {
            k: v for k, v in self._buckets.items() if v[1] >= cutoff
        }


def client_key(event):
    """Best available client identity from an API Gateway event."""
    context = (event or {}).get("requestContext") or {}

    return (
        (context.get("http") or {}).get("sourceIp")
        or (context.get("identity") or {}).get("sourceIp")
        or "unknown"
    )


limiter = RateLimiter()
