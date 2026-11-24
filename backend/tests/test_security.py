"""M1.8 security hardening: request-size cap and production secret validation."""

import os
import secrets
import subprocess
import sys

import pytest
from django.test import override_settings

pytestmark = pytest.mark.django_db


def test_oversized_request_rejected_before_parsing(admin_user):
    from django.test import Client

    big = Client()
    big.force_login(admin_user)
    response = big.post(
        "/api/v1/admin/memberships/import/",
        data=b"x" * (3 * 1024 * 1024),  # above the ~2 MiB default
        content_type="application/octet-stream",
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


@override_settings(UNIVOX_MAX_REQUEST_BYTES=1024)
def test_request_size_limit_is_configurable(admin_user):
    from django.test import Client

    client = Client()  # middleware is loaded on this client's first request
    client.force_login(admin_user)
    assert (
        client.post("/api/v1/auth/logout", data=b"x" * 2048, content_type="text/plain").status_code
        == 413
    )
    assert client.get("/api/v1/health/live").status_code == 200


def _import_prod(**overrides) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_ALLOWED_HOSTS": "api.example.invalid",
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
        "UNIVOX_OTP_HASH_KEY": secrets.token_urlsafe(48),
        "UNIVOX_PARTICIPATION_GUARD_KEY": secrets.token_urlsafe(48),
        "UNIVOX_RESPONDENT_KEY_SECRET": secrets.token_urlsafe(48),
        **overrides,
    }
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_prod_settings_accept_strong_distinct_keys():
    result = _import_prod()
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"DJANGO_SECRET_KEY": "dev-insecure-secret-key-change-me"},
        {"DJANGO_SECRET_KEY": "short"},
        {"UNIVOX_OTP_HASH_KEY": "dev-insecure-otp-key-change-me"},
        {"UNIVOX_PARTICIPATION_GUARD_KEY": "change-me"},
        {"UNIVOX_RESPONDENT_KEY_SECRET": "dev-insecure-respondent-key-change-me"},
        {
            "UNIVOX_PARTICIPATION_GUARD_KEY": "same-key-" + "y" * 60,
            "UNIVOX_RESPONDENT_KEY_SECRET": "same-key-" + "y" * 60,
        },
        {
            "UNIVOX_OTP_HASH_KEY": "same-key-" + "x" * 60,
            "UNIVOX_PARTICIPATION_GUARD_KEY": "same-key-" + "x" * 60,
        },
        {"DJANGO_ALLOWED_HOSTS": ""},
        {"DJANGO_ALLOWED_HOSTS": "*"},
    ],
)
def test_prod_settings_refuse_weak_configuration(overrides):
    result = _import_prod(**overrides)
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


def test_production_cookies_are_secure():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import django; django.setup(); from django.conf import settings as s; "
            "print(s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_SSL_REDIRECT, "
            "s.SECURE_HSTS_SECONDS > 0, s.DEBUG)",
        ],
        env={
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "DJANGO_ALLOWED_HOSTS": "api.example.invalid",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
            "UNIVOX_OTP_HASH_KEY": secrets.token_urlsafe(48),
            "UNIVOX_PARTICIPATION_GUARD_KEY": secrets.token_urlsafe(48),
            "UNIVOX_RESPONDENT_KEY_SECRET": secrets.token_urlsafe(48),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.stdout.split() == ["True", "True", "True", "True", "False"], result.stderr
