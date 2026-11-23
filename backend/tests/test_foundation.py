"""M1.1: health checks, error contract, deny-by-default, OpenAPI and security settings."""

from unittest import mock

import pytest
from django.conf import settings
from django.db.utils import OperationalError
from django.urls import path
from rest_framework.test import APIClient
from rest_framework.views import APIView

pytestmark = pytest.mark.django_db


def test_liveness_ok(api_client):
    response = api_client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]


def test_readiness_ok_with_database(api_client):
    response = api_client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["database"] == "up"


def test_readiness_503_when_database_down(api_client):
    with mock.patch("apps.common.views.connection.cursor", side_effect=OperationalError("down")):
        response = api_client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_request_id_is_echoed_when_well_formed(api_client):
    response = api_client.get("/api/v1/health/live", HTTP_X_REQUEST_ID="abc12345-request")
    assert response["X-Request-ID"] == "abc12345-request"
    response = api_client.get("/api/v1/health/live", HTTP_X_REQUEST_ID="bad id <script>")
    assert response["X-Request-ID"] != "bad id <script>"


def test_unknown_url_returns_json_404(api_client):
    response = api_client.get("/api/v1/does-not-exist/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_method_not_allowed_uses_error_contract(api_client):
    response = api_client.post("/api/v1/health/live")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


class _ForgotPermissions(APIView):
    def get(self, request):  # pragma: no cover - must never run
        raise AssertionError("deny-by-default failed")


urlpatterns = [path("forgot/", _ForgotPermissions.as_view())]


@pytest.mark.urls(__name__)
def test_view_without_permissions_is_denied_by_default():
    response = APIClient().get("/forgot/")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_openapi_schema_generates(api_client):
    response = api_client.get("/api/v1/schema/", HTTP_ACCEPT="application/vnd.oai.openapi+json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "UniVox API"


def test_openapi_docs_ui_served(api_client):
    response = api_client.get("/api/v1/schema/docs/")
    assert response.status_code == 200


def test_security_baseline():
    assert settings.DEBUG is False
    assert "*" not in settings.ALLOWED_HOSTS
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False) is False
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "apps.common.permissions.DenyAll"
    ]


def test_cors_allows_only_listed_origin(api_client):
    allowed = settings.CORS_ALLOWED_ORIGINS[0]
    ok = api_client.get("/api/v1/health/live", HTTP_ORIGIN=allowed)
    assert ok["Access-Control-Allow-Origin"] == allowed
    bad = api_client.get("/api/v1/health/live", HTTP_ORIGIN="https://evil.example")
    assert "Access-Control-Allow-Origin" not in bad
