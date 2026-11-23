"""Participation guard identifier (D-012).

A keyed HMAC-SHA256 of the normalized institutional email under a dedicated server key
(UNIVOX_PARTICIPATION_GUARD_KEY, separate from SECRET_KEY). It is:

- stable: the same member gets the same guard after withdrawing and re-registering, so
  Phase 3 can refuse a second participation in the same survey;
- non-reversible without the key: a plain hash of a guessed email does not match, so a
  database leak alone does not reveal who participated.

Rotating the key breaks matching with every guard stored before the rotation. Treat the
key as long-lived, and keep it in the host secret store.

The guard must never be stored next to answers. Phase 3 keeps a separate, unlinkable
respondent key for answers; creators can never join the two.
"""

import hashlib
import hmac

from django.conf import settings

from apps.accounts.emails import normalize_email

_DOMAIN_SEPARATOR = b"univox:participation-guard:v1:"


def participation_guard(email: str) -> str:
    key = settings.UNIVOX_PARTICIPATION_GUARD_KEY.encode()
    message = _DOMAIN_SEPARATOR + normalize_email(email).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()
