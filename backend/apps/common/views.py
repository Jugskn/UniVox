import os

from django.db import connection
from django.http import JsonResponse
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import error_body

_health_schema = inline_serializer(
    "Health", {"status": serializers.CharField(), "release": serializers.CharField(required=False)}
)


class LivenessView(APIView):
    """The process is up. Never touches the database."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: _health_schema}, tags=["health"])
    def get(self, request):
        body = {"status": "ok"}
        release = os.environ.get("RENDER_GIT_COMMIT", "")
        if release:  # lets the deploy workflow confirm which commit is running
            body["release"] = release
        return Response(body)


class ReadinessView(APIView):
    """The process can serve traffic: the database answers a trivial query."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: _health_schema, 503: _health_schema}, tags=["health"])
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            return Response(
                {"status": "unavailable", "database": "down"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        # Redis (D-022) is not a hard dependency: without it the REST API still works
        # (throttles fall back to per-process memory; push notifications pause).
        return Response({"status": "ok", "database": "up", "redis": _redis_state()})


def _redis_state() -> str:
    from django.conf import settings
    from django.core.cache import cache

    from .resilient_cache import redis_breaker

    if not settings.REDIS_URL:
        return "not_configured"
    if redis_breaker.is_open():
        return "down"  # failed recently: answer at once (health checks have short timeouts)
    try:
        cache.set("health:ping", "1", 5)
        return "up" if cache.get("health:ping") == "1" else "down"
    except Exception as exc:
        redis_breaker.trip(exc, "Redis health check failed")
        return "down"


# --- JSON fallbacks for errors raised outside DRF views ---
def bad_request(request, exception=None):
    return JsonResponse(error_body("bad_request", "Bad request."), status=400)


def permission_denied(request, exception=None):
    return JsonResponse(error_body("permission_denied", "Permission denied."), status=403)


def not_found(request, exception=None):
    return JsonResponse(error_body("not_found", "Not found."), status=404)


def server_error(request):
    return JsonResponse(error_body("server_error", "An unexpected error occurred."), status=500)
