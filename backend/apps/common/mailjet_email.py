"""Mailjet transactional email over HTTPS (Phase 7, D-046).

Render Free blocks outbound SMTP (ports 25, 465, 587), so production sends through the
Mailjet Send API v3.1 (POST https://api.mailjet.com/v3.1/send). Standard library only. The
credentials come from the environment (``MAILJET_API_KEY`` / ``MAILJET_SECRET_KEY``) and are
sent only in the HTTP Basic ``Authorization`` header.

Safety: bounded timeout (``EMAIL_TIMEOUT``), HTTPS-only endpoint, redirects are never
followed (the credentials must not travel to another host), and no message data is ever put
in an exception or log line: failures raise ``MailjetDeliveryError`` carrying only a status.
Both the HTTP status and Mailjet's per-message ``Status`` are validated.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class MailjetDeliveryError(Exception):
    """Delivery failed. ``status`` is the HTTP status (0 = network/response error)."""

    def __init__(self, status: int = 0):
        super().__init__(f"mailjet delivery failed (status {status})")
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class MailjetEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = settings.MAILJET_API_KEY
        self.secret_key = settings.MAILJET_SECRET_KEY
        self.url = settings.MAILJET_API_URL
        self.timeout = settings.EMAIL_TIMEOUT

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._send(message)
                sent += 1
            except MailjetDeliveryError:
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, message) -> None:
        if not self.api_key or not self.secret_key or not self.url.startswith("https://"):
            raise MailjetDeliveryError(0)
        name, address = parseaddr(message.from_email or settings.DEFAULT_FROM_EMAIL)
        sender = {"Email": address}
        if name:
            sender["Name"] = name
        payload = {
            "Messages": [
                {
                    "From": sender,
                    "To": [{"Email": recipient} for recipient in message.to],
                    "Subject": message.subject,
                    "TextPart": message.body,
                }
            ]
        }
        token = base64.b64encode(f"{self.api_key}:{self.secret_key}".encode()).decode()
        request = urllib.request.Request(  # noqa: S310  (https-only, checked above)
            self.url,
            data=json.dumps(payload).encode(),
            method="POST",
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=self.timeout) as response:
                status = response.status
                body = response.read()
        except urllib.error.HTTPError as exc:
            raise MailjetDeliveryError(exc.code) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise MailjetDeliveryError(0) from None
        if status != 200:
            raise MailjetDeliveryError(status)
        try:
            results = json.loads(body)["Messages"]
            ok = bool(results) and all(m.get("Status") == "success" for m in results)
        except (ValueError, KeyError, TypeError, AttributeError):
            ok = False
        if not ok:
            raise MailjetDeliveryError(status)
