"""The provider interface, one HTTP attempt, and sanitised provider diagnostics."""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings
from rest_framework import status

from . import content, errors

logger = logging.getLogger(__name__)

MAX_RESPONSE_BYTES = 256 * 1024
CONFIG_BLOCK_SECONDS = 300  # a rejected key or setting will not fix itself in seconds
MAX_BLOCK_SECONDS = 3600
_USER_AGENT = "UniVox-GENES/1.0"  # generic: some provider edges reject urllib's default
_SENSITIVE = re.compile(r"https?://\S+|\S+@\S+|\S*\d{6,}\S*|[A-Za-z0-9_.\-]{24,}")


def setting(name: str) -> str:
    """A text setting as pasted into a host dashboard: stray spaces and quotes removed."""
    return str(settings.UNIVOX_GENES.get(name) or "").strip().strip("\"'").strip()


def token(value) -> str:
    """A short machine identifier from a provider error body, or nothing."""
    ok = isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{3,60}", value)
    return value if ok else ""


def safe_message(value) -> str:
    """One short printable line without any key, link, address, number or token."""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())  # a single line cannot forge further log entries
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        if setting(name):
            text = text.replace(setting(name), "[redacted]")
    text = _SENSITIVE.sub("[redacted]", text)
    return "".join(c for c in text if c.isprintable())[:200]


@dataclass(frozen=True)
class ProviderError:
    """What is kept of a provider's error body: identifiers, the retry delay and, for
    permission and precondition failures only, a sanitised copy of its message. Other
    messages, notably invalid-request ones, can quote the request and are never kept."""

    status: str = ""
    reason: str = ""
    retry_seconds: int | None = None
    message: str = ""


class Provider:
    name = ""
    key_setting = ""
    model_setting = ""
    model_pattern = r"[A-Za-z0-9._-]+"
    # Cooldown after a quota rejection: without a provider delay, and the shortest.
    quota_default_seconds = CONFIG_BLOCK_SECONDS
    quota_min_seconds = 60

    # --- Configuration -------------------------------------------------------------------

    def api_key(self) -> str:
        return setting(self.key_setting)

    def model(self) -> str:
        return setting(self.model_setting)

    def configuration_problem(self) -> str:
        """Why a provider with a key cannot be called; names settings, never values."""
        key = self.api_key()
        if not re.fullmatch(r"[!-~]+", key) or key.startswith("<"):
            return f"{self.key_setting} is a placeholder or contains spaces or non-ASCII characters"
        if not re.fullmatch(self.model_pattern, self.model()):
            return f"{self.model_setting} is not a model identifier"
        return ""

    def fingerprint_parts(self) -> tuple[str, ...]:
        return (self.api_key(), self.model())

    def fingerprint(self) -> str:
        """Changes with the credential or model, so a corrected deployment is never held back."""
        parts = "\n".join(self.fingerprint_parts())
        return hashlib.sha256(parts.encode()).hexdigest()[:16]

    # --- Provider specifics --------------------------------------------------------------

    def build_request(self, req: content.GenerationRequest) -> tuple[str, dict, dict]:
        """``(url, headers, payload)``. The key goes in a header, never in the URL."""
        raise NotImplementedError

    def extract_text(self, data: dict) -> str:
        """The draft's JSON text. ``ValueError`` if incomplete; ``genes_refused`` if refused."""
        raise NotImplementedError

    def parse_error(self, exc: urllib.error.HTTPError) -> ProviderError:
        raise NotImplementedError

    def is_unexplained_bad_request(self, code: int, error: ProviderError) -> bool:
        raise NotImplementedError

    def is_rejected_generation(self, code: int, error: ProviderError) -> bool:
        """An HTTP error that really means "the model's output was unusable"."""
        return code == 422

    # --- One attempt ---------------------------------------------------------------------

    def generate(self, req: content.GenerationRequest, timeout: float) -> dict:
        url, headers, payload = self.build_request(req)
        data = self._post(url, headers, payload, timeout)
        try:
            text = self.extract_text(data)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise content.rejected_output(exc) from None
        return content.parse_draft(text, req)

    def _post(self, url: str, headers: dict, payload: dict, timeout: float) -> dict:
        request = urllib.request.Request(  # noqa: S310 - fixed https hosts
            url,
            data=json.dumps(payload).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": _USER_AGENT, **headers},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise errors.invalid_output()
            return json.loads(raw)
        except urllib.error.HTTPError as exc:
            code = exc.code
            error = self.parse_error(exc)
            exc.close()
            raise self.map_http_error(code, error) from None
        except TimeoutError:
            raise self._timed_out() from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise self._timed_out() from None
            raise self._unreachable(exc.reason) from None
        except (OSError, http.client.HTTPException) as exc:  # dropped while reading
            raise self._unreachable(exc) from None
        except ValueError:  # undecodable provider JSON
            logger.warning("GENES provider response was not JSON provider=%s", self.name)
            raise errors.invalid_output() from None

    def _timed_out(self) -> errors.GenesError:
        logger.warning("GENES provider timed out provider=%s", self.name)
        return errors.timed_out()

    def _unreachable(self, cause) -> errors.GenesError:
        logger.warning(
            "GENES could not reach the provider (%s) provider=%s", type(cause).__name__, self.name
        )
        return errors.provider_fault(transient=True, retryable=True)

    def map_http_error(self, code: int, error: ProviderError) -> errors.GenesError:
        logger.warning(
            "GENES provider returned HTTP %s %s reason=%s model=%s provider=%s message=%s",
            code,
            error.status or "-",
            error.reason or "-",
            self.model(),
            self.name,
            error.message or "-",
        )
        unavailable = status.HTTP_503_SERVICE_UNAVAILABLE
        if code == 429:
            delay = error.retry_seconds or self.quota_default_seconds
            wait = min(max(delay, self.quota_min_seconds), MAX_BLOCK_SECONDS)
            return errors.GenesError(
                "genes_quota_exhausted", errors.QUOTA, unavailable, block_seconds=wait
            )
        if code == 413:  # this request alone exceeds the token allowance: no cooldown
            return errors.GenesError("genes_quota_exhausted", errors.TOO_LARGE, unavailable)
        if code == 404:
            return errors.GenesError(
                "genes_model_unavailable",
                errors.MODEL,
                unavailable,
                block_seconds=CONFIG_BLOCK_SECONDS,
            )
        if self.is_rejected_generation(code, error):
            return errors.invalid_output()
        if code in (400, 401, 403):
            # Invalid or restricted key, unmet account/region precondition or rejected request
            # shape: a configuration problem. An unexplained 400 is held back more briefly.
            brief = self.is_unexplained_bad_request(code, error)
            return errors.misconfigured(block_seconds=60 if brief else CONFIG_BLOCK_SECONDS)
        outage = code >= 500 or code in (408, 498)
        return errors.provider_fault(transient=outage, retryable=code in (500, 502, 503, 504))
