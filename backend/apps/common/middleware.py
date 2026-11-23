import re
import uuid

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class RequestIdMiddleware:
    """Attach a request id (client-supplied if well formed) for logs and audit events."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = request.headers.get("X-Request-ID", "")
        request.request_id = supplied if _VALID_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        return response


class RequestSizeLimitMiddleware:
    """Reject request bodies above UNIVOX_MAX_REQUEST_BYTES before Django parses them.

    Django has no cap on multipart file uploads (it spools large files to disk), so without
    this an oversized CSV would be fully received before the import view could refuse it.
    A reverse proxy body limit is still recommended in production.
    """

    def __init__(self, get_response):
        from django.conf import settings

        self.get_response = get_response
        self.limit = settings.UNIVOX_MAX_REQUEST_BYTES

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > self.limit:
            from django.http import JsonResponse

            from .exceptions import error_body

            return JsonResponse(
                error_body("payload_too_large", f"The request body exceeds {self.limit} bytes."),
                status=413,
            )
        return self.get_response(request)
