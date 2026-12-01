"""Consistent error contract for every API error.

{"error": {"code": "validation_error", "message": "...", "details": {...}}}
"""

import logging

from django.conf import settings
from django.db import InterfaceError, OperationalError
from django.db.models import ProtectedError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

logger = logging.getLogger(__name__)


class ConflictError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of the resource."
    default_code = "conflict"


class BusinessRuleError(exceptions.APIException):
    """A well-formed request that a domain rule forbids (e.g. self-approval)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "The request violates a business rule."
    default_code = "business_rule_violation"

    def __init__(self, detail=None, code=None, *, error_details=None):
        super().__init__(detail, code)
        # Structured context rendered as error.details (e.g. a list of readiness issues).
        self.error_details = error_details


_DEFAULT_CODES = {
    400: "bad_request",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "throttled",
}


def error_body(code: str, message: str, details=None) -> dict:
    body = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return body


def api_exception_handler(exc, context):
    if isinstance(exc, ProtectedError):
        exc = ConflictError("The resource is still referenced by other records.")
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()

    if isinstance(exc, (OperationalError, InterfaceError)):
        # The database could not be reached or dropped the connection (e.g. Neon still waking
        # from scale-to-zero, D-053). That is temporary, not an application failure, so say so:
        # clients retry safe reads and never replay writes automatically.
        logger.warning("Database unavailable: %s", type(exc).__name__)
        set_rollback()
        response = Response(
            error_body(
                "database_unavailable",
                "UniVox is starting up or briefly unavailable. Please try again in a moment.",
            ),
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        response["Retry-After"] = "5"
        return response

    response = exception_handler(exc, context)
    if response is None:
        if settings.DEBUG:
            return None  # let Django render the debug page in development
        logger.exception("Unhandled API error", exc_info=exc)
        return Response(
            error_body("server_error", "An unexpected error occurred."),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, exceptions.ValidationError):
        code, message, details = "validation_error", "The request is invalid.", exc.detail
        if isinstance(details, list):
            details = {"non_field_errors": details}
    else:
        detail = getattr(exc, "detail", "")
        code = getattr(detail, "code", None) or _DEFAULT_CODES.get(response.status_code, "error")
        if code in {"error", "invalid"}:
            code = _DEFAULT_CODES.get(response.status_code, code)
        message, details = str(detail), getattr(exc, "error_details", None)
        if isinstance(exc, exceptions.Throttled) and exc.wait is not None:
            details = {"retry_after_seconds": int(exc.wait)}
    response.data = error_body(code, message, details)
    return response
