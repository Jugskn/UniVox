"""Throttle cache that survives a Redis outage (D-022).

Throttle counters live in the shared ``default`` cache (Redis when ``REDIS_URL`` is set), so
every worker and instance counts the same requests. If Redis cannot be reached, the
throttles fall back to a per-process memory cache instead of failing the request. That is
the Phase 1-2 behaviour: limits still apply, but per process, so they are looser with
several workers. OTP attempt and send limits are stored in PostgreSQL and are unaffected.

A circuit breaker keeps an outage cheap: after one failure, Redis is skipped for
``UNIVOX_REDIS_RETRY_SECONDS`` (30 s), so requests do not each wait for connection or DNS
timeouts. Failures are logged at most once a minute, without keys or client data.
"""

from __future__ import annotations

import logging
import threading
import time

from django.conf import settings
from django.core.cache import caches
from django.core.cache.backends.locmem import LocMemCache

logger = logging.getLogger("univox.cache")

_fallback = LocMemCache("univox-throttle-fallback", {"OPTIONS": {"MAX_ENTRIES": 10_000}})
_WARN_EVERY_SECONDS = 60


class CircuitBreaker:
    """Open for a while after a failure: callers skip the remote service meanwhile."""

    def __init__(self, name: str):
        self.name = name
        self._open_until = 0.0
        self._last_warning = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _retry_seconds() -> float:
        return float(getattr(settings, "UNIVOX_REDIS_RETRY_SECONDS", 30))

    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def trip(self, exc: Exception, message: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._open_until = now + self._retry_seconds()
            warn = now - self._last_warning >= _WARN_EVERY_SECONDS
            if warn:
                self._last_warning = now
        if warn:
            logger.warning(
                "%s (%s); retrying in %ss.", message, type(exc).__name__, int(self._retry_seconds())
            )

    def reset(self) -> None:
        with self._lock:
            self._open_until = 0.0
            self._last_warning = 0.0


redis_breaker = CircuitBreaker("redis")


class ResilientCache:
    """The subset of the cache API that DRF throttles use: get, set, add, delete."""

    def __init__(self, alias: str = "default", breaker: CircuitBreaker = redis_breaker):
        self.alias = alias
        self.breaker = breaker

    def _call(self, method: str, *args, **kwargs):
        if not self.breaker.is_open():
            try:
                return getattr(caches[self.alias], method)(*args, **kwargs)
            except Exception as exc:  # any backend/network error: degrade, never fail
                self.breaker.trip(
                    exc, "Shared cache unavailable; throttling falls back to per-process memory"
                )
        return getattr(_fallback, method)(*args, **kwargs)

    def get(self, key, default=None):
        return self._call("get", key, default)

    def set(self, key, value, timeout=None):
        return self._call("set", key, value, timeout)

    def add(self, key, value, timeout=None):
        return self._call("add", key, value, timeout)

    def delete(self, key):
        return self._call("delete", key)


throttle_cache = ResilientCache()
# The same resilient wrapper for small shared values (for example, the last results
# version sent to WebSocket subscribers).
shared_cache = throttle_cache
