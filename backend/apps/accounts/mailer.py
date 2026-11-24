"""Outgoing account email. Delivery goes through Django's EMAIL_BACKEND, which is the
interface: file-based (mock) in development, in-memory in tests, a real provider before
production (D-020). Codes are never logged."""

import logging

from django.conf import settings
from django.core.mail import send_mail

from .models import OTPPurpose

logger = logging.getLogger("univox.mail")


def _send(subject: str, body: str, email: str) -> None:
    """Never raise: a provider outage must not turn the neutral 202 into a 500, which would
    also reveal whether an account exists. The user can request a new code after the
    cooldown. Only the exception class is logged (no address, no code)."""
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email])
    except Exception as exc:
        logger.error(
            "email delivery failed: %s status=%s", type(exc).__name__, getattr(exc, "status", "-")
        )


_SUBJECTS = {
    OTPPurpose.REGISTER: "Your UniVox verification code",
    OTPPurpose.RECOVER: "Your UniVox password reset code",
}


def send_otp_email(email: str, purpose: str, code: str) -> None:
    minutes = settings.UNIVOX_OTP["TTL_SECONDS"] // 60
    body = (
        f"Your UniVox code is {code}.\n\n"
        f"It expires in {minutes} minutes and can be used once. "
        "If you did not request it, ignore this email."
    )
    _send(_SUBJECTS[purpose], body, email)


def send_existing_account_notice(email: str) -> None:
    body = (
        "Someone tried to register a UniVox account with this address, but an account "
        "already exists. You can sign in, or reset your password if you forgot it. "
        "If this was not you, no action is needed."
    )
    _send("UniVox account already exists", body, email)
