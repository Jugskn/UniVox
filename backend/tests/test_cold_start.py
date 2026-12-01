"""D-053: a database that is unreachable or still waking is a temporary 503, never a 500 or 401."""

from pathlib import Path
from unittest import mock

import pytest
from django.conf import settings
from django.db.utils import InterfaceError, OperationalError
from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient
from rest_framework.views import APIView

pytestmark = pytest.mark.django_db


class _DatabaseDown(APIView):
    permission_classes = [AllowAny]
    error: Exception = OperationalError("connection to server at 10.0.0.1 failed: secret detail")

    def get(self, request):
        raise self.error


class _InterfaceDown(_DatabaseDown):
    error = InterfaceError("connection already closed")


class _Bug(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        raise RuntimeError("a real bug")


urlpatterns = [
    path("db-down/", _DatabaseDown.as_view()),
    path("interface-down/", _InterfaceDown.as_view()),
    path("bug/", _Bug.as_view()),
]


@pytest.mark.urls(__name__)
@pytest.mark.parametrize("url", ["/db-down/", "/interface-down/"])
def test_database_connection_errors_are_temporary_503(url):
    response = APIClient().get(url)
    assert response.status_code == 503
    assert response["Retry-After"] == "5"
    body = response.json()
    assert body["error"]["code"] == "database_unavailable"
    # No connection details (hosts, driver messages) leak to clients.
    assert "10.0.0.1" not in response.content.decode()
    assert "secret" not in response.content.decode()


@pytest.mark.urls(__name__)
def test_other_unhandled_errors_stay_server_error():
    response = APIClient(raise_request_exception=False).get("/bug/")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "server_error"


def test_session_lookup_failure_is_503_not_signed_out(client_for, participant):
    """/auth/me while the database wakes: the frontend must not read it as a logout (401)."""
    client = client_for(participant)
    with mock.patch(
        "django.contrib.sessions.backends.db.SessionStore.load",
        side_effect=OperationalError("waking"),
    ):
        response = client.get("/api/v1/auth/me")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"


def test_database_connect_timeout_is_bounded():
    assert settings.DATABASES["default"]["OPTIONS"]["connect_timeout"] > 0


def test_start_script_checks_before_migrating_and_retries():
    script = (Path(settings.BASE_DIR) / "scripts" / "start.sh").read_text(encoding="utf-8")
    check = script.index("migrate --check")
    full = script.index("python manage.py migrate --noinput")
    assert check < full, "the cheap check must run before the full migrate"
    assert "until " in script and 'attempt" -ge 4' in script, "bounded retries"
    assert script.rstrip().splitlines()[-1].startswith("exec daphne")
