"""
Two-level cache for slow-changing upstream data (Roadmap Phase 3: #2, #24).

    memory (per Lambda environment)  ->  DynamoDB (shared by all environments)
                                     ->  upstream (via the caller's fetch)

A cold start or a second parallel Lambda environment therefore reuses what
another one already fetched instead of repeating expensive upstream calls.

If the upstream fails and an EXPIRED entry exists, it is returned flagged as
stale (``meta["stale"] is True``) so callers can label it honestly; with no
entry at all the upstream error propagates.

The shared layer is best-effort: any DynamoDB problem is treated as a cache
miss, never as a request failure, and the layer pauses itself briefly after a
failure so a missing table or permission cannot slow every request.
Disable it with SHARED_CACHE_TABLE="" (the tests do).
"""

import json
import os
import threading
import time

import boto3
from botocore.config import Config

from services.http_client import ProviderUnavailable

SHARED_CACHE_TABLE = os.getenv("SHARED_CACHE_TABLE", "ClearAirCache")
REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-southeast-2"

# Expired entries are kept this long (DynamoDB TTL) so they can still be
# served, clearly labelled, when the upstream is down.
STALE_GRACE_SECONDS = int(os.getenv("CACHE_STALE_GRACE_SECONDS", str(7 * 24 * 3600)))

SHARED_FAILURE_PAUSE_SECONDS = 120


class SharedStore:
    """DynamoDB-backed key/value store with logical expiry plus a stale grace."""

    def __init__(self, table_name=None, clock=time.time):
        self._table_name = SHARED_CACHE_TABLE if table_name is None else table_name
        self._clock = clock
        self._table = None
        self._paused_until = 0.0

    @property
    def enabled(self):
        return bool(self._table_name) and self._clock() >= self._paused_until

    def _handle(self):
        if self._table is None:
            self._table = boto3.resource(
                "dynamodb",
                region_name=REGION,
                config=Config(
                    connect_timeout=2,
                    read_timeout=3,
                    retries={"max_attempts": 1},
                ),
            ).Table(self._table_name)

        return self._table

    def _pause(self):
        self._paused_until = self._clock() + SHARED_FAILURE_PAUSE_SECONDS

    def get(self, key):
        """Returns (value, stored_at, fresh_until) or None."""
        if not self.enabled:
            return None

        try:
            item = self._handle().get_item(Key={"cache_key": key}).get("Item")
        except Exception:
            self._pause()
            return None

        if not item:
            return None

        try:
            return (
                json.loads(item["payload"]),
                float(item["stored_at"]),
                float(item["fresh_until"]),
            )
        except (KeyError, ValueError, TypeError):
            return None

    def put(self, key, value, ttl_seconds):
        if not self.enabled:
            return

        now = self._clock()

        try:
            self._handle().put_item(Item={
                "cache_key": key,
                "payload": json.dumps(value),
                "stored_at": int(now),
                "fresh_until": int(now + ttl_seconds),
                "expires_at": int(now + ttl_seconds + STALE_GRACE_SECONDS),
            })
        except Exception:
            self._pause()


class TieredCache:
    def __init__(self, shared=None, clock=time.time):
        self._clock = clock
        self._memory = {}  # key -> (value, stored_at, fresh_until)
        self._lock = threading.Lock()
        self.shared = shared if shared is not None else SharedStore(clock=clock)

    def clear_memory(self):
        with self._lock:
            self._memory.clear()

    def _remember(self, key, entry):
        with self._lock:
            self._memory[key] = entry

    def get_or_fetch(self, key, ttl_seconds, fetch):
        """
        Returns (value, meta). meta = {"source": ..., "age_seconds": ...,
        "stale": bool}, source one of memory | shared_cache | upstream |
        stale_cache.
        """
        now = self._clock()

        with self._lock:
            memory_entry = self._memory.get(key)

        if memory_entry and now < memory_entry[2]:
            return memory_entry[0], self._meta("memory", memory_entry, now)

        shared_entry = self.shared.get(key)

        if shared_entry and now < shared_entry[2]:
            self._remember(key, shared_entry)
            return shared_entry[0], self._meta("shared_cache", shared_entry, now)

        try:
            value = fetch()
        except ProviderUnavailable:
            stale = max(
                (e for e in (memory_entry, shared_entry) if e),
                key=lambda e: e[1],
                default=None,
            )

            if stale is None:
                raise

            return stale[0], self._meta("stale_cache", stale, now, stale=True)

        entry = (value, now, now + ttl_seconds)
        self._remember(key, entry)
        self.shared.put(key, value, ttl_seconds)

        return value, {"source": "upstream", "age_seconds": 0, "stale": False}

    @staticmethod
    def _meta(source, entry, now, stale=False):
        return {
            "source": source,
            "age_seconds": int(max(0, now - entry[1])),
            "stale": stale,
        }


# Process-wide cache used by the providers.
cache = TieredCache()
