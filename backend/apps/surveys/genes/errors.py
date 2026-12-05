"""GENES failures: stable machine-readable codes, never provider text."""

from __future__ import annotations

from rest_framework import exceptions, status

UNCONFIGURED = "GENES is not configured on this server. You can still create a survey manually."
MISCONFIGURED = "GENES is not configured correctly on this server. Create the survey manually."
INVALID = "GENES returned a draft that could not be used. Try generating again."
PROVIDER = "The AI service is having trouble right now. Try again later or create manually."
TIMEOUT = "GENES took too long to answer. Try again, or use fewer questions."
QUOTA = "The free GENES quota is used up for now. Try again later or create manually."
TOO_LARGE = (
    "This request is larger than the free AI allowance permits. "
    "Try fewer questions or a shorter description."
)
MODEL = "The configured AI model is not available. Ask an administrator to check it."
REFUSED = (
    "GENES declined to draft a survey for this description. "
    "Revise the description, or create the survey manually."
)

# Failures that reached (or tried to reach) a provider and may have consumed quota.
COSTLY_CODES = frozenset(
    {"genes_invalid_output", "genes_timeout", "genes_provider_error", "genes_refused"}
)


class GenesError(exceptions.APIException):
    """A generation failure.

    ``block_seconds``: how long the provider that raised it should not be called.
    ``transient``: an outage-like fault; several in a row start a short provider cooldown.
    ``retryable``: worth one more call to the same provider when there is no other to try.
    """

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        *,
        retry_after: int | None = None,
        block_seconds: int | None = None,
        transient: bool = False,
        retryable: bool = False,
    ):
        super().__init__(message, code)
        self.status_code = http_status
        self.block_seconds = block_seconds
        self.transient = transient
        self.retryable = retryable
        self.set_retry_after(retry_after)

    @property
    def code(self) -> str:
        return self.get_codes()

    def set_retry_after(self, seconds: int | None) -> None:
        """Adds ``Retry-After`` (DRF reads ``wait``) and ``details.retry_after_seconds``."""
        self.wait = seconds
        self.error_details = {"retry_after_seconds": seconds} if seconds else None


def unconfigured() -> GenesError:
    return GenesError("genes_unavailable", UNCONFIGURED, status.HTTP_503_SERVICE_UNAVAILABLE)


def misconfigured(**kwargs) -> GenesError:
    return GenesError(
        "genes_unavailable", MISCONFIGURED, status.HTTP_503_SERVICE_UNAVAILABLE, **kwargs
    )


def invalid_output() -> GenesError:
    return GenesError("genes_invalid_output", INVALID, status.HTTP_502_BAD_GATEWAY)


def provider_fault(**kwargs) -> GenesError:
    return GenesError("genes_provider_error", PROVIDER, status.HTTP_502_BAD_GATEWAY, **kwargs)


def timed_out() -> GenesError:
    return GenesError("genes_timeout", TIMEOUT, status.HTTP_504_GATEWAY_TIMEOUT, transient=True)


def refused() -> GenesError:
    """A provider safety refusal: final, never retried on another provider."""
    return GenesError("genes_refused", REFUSED, status.HTTP_422_UNPROCESSABLE_ENTITY)
