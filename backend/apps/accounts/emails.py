"""Institutional email normalization and validation (D-005)."""

import re

from django.conf import settings
from django.core.exceptions import ValidationError

# ASCII only: rejects homoglyph domains (e.g. Cyrillic letters) and odd local parts.
_LOCAL_PART = re.compile(r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?$")


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def is_institutional_email(value: str) -> bool:
    email = normalize_email(value)
    if not email.isascii() or email.count("@") != 1:
        return False
    local, domain = email.split("@")
    # Exact domain match: subdomains, look-alikes and trailing dots are rejected.
    if domain != settings.UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN:
        return False
    return bool(_LOCAL_PART.match(local)) and ".." not in local


def validate_institutional_email(value: str) -> None:
    if not is_institutional_email(value):
        raise ValidationError(
            "Use your institutional email address (@%(domain)s).",
            code="invalid_institutional_email",
            params={"domain": settings.UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN},
        )
