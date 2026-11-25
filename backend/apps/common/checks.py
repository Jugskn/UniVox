"""Deploy-time checks for Phase 7 production wiring (Warnings: CI fails on them)."""

from django.conf import settings
from django.core.checks import Tags, Warning, register

MAILJET = "apps.common.mailjet_email.MailjetEmailBackend"


@register(Tags.security, deploy=True)
def production_email_configured(app_configs=None, **kwargs):
    if settings.EMAIL_BACKEND != MAILJET:
        return [
            Warning(
                "EMAIL_BACKEND is not the Mailjet API backend: OTP emails would not be delivered.",
                hint=f"Set EMAIL_BACKEND={MAILJET} (Render Free blocks SMTP; D-046).",
                id="univox.W004",
            )
        ]
    if (
        not settings.MAILJET_API_KEY
        or not settings.MAILJET_SECRET_KEY
        or not settings.MAILJET_API_URL.startswith("https://")
    ):
        return [
            Warning(
                "MAILJET_API_KEY/MAILJET_SECRET_KEY is missing or MAILJET_API_URL is not HTTPS.",
                id="univox.W005",
            )
        ]
    return []


@register(Tags.security, deploy=True)
def trusted_proxy_secret_configured(app_configs=None, **kwargs):
    if len(settings.UNIVOX_PROXY_SECRET) < 32 or settings.REST_FRAMEWORK.get("NUM_PROXIES") != 1:
        return [
            Warning(
                "Client-IP trust is not locked down: IP throttles could be bypassed by "
                "spoofing X-Forwarded-For.",
                hint="Set UNIVOX_PROXY_SECRET (32+ chars, same as the Pages PROXY_SECRET) "
                "and UNIVOX_NUM_PROXIES=1 (D-043).",
                id="univox.W006",
            )
        ]
    return []
