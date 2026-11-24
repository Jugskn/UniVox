"""Push notifications for survey results (M3.11, D-022).

Messages tell subscribers *that* something changed, never *what*: no counts, no answers,
no identities. Clients refetch ``GET /api/v1/surveys/{id}/results/`` (or the creator and
administrator equivalents), which re-checks authorization on every request.

``results.changed`` carries an opaque ``version``: a keyed digest of the released (already
suppressed) results document. It is sent only when that document changes, so while results
are below the D-029 threshold no notification follows individual responses, and the
stream cannot be used to count respondents.

All sends happen after the database transaction commits. If Redis (the channel layer) is
unavailable, the send is dropped and logged; the REST API keeps working and clients catch
up on their next refetch or reconnect.
"""

from __future__ import annotations

import logging
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from apps.common.resilient_cache import redis_breaker, shared_cache

logger = logging.getLogger("univox.realtime")
DIGEST_TTL_SECONDS = 7 * 24 * 3600


def group_name(survey_id) -> str:
    """Channels group per survey: only [a-z0-9.] characters, well under 100."""
    return f"univox.survey.{uuid.UUID(str(survey_id)).hex}"


def _digest_key(survey_id) -> str:
    return f"realtime:results-digest:{uuid.UUID(str(survey_id)).hex}"


def _send(survey_id, message: dict) -> bool:
    layer = get_channel_layer()
    if layer is None or redis_breaker.is_open():
        return False  # Redis recently failed: skip quickly instead of waiting on timeouts
    try:
        async_to_sync(layer.group_send)(group_name(survey_id), message)
    except Exception as exc:  # Redis down or saturated: never fail the caller
        redis_breaker.trip(exc, "Push notification not delivered")
        return False
    return True


def current_version(survey) -> str:
    from apps.responses.aggregation import released_digest
    from apps.responses.results import public_document

    return released_digest(public_document(survey))


def results_may_have_changed(survey_id) -> bool:
    """Notify subscribers if the released results document changed. Returns True when a
    notification was sent."""
    from apps.surveys.models import Survey

    try:
        survey = Survey.objects.get(pk=survey_id)
        version = current_version(survey)
    except Exception:
        logger.exception("Could not compute the results version of a survey.")
        return False
    key = _digest_key(survey_id)
    if shared_cache.get(key) == version:
        return False
    shared_cache.set(key, version, DIGEST_TTL_SECONDS)
    return _send(survey_id, {"type": "results.changed", "version": version})


def survey_changed(survey_id) -> bool:
    """A lifecycle change (opened, closed, removed). Subscribers re-check access."""
    return _send(survey_id, {"type": "survey.changed"})
