"""GENES allowances and cooldowns (D-054).

The request throttle on the view bounds how often an account may ask at all. This module
decides whether a *provider call* may happen, and separates what a call produced:

* a usable draft counts against the hourly allowance;
* a call that cost quota without a draft (invalid output, timeout, provider fault) counts
  against a short failure window, so failures never lock a creator out for an hour;
* a rejected configuration or exhausted quota is nobody's fault: nothing is counted, and
  GENES stops calling the provider for everyone until the cooldown ends.

One generation per account runs at a time (an atomic cache ``add``), which is what makes
the counters safe against concurrent requests. Counters share the throttle cache (D-022).
"""

from __future__ import annotations

import hashlib
import math
import time

from django.conf import settings
from rest_framework import status

from apps.common.resilient_cache import throttle_cache

from . import genes

_HOUR = 3600
_PREFIX = "genes:v1"
# Failures that reached (or tried to reach) the provider and may have consumed quota.
_COSTLY = {"genes_invalid_output", "genes_timeout", "genes_provider_error"}


def _cfg() -> dict:
    return settings.UNIVOX_GENES


def _minutes(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    return f"{minutes} minute{'' if minutes == 1 else 's'}"


def _recent(key: str, window: int, now: float) -> list[float]:
    return [t for t in (throttle_cache.get(key) or []) if now - t < window]


def _wait_for_room(stamps: list[float], limit: int, window: int, now: float) -> int:
    """Seconds until fewer than ``limit`` entries remain in the window (0: there is room)."""
    if limit <= 0 or len(stamps) < limit:
        return 0
    return max(1, math.ceil(sorted(stamps)[-limit] + window - now))


def _remember(key: str, window: int, now: float) -> list[float]:
    stamps = [*_recent(key, window, now), now]
    throttle_cache.set(key, stamps, window)
    return stamps


def _block_key() -> str:
    return f"{_PREFIX}:block:{genes.config_fingerprint()}"


def _check_block(now: float) -> None:
    """A recent configuration or quota rejection: answer without calling the provider."""
    block = throttle_cache.get(_block_key())
    if not block or block["until"] <= now:
        return
    wait = max(1, math.ceil(block["until"] - now))
    raise genes.GenesError(block["code"], block["message"], block["status"], retry_after=wait)


def _start_block(error: genes.GenesError, now: float) -> None:
    block = {
        "code": error.get_codes(),
        "message": str(error.detail),
        "status": error.status_code,
        "until": now + error.block_seconds,
    }
    throttle_cache.set(_block_key(), block, error.block_seconds)


def guarded_generate(user_pk, req: genes.GenerationRequest) -> dict:
    """``genes.generate_survey`` within the account's allowances."""
    genes.check_configuration()
    now = time.time()
    _check_block(now)

    cfg = _cfg()
    ident = hashlib.sha256(f"user:{user_pk}".encode()).hexdigest()[:32]
    lock = f"{_PREFIX}:lock:{ident}"
    if not throttle_cache.add(lock, 1, cfg["TIMEOUT_SECONDS"] + 30):
        raise genes.GenesError(
            "genes_in_progress",
            "GENES is already drafting a survey for your account. Wait for it to finish.",
            status.HTTP_409_CONFLICT,
        )
    try:
        window = cfg["FAILURE_WINDOW_SECONDS"]
        done_key, failed_key = f"{_PREFIX}:ok:{ident}", f"{_PREFIX}:failed:{ident}"
        done = _recent(done_key, _HOUR, now)
        wait = _wait_for_room(done, cfg["SUCCESS_PER_HOUR"], _HOUR, now)
        if wait:
            raise genes.GenesError(
                "genes_limit_reached",
                f"You have generated {cfg['SUCCESS_PER_HOUR']} drafts in the past hour. "
                f"You can generate again in about {_minutes(wait)}.",
                status.HTTP_429_TOO_MANY_REQUESTS,
                retry_after=wait,
            )
        failed = _recent(failed_key, window, now)
        wait = _wait_for_room(failed, cfg["FAILURES_PER_WINDOW"], window, now)
        if wait:
            raise genes.GenesError(
                "genes_cooldown",
                "Several GENES attempts in a row did not produce a draft. "
                f"Try again in about {_minutes(wait)}, or create the survey manually.",
                status.HTTP_429_TOO_MANY_REQUESTS,
                retry_after=wait,
            )
        try:
            draft = genes.generate_survey(req)
        except genes.GenesError as error:
            after = time.time()
            if error.block_seconds:
                _start_block(error, after)
            elif error.get_codes() in _COSTLY:
                failed = _remember(failed_key, window, after)
                # If that was the last one allowed, say now how long the pause is.
                error.set_retry_after(
                    _wait_for_room(failed, cfg["FAILURES_PER_WINDOW"], window, after) or None
                )
            raise
        _remember(done_key, _HOUR, time.time())
        return draft
    finally:
        throttle_cache.delete(lock)
