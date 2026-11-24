"""Brevo transactional email over HTTPS (Phase 7, D-046).

Render Free blocks outbound SMTP (ports 25, 465, 587), so production sends through Brevo's
HTTPS API (POST https://api.brevo.com/v3/smtp/email). Standard library only. The API key
comes from the environment (``BREVO_API_KEY``) and is sent only in the ``api-key`` header.

Safety: bounded timeout (``EMAIL_TIMEOUT``), HTTPS-only endpoint, redirects are never
followed (the key must not travel to another host), and no message data is ever put in an
exception or log line: failures raise ``BrevoDeliveryError`` carrying only a status code.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class BrevoDeliveryError(Exception):
    """Delivery failed. ``status`` is the HTTP status (0 = network error or timeout)."""

    def __init__(self, status: int = 0):
        super().__init__(f"brevo delivery failed (status {status})")
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class BrevoEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = settings.BREVO_API_KEY
        self.url = settings.BREVO_API_URL
        self.timeout = settings.EMAIL_TIMEOUT

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._send(message)
                sent += 1
            except BrevoDeliveryError:
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, message) -> None:
        if not self.api_key or not self.url.startswith("https://"):
            raise BrevoDeliveryError(0)
        name, address = parseaddr(message.from_email or settings.DEFAULT_FROM_EMAIL)
        sender = {"email": address}
        if name:
            sender["name"] = name
        payload = {
            "sender": sender,
            "to": [{"email": recipient} for recipient in message.to],
            "subject": message.subject,
            "textContent": message.body,
        }
        request = urllib.request.Request(  # noqa: S310  (https-only, checked above)
            self.url,
            data=json.dumps(payload).encode(),
            method="POST",
            headers={
                "api-key": self.api_key,
                "content-type": "application/json",
                "accept": "application/json",
            },
        )
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=self.timeout) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            raise BrevoDeliveryError(exc.code) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise BrevoDeliveryError(0) from None
        if status not in (200, 201, 202):
            raise BrevoDeliveryError(status)
