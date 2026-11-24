"""Keyed identifiers for anonymous participation (D-012). Two independent secrets:

``UNIVOX_PARTICIPATION_GUARD_KEY`` (existing, Phase 1)
    survey guard = HMAC-SHA256(key, "univox:survey-guard:v1:" + survey id + ":" + email)
    The email is the normalized institutional email: the authoritative stable identifier
    (D-005, D-006, Phase 1 defaults: a membership record's email is required, verified by
    OTP, unique and immutable). The same member therefore gets the same guard after
    withdrawing and re-registering, so they cannot answer the same survey twice. The guard
    is per survey, so guards of different surveys cannot be joined.

    id guard = HMAC-SHA256(key, "univox:survey-guard-id:v1:" + survey id + ":" + the
    normalized university ID of the linked membership record), stored *in addition* when
    the record has an ID (D-035). It covers a record replaced by one with a new email but
    the same university ID. Email guards written before D-035 stay valid as they are.

``UNIVOX_RESPONDENT_KEY_SECRET`` (new, Phase 3)
    respondent key = HMAC-SHA256(secret, "univox:respondent-key:v1:" + survey id + ":" +
    the account's random respondent salt)
    It ties a member to their own submission for viewing, revision and withdrawal. Account
    withdrawal erases the salt, which severs every link at once: a re-registered account
    gets a new salt and cannot reach the old answers, while the guard still blocks a second
    submission.

    results entitlement = HMAC-SHA256(secret, "univox:results-entitlement:v1:" + respondent
    key) (D-036). Written when participation records are deleted, just before the
    submission's key is erased, so the entitlement is not linked to any submission or answer.

Neither value is ever returned by the API, logged or broadcast. Without the secrets, a
database copy cannot link a guard or a submission to a person; with the secrets and an
email, the server operator could, which is why both secrets live only in the host secret
store. Rotation: set the old value as ``*_PREVIOUS`` while rotating; lookups accept both,
new rows use the current one (see docs/DECISIONS.md).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from django.conf import settings

from apps.accounts.emails import normalize_email

_GUARD_PREFIX = b"univox:survey-guard:v1:"
_RESPONDENT_PREFIX = b"univox:respondent-key:v1:"
_IDEMPOTENCY_PREFIX = b"univox:idempotency:v1:"
_ID_GUARD_PREFIX = b"univox:survey-guard-id:v1:"
_ENTITLEMENT_PREFIX = b"univox:results-entitlement:v1:"
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


def _mac(key: str, prefix: bytes, *parts: str) -> str:
    message = prefix + b":".join(part.encode() for part in parts)
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def _keys(current: str, previous: str) -> list[str]:
    return [k for k in (current, previous) if k]


def guard_keys() -> list[str]:
    return _keys(
        settings.UNIVOX_PARTICIPATION_GUARD_KEY, settings.UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS
    )


def respondent_secrets() -> list[str]:
    return _keys(
        settings.UNIVOX_RESPONDENT_KEY_SECRET, settings.UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS
    )


def survey_guards(survey_id, email: str) -> list[str]:
    """Every guard value this member may have for the survey; the current key's first."""
    normalized = normalize_email(email)
    return [_mac(k, _GUARD_PREFIX, str(survey_id), normalized) for k in guard_keys()]


def normalize_institutional_id(value) -> str:
    """University ID as compared for guards: whitespace removed, upper case."""
    return "".join(str(value or "").split()).upper()


def institutional_id_of(user) -> str:
    record = getattr(user, "membership", None)
    return normalize_institutional_id(getattr(record, "institutional_id", "")) if record else ""


def id_guards(survey_id, institutional_id: str) -> list[str]:
    normalized = normalize_institutional_id(institutional_id)
    if not normalized:
        return []
    return [_mac(k, _ID_GUARD_PREFIX, str(survey_id), normalized) for k in guard_keys()]


def member_guards(survey_id, user) -> list[str]:
    """Every guard that identifies this member for the survey (email and, if any, ID)."""
    return [
        *survey_guards(survey_id, user.email),
        *id_guards(survey_id, institutional_id_of(user)),
    ]


def guards_to_store(survey_id, user) -> list[str]:
    """The guards a new submission records: current key only."""
    stored = [survey_guards(survey_id, user.email)[0]]
    ids = id_guards(survey_id, institutional_id_of(user))
    if ids:
        stored.append(ids[0])
    return stored


def entitlement_for_key(respondent_key: str) -> str:
    return _mac(settings.UNIVOX_RESPONDENT_KEY_SECRET, _ENTITLEMENT_PREFIX, respondent_key)


def entitlements(survey_id, user) -> list[str]:
    """Candidate entitlements of ``user`` (every current/previous secret combination)."""
    return [
        _mac(s, _ENTITLEMENT_PREFIX, rk)
        for rk in respondent_keys(survey_id, user)
        for s in respondent_secrets()
    ]


def ensure_respondent_salt(user) -> str:
    """The account's respondent salt, created on first use. Safe under concurrency: only
    the first writer's value is kept."""
    from apps.accounts.models import User

    if user.respondent_salt:
        return user.respondent_salt
    User.objects.filter(pk=user.pk, respondent_salt="").update(
        respondent_salt=secrets.token_hex(32)
    )
    user.respondent_salt = User.objects.values_list("respondent_salt", flat=True).get(pk=user.pk)
    return user.respondent_salt


def respondent_keys(survey_id, user) -> list[str]:
    """Candidate respondent keys of ``user`` for the survey (empty without a salt)."""
    salt = getattr(user, "respondent_salt", "")
    if not salt:
        return []
    return [_mac(s, _RESPONDENT_PREFIX, str(survey_id), salt) for s in respondent_secrets()]


def idempotency_hash(survey_id, client_key: str) -> str:
    return _mac(
        settings.UNIVOX_RESPONDENT_KEY_SECRET, _IDEMPOTENCY_PREFIX, str(survey_id), client_key
    )
