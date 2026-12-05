"""Independent availability of each provider, in the shared throttle cache (D-022).

* **Cooldown:** a configuration, permission, model or quota rejection pauses that provider
  only; so do several outage-like failures in a row.
* **Recovery:** when a cooldown expires, one request at a time (an atomic cache ``add``)
  probes the provider. Others skip it until the probe has answered.
* Keys include the provider's configuration fingerprint, so a corrected key or model
  applies at once.
"""

from __future__ import annotations

import logging
import math
import time

from django.conf import settings

from apps.common.resilient_cache import throttle_cache

from . import errors
from .base import Provider

logger = logging.getLogger(__name__)

_PREFIX = "genes:v2:provider"
_REMEMBER_SECONDS = 3600  # how long after a cooldown the next call is still a lone probe
_PROBE_WAIT_SECONDS = 5


def _cfg() -> dict:
    return settings.UNIVOX_GENES


def _key(provider: Provider, kind: str) -> str:
    return f"{_PREFIX}:{provider.name}:{provider.fingerprint()}:{kind}"


def _blocked_error(block: dict, wait: int) -> errors.GenesError:
    return errors.GenesError(block["code"], block["message"], block["status"], retry_after=wait)


def remaining(provider: Provider) -> int:
    """Seconds of cooldown left (0: none)."""
    block = throttle_cache.get(_key(provider, "block"))
    return max(0, math.ceil(block["until"] - time.time())) if block else 0


def cooldown(provider: Provider) -> errors.GenesError | None:
    """The error to answer with while the provider is cooling down, without calling it."""
    block = throttle_cache.get(_key(provider, "block"))
    wait = math.ceil(block["until"] - time.time()) if block else 0
    return _blocked_error(block, wait) if wait > 0 else None


def acquire(provider: Provider) -> bool:
    """Permission to call the provider now. Returns whether this call is a recovery probe;
    raises while it is cooling down or another request is already probing it."""
    block = throttle_cache.get(_key(provider, "block"))
    if not block:
        return False
    wait = math.ceil(block["until"] - time.time())
    if wait > 0:
        raise _blocked_error(block, wait)
    if not throttle_cache.add(_key(provider, "probe"), 1, _cfg()["TIMEOUT_SECONDS"] + 10):
        raise _blocked_error(block, _PROBE_WAIT_SECONDS)
    logger.info("GENES probing recovery provider=%s", provider.name)
    return True


def release(provider: Provider, probe: bool) -> None:
    if probe:
        throttle_cache.delete(_key(provider, "probe"))


def _clear_streak(provider: Provider) -> None:
    for n in range(1, _cfg()["OUTAGE_THRESHOLD"] + 1):
        throttle_cache.delete(_key(provider, f"fault{n}"))


def _count_fault(provider: Provider) -> int:
    """Atomically take the next slot of the outage streak; returns its number."""
    threshold = _cfg()["OUTAGE_THRESHOLD"]
    for n in range(1, threshold + 1):
        if throttle_cache.add(_key(provider, f"fault{n}"), 1, _cfg()["FAILURE_WINDOW_SECONDS"]):
            return n
    return threshold


def _start_cooldown(provider: Provider, error: errors.GenesError, seconds: int) -> None:
    block = {
        "code": error.code,
        "message": str(error.detail),
        "status": error.status_code,
        "until": time.time() + seconds,
    }
    throttle_cache.set(_key(provider, "block"), block, seconds + _REMEMBER_SECONDS)
    logger.warning(
        "GENES cooldown started provider=%s reason=%s seconds=%s",
        provider.name,
        error.code,
        seconds,
    )


def record_success(provider: Provider, probe: bool) -> None:
    _clear_streak(provider)
    if probe:
        throttle_cache.delete(_key(provider, "block"))
        release(provider, probe)
        logger.info("GENES provider recovered provider=%s", provider.name)


def record_failure(provider: Provider, error: errors.GenesError, probe: bool) -> None:
    if error.block_seconds:
        _start_cooldown(provider, error, error.block_seconds)
    elif error.transient:
        # A failed probe goes straight back into cooldown.
        if _count_fault(provider) >= _cfg()["OUTAGE_THRESHOLD"] or probe:
            _start_cooldown(provider, error, _cfg()["OUTAGE_COOLDOWN_SECONDS"])
    else:  # the provider answered; the fault lay with this one generation
        _clear_streak(provider)
        if probe:
            throttle_cache.delete(_key(provider, "block"))
    release(provider, probe)
