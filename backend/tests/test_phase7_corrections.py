"""Phase 7 correction: Brevo HTTPS email, trusted-proxy client IP, release marker. All mocked."""

import json
import urllib.error

import pytest
from django.core.mail import EmailMessage
from django.test import RequestFactory

from apps.common import brevo_email
from apps.common.brevo_email import BrevoDeliveryError, BrevoEmailBackend
from apps.common.middleware import TrustedProxyClientIPMiddleware

SECRET = "s" * 40


class FakeResponse:
    def __init__(self, status=201):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, result):
        self.result, self.calls = result, []

    def open(self, request, timeout=None):
        self.calls.append((request, timeout))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def brevo(settings, monkeypatch):
    settings.BREVO_API_KEY = "key-" + "k" * 30
    settings.BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
    settings.EMAIL_TIMEOUT = 7

    def install(result):
        opener = FakeOpener(result)
        monkeypatch.setattr(brevo_email.urllib.request, "build_opener", lambda *a: opener)
        return opener

    return install


def _msg():
    return EmailMessage(
        "Code", "Your code is 123456", "UniVox <sender@example.org>", ["a@cmu.edu.ph"]
    )


def test_brevo_request_shape_and_timeout(brevo, settings):
    opener = brevo(FakeResponse(201))
    assert BrevoEmailBackend().send_messages([_msg()]) == 1
    request, timeout = opener.calls[0]
    assert request.full_url == "https://api.brevo.com/v3/smtp/email"
    assert timeout == 7
    assert request.get_header("Api-key") == settings.BREVO_API_KEY
    body = json.loads(request.data)
    assert body["sender"] == {"email": "sender@example.org", "name": "UniVox"}
    assert body["to"] == [{"email": "a@cmu.edu.ph"}]
    assert body["textContent"] == "Your code is 123456"


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.HTTPError("https://x", 401, "no", {}, None),
        urllib.error.URLError("dns"),
        TimeoutError(),
        FakeResponse(500),
    ],
)
def test_brevo_failures_raise_data_free_error(brevo, failure):
    brevo(failure)
    with pytest.raises(BrevoDeliveryError) as info:
        BrevoEmailBackend().send_messages([_msg()])
    text = str(info.value)
    assert "123456" not in text and "cmu.edu.ph" not in text and "key-" not in text


def test_brevo_refuses_http_endpoint_or_missing_key(brevo, settings):
    brevo(FakeResponse())
    settings.BREVO_API_URL = "http://api.brevo.com/v3/smtp/email"
    with pytest.raises(BrevoDeliveryError):
        BrevoEmailBackend().send_messages([_msg()])
    settings.BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
    settings.BREVO_API_KEY = ""
    with pytest.raises(BrevoDeliveryError):
        BrevoEmailBackend().send_messages([_msg()])


@pytest.mark.django_db
def test_otp_flow_stays_neutral_when_brevo_fails(brevo, settings, caplog, api_client):
    settings.EMAIL_BACKEND = "apps.common.brevo_email.BrevoEmailBackend"
    brevo(urllib.error.URLError("down"))
    r = api_client.post("/api/v1/auth/register/request-otp", {"email": "new1@cmu.edu.ph"})
    assert r.status_code == 202
    assert "new1@cmu.edu.ph" not in caplog.text and "key-" not in caplog.text
    assert "BrevoDeliveryError" in caplog.text


def _mw(settings, **meta):
    settings.UNIVOX_PROXY_SECRET = SECRET
    seen = {}

    def view(request):
        seen.update(request.META)

    TrustedProxyClientIPMiddleware(view)(RequestFactory().get("/", **meta))
    return seen


def test_proxy_secret_lets_the_proxy_name_the_client(settings):
    seen = _mw(
        settings,
        HTTP_X_UNIVOX_PROXY_SECRET=SECRET,
        HTTP_X_UNIVOX_CLIENT_IP="203.0.113.9",
        HTTP_X_FORWARDED_FOR="6.6.6.6, 10.0.0.1",
    )
    assert seen["HTTP_X_FORWARDED_FOR"] == "203.0.113.9"
    assert "HTTP_X_UNIVOX_PROXY_SECRET" not in seen


@pytest.mark.parametrize("secret", ["", "wrong" * 8])
def test_direct_requests_cannot_spoof_their_ip(settings, secret):
    seen = _mw(
        settings,
        HTTP_X_UNIVOX_PROXY_SECRET=secret,
        HTTP_X_UNIVOX_CLIENT_IP="1.2.3.4",
        HTTP_X_FORWARDED_FOR="6.6.6.6, 198.51.100.7",
    )
    assert seen["HTTP_X_FORWARDED_FOR"] == "198.51.100.7"  # the address the proxy appended


def test_invalid_claimed_ip_falls_back_to_appended_address(settings):
    seen = _mw(
        settings,
        HTTP_X_UNIVOX_PROXY_SECRET=SECRET,
        HTTP_X_UNIVOX_CLIENT_IP="not-an-ip",
        HTTP_X_FORWARDED_FOR="198.51.100.7",
    )
    assert seen["HTTP_X_FORWARDED_FOR"] == "198.51.100.7"


def test_rotating_spoofed_forwarded_for_keeps_one_identity(settings):
    settings.UNIVOX_PROXY_SECRET = SECRET
    out = []
    for i in range(10):
        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=f"9.9.9.{i}, 198.51.100.7")
        TrustedProxyClientIPMiddleware(lambda r: out.append(r.META["HTTP_X_FORWARDED_FOR"]))(req)
    assert set(out) == {"198.51.100.7"}


def test_deploy_checks(settings):
    from apps.common.checks import production_email_configured, trusted_proxy_secret_configured

    assert [m.id for m in production_email_configured()] == ["univox.W004"]
    settings.EMAIL_BACKEND = "apps.common.brevo_email.BrevoEmailBackend"
    settings.BREVO_API_KEY = ""
    assert [m.id for m in production_email_configured()] == ["univox.W005"]
    settings.BREVO_API_KEY = "k" * 30
    assert production_email_configured() == []
    settings.UNIVOX_PROXY_SECRET = ""
    assert [m.id for m in trusted_proxy_secret_configured()] == ["univox.W006"]
    settings.UNIVOX_PROXY_SECRET = SECRET
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    assert trusted_proxy_secret_configured() == []


def test_liveness_reports_release_only_when_known(api_client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")
    assert api_client.get("/api/v1/health/live").json() == {"status": "ok", "release": "abc123"}
    monkeypatch.delenv("RENDER_GIT_COMMIT")
    assert api_client.get("/api/v1/health/live").json() == {"status": "ok"}


def test_liveness_answers_for_any_host_but_other_paths_keep_host_checks(client, settings):
    settings.ALLOWED_HOSTS = ["api.example.test"]
    ok = client.get("/api/v1/health/live", HTTP_HOST="localhost:10000")
    assert ok.status_code == 200 and ok.json()["status"] == "ok"
    assert client.get("/api/v1/health/ready", HTTP_HOST="localhost:10000").status_code == 400
    assert client.post("/api/v1/health/live", HTTP_HOST="localhost:10000").status_code == 400
