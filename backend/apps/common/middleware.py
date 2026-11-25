import hmac
import ipaddress
import os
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


class LivenessProbeMiddleware:
    """Answer GET/HEAD /api/v1/health/live before host validation.

    Render's platform probe may send a Host such as `localhost:<port>`, which ALLOWED_HOSTS
    rightly rejects; a failed probe would fail every deploy. The answer is static (no
    database, no user data), so it is safe to serve for any Host. Everything else keeps the
    normal host checks.
    """

    PATH = "/api/v1/health/live"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == self.PATH and request.method in ("GET", "HEAD"):
            from django.http import JsonResponse

            body = {"status": "ok"}
            release = os.environ.get("RENDER_GIT_COMMIT", "")
            if release:
                body["release"] = release
            return JsonResponse(body)
        return self.get_response(request)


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


class TrustedProxyClientIPMiddleware:
    """Make the client IP used by throttles and audit events unspoofable (D-043).

    The Cloudflare Pages proxy sends ``X-Univox-Proxy-Secret`` and ``X-Univox-Client-IP``
    (from ``CF-Connecting-IP``). Only a request carrying the right secret may name its client
    IP; ``X-Forwarded-For`` is then replaced by exactly that one address. Any other request
    (for instance one sent straight to the onrender.com host) gets ``X-Forwarded-For`` reduced
    to its LAST entry, the address Render's proxy appended itself, which a client cannot forge.
    With one entry left, ``UNIVOX_NUM_PROXIES=1`` selects it. Inactive without a secret.
    """

    SECRET_META = "HTTP_X_UNIVOX_PROXY_SECRET"  # noqa: S105  (a header name, not a secret)
    IP_META = "HTTP_X_UNIVOX_CLIENT_IP"

    def __init__(self, get_response):
        from django.conf import settings

        self.get_response = get_response
        self.secret = settings.UNIVOX_PROXY_SECRET

    def __call__(self, request):
        if self.secret:
            meta = request.META
            supplied = meta.pop(self.SECRET_META, "")
            claimed = meta.pop(self.IP_META, "")
            ip = None
            if supplied and hmac.compare_digest(supplied.encode(), self.secret.encode()):
                try:
                    ip = str(ipaddress.ip_address(claimed.strip()))
                except ValueError:
                    ip = None
            if ip is None:
                forwarded = [p.strip() for p in meta.get("HTTP_X_FORWARDED_FOR", "").split(",")]
                forwarded = [p for p in forwarded if p]
                ip = forwarded[-1] if forwarded else meta.get("REMOTE_ADDR", "")
            meta["HTTP_X_FORWARDED_FOR"] = ip
        return self.get_response(request)
