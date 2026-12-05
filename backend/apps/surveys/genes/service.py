"""Provider priority and bounded automatic failover (D-057).

One generation tries each usable provider once, in the configured order. Only the last one
may be retried (``MAX_RETRIES``, outage-like faults), so a generation makes at most
``providers + MAX_RETRIES`` HTTP calls, all within one ``TIMEOUT_SECONDS`` budget. A safety
refusal is final. Nothing here runs for invalid input, authorization or application limits:
those are settled before a provider is chosen.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from django.conf import settings

from . import availability, errors
from .base import Provider, setting
from .content import GenerationRequest
from .gemini import GeminiProvider
from .groq import GroqProvider

logger = logging.getLogger(__name__)

PROVIDERS: dict[str, Provider] = {p.name: p for p in (GeminiProvider(), GroqProvider())}
DEFAULT_ORDER = ("gemini", "groq")
_MIN_ATTEMPT_SECONDS = 5  # not worth starting a call with less time than this
# Which failure best describes a generation that no provider completed: first the ones a
# retry may fix, last the ones only an administrator can.
_RANK = (
    "genes_invalid_output",
    "genes_timeout",
    "genes_provider_error",
    "genes_quota_exhausted",
    "genes_model_unavailable",
    "genes_unavailable",
)


@dataclass(frozen=True)
class GenerationResult:
    draft: dict
    provider: str
    model: str


@dataclass(frozen=True)
class _Failure:
    error: errors.GenesError
    wait: int | None  # until that provider may be called again; None: now
    permanent: bool = False  # unusable settings: waiting will not help


def _cfg() -> dict:
    return settings.UNIVOX_GENES


def provider_order() -> list[Provider]:
    names = list(
        dict.fromkeys(
            n.strip(" \"'").lower() for n in setting("PROVIDER_ORDER").split(",") if n.strip()
        )
    )
    known = [PROVIDERS[n] for n in names if n in PROVIDERS]
    if len(known) < len(names):
        logger.error(
            "GENES configuration invalid: UNIVOX_GENES_PROVIDER_ORDER names an unknown provider "
            "(known: %s)",
            ", ".join(PROVIDERS),
        )
    return known or [PROVIDERS[n] for n in DEFAULT_ORDER]


def _usable() -> tuple[list[Provider], list[_Failure]]:
    """Providers worth trying now, and why the others are not. Raises if none is."""
    usable, skipped = [], []
    for provider in provider_order():
        if not provider.api_key():
            continue  # no key: a supported single-provider deployment
        problem = provider.configuration_problem()
        if problem:
            logger.error("GENES configuration invalid: %s", problem)  # never the value itself
            skipped.append(_Failure(errors.misconfigured(), None, permanent=True))
            continue
        paused = availability.cooldown(provider)
        if paused:
            logger.info(
                "GENES skipping provider=%s reason=%s cooldown_seconds=%s",
                provider.name,
                paused.code,
                paused.wait,
            )
            skipped.append(_Failure(paused, paused.wait))
            continue
        usable.append(provider)
    if not usable:
        if not skipped:
            raise errors.unconfigured()
        raise _unavailable(skipped)
    return usable, skipped


def check_availability() -> None:
    """Refuse before any allowance is touched when no provider could be called."""
    _usable()


def _unavailable(failures: list[_Failure]) -> errors.GenesError:
    """One error for a generation without a draft. A wait is announced only when every
    provider that could recover is cooling down; the shortest one counts."""
    chosen = min(failures, key=lambda f: _RANK.index(f.error.code)).error
    recoverable = [f.wait for f in failures if not f.permanent]
    wait = min(recoverable) if recoverable and all(recoverable) else None
    logger.warning("GENES unavailable: no provider can produce a draft reason=%s", chosen.code)
    return errors.GenesError(chosen.code, str(chosen.detail), chosen.status_code, retry_after=wait)


def generate_survey(req: GenerationRequest) -> GenerationResult:
    """A validated, unsaved survey draft from the first provider that can produce one."""
    usable, failures = _usable()
    started = time.monotonic()
    deadline = started + _cfg()["TIMEOUT_SECONDS"]  # total budget, every attempt included
    attempts = 0

    def elapsed_ms() -> int:
        return round((time.monotonic() - started) * 1000)

    for index, provider in enumerate(usable):
        last = index == len(usable) - 1
        if attempts and deadline - time.monotonic() < _MIN_ATTEMPT_SECONDS:
            logger.warning("GENES time budget spent after attempts=%s", attempts)
            break
        try:
            probe = availability.acquire(provider)
        except errors.GenesError as paused:
            failures.append(_Failure(paused, paused.wait))
            continue
        error = None
        try:
            for retry in range(1 + (max(0, _cfg()["MAX_RETRIES"]) if last else 0)):
                budget = deadline - time.monotonic()
                if retry and budget < _MIN_ATTEMPT_SECONDS:
                    break
                if not last:  # leave time for the next provider
                    budget = min(budget, _cfg()["PROVIDER_TIMEOUT_SECONDS"])
                attempts += 1
                logger.info(
                    "GENES attempt=%s provider=%s model=%s",
                    attempts,
                    provider.name,
                    provider.model(),
                )
                try:
                    draft = provider.generate(req, max(budget, 1))
                except errors.GenesError as exc:
                    error = exc
                    if exc.retryable:
                        continue
                    break
                availability.record_success(provider, probe)
                logger.info(
                    "GENES draft generated provider=%s model=%s attempts=%s failover=%s "
                    "duration_ms=%s",
                    provider.name,
                    provider.model(),
                    attempts,
                    "yes" if failures else "no",
                    elapsed_ms(),
                )
                return GenerationResult(draft, provider.name, provider.model())
        except BaseException:
            availability.release(provider, probe)
            raise
        availability.record_failure(provider, error, probe)
        if error.code == "genes_refused":
            logger.warning("GENES refused by provider=%s; not trying another", provider.name)
            raise error
        failures.append(_Failure(error, availability.remaining(provider) or None))
        if not last:
            logger.warning(
                "GENES failover from=%s to=%s reason=%s",
                provider.name,
                usable[index + 1].name,
                error.code,
            )
    logger.warning("GENES generation failed attempts=%s duration_ms=%s", attempts, elapsed_ms())
    raise _unavailable(failures)
