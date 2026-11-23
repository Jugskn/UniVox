"""OTP issue, verification and ticket redemption.

Security properties (D-005, M1.2):
- 6-digit codes from ``secrets``; only an HMAC-SHA256 (server key) of the code is stored.
- Purpose-scoped (REGISTER / RECOVER), expiring, single use; a new code invalidates the
  previous one.
- At most MAX_ATTEMPTS guesses per code, then the code is locked.
- Resend cooldown and an hourly send cap per email+purpose. Over-limit requests are
  dropped silently so responses never reveal whether an account exists.
- Per-email serialization with a PostgreSQL advisory lock defeats concurrent races.
- Constant-time comparison.
"""

from __future__ import annotations

import enum
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from .models import EmailOTP


def _cfg(key: str) -> int:
    return settings.UNIVOX_OTP[key]


def _hash_code(email: str, purpose: str, code: str) -> str:
    message = f"{purpose}:{email}:{code}".encode()
    return hmac.new(settings.UNIVOX_OTP_HASH_KEY.encode(), message, hashlib.sha256).hexdigest()


def _hash_ticket(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


def _lock_email(email: str, purpose: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"otp:{purpose}:{email}"])


def _active_otps(email: str, purpose: str):
    return EmailOTP.objects.filter(
        email=email, purpose=purpose, verified_at__isnull=True, invalidated_at__isnull=True
    )


def issue_code(email: str, purpose: str) -> str | None:
    """Create a code for email+purpose. Returns the plain code to send, or None if limits
    block a send. The caller sends the email after the transaction commits."""
    now = timezone.now()
    with transaction.atomic():
        _lock_email(email, purpose)
        recent = EmailOTP.objects.filter(
            email=email, purpose=purpose, created_at__gte=now - timedelta(hours=1)
        )
        if recent.count() >= _cfg("MAX_SENDS_PER_HOUR"):
            return None
        cooldown_start = now - timedelta(seconds=_cfg("RESEND_COOLDOWN_SECONDS"))
        if recent.filter(created_at__gt=cooldown_start).exists():
            return None
        _active_otps(email, purpose).update(invalidated_at=now)
        code = f"{secrets.randbelow(10 ** _cfg('LENGTH')):0{_cfg('LENGTH')}d}"
        EmailOTP.objects.create(
            email=email,
            purpose=purpose,
            code_hash=_hash_code(email, purpose, code),
            created_at=now,
            expires_at=now + timedelta(seconds=_cfg("TTL_SECONDS")),
        )
    return code


class VerifyOutcome(enum.Enum):
    OK = "ok"
    INVALID = "invalid"  # no usable code, or a wrong guess
    LOCKED = "locked"  # this guess exhausted the attempts


@dataclass
class VerifyResult:
    outcome: VerifyOutcome
    ticket: str | None = None


def verify_code(email: str, purpose: str, code: str) -> VerifyResult:
    """Check a code. Failed attempts are committed (the transaction never raises)."""
    now = timezone.now()
    with transaction.atomic():
        otp = (
            _active_otps(email, purpose)
            .filter(expires_at__gt=now)
            .select_for_update()
            .order_by("-created_at")
            .first()
        )
        if otp is None:
            return VerifyResult(VerifyOutcome.INVALID)
        if otp.attempts >= _cfg("MAX_ATTEMPTS"):
            otp.invalidated_at = now
            otp.save(update_fields=["invalidated_at"])
            return VerifyResult(VerifyOutcome.INVALID)

        otp.attempts += 1
        expected = otp.code_hash
        supplied = _hash_code(email, purpose, (code or "").strip())
        if not hmac.compare_digest(expected, supplied):
            locked = otp.attempts >= _cfg("MAX_ATTEMPTS")
            if locked:
                otp.invalidated_at = now
            otp.save(update_fields=["attempts", "invalidated_at"])
            return VerifyResult(VerifyOutcome.LOCKED if locked else VerifyOutcome.INVALID)

        ticket = secrets.token_urlsafe(32)
        otp.verified_at = now
        otp.ticket_hash = _hash_ticket(ticket)
        otp.ticket_expires_at = now + timedelta(seconds=_cfg("TICKET_TTL_SECONDS"))
        otp.save(update_fields=["attempts", "verified_at", "ticket_hash", "ticket_expires_at"])
    return VerifyResult(VerifyOutcome.OK, ticket)


def redeem_ticket(ticket: str, purpose: str) -> str | None:
    """Consume a ticket inside the caller's transaction. Returns the verified email."""
    if not ticket:
        return None
    otp = (
        EmailOTP.objects.select_for_update()
        .filter(
            ticket_hash=_hash_ticket(ticket),
            purpose=purpose,
            ticket_used_at__isnull=True,
            ticket_expires_at__gt=timezone.now(),
        )
        .first()
    )
    if otp is None:
        return None
    otp.ticket_used_at = timezone.now()
    otp.save(update_fields=["ticket_used_at"])
    return otp.email


def peek_ticket_email(ticket: str, purpose: str) -> str | None:
    """Email for a still-valid ticket, without consuming it (for password validation)."""
    if not ticket:
        return None
    otp = EmailOTP.objects.filter(
        ticket_hash=_hash_ticket(ticket),
        purpose=purpose,
        ticket_used_at__isnull=True,
        ticket_expires_at__gt=timezone.now(),
    ).first()
    return otp.email if otp else None


def invalidate_all(email: str, purpose: str | None = None) -> None:
    qs = EmailOTP.objects.filter(email=email, invalidated_at__isnull=True)
    if purpose:
        qs = qs.filter(purpose=purpose)
    qs.update(invalidated_at=timezone.now())
