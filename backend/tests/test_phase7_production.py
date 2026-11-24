"""Phase 7: production-sensitive pieces (DB cover storage, maintenance trigger, mailer)."""

import pytest
from django.core import mail
from django.core.files.base import ContentFile

from apps.accounts import mailer
from apps.surveys.db_storage import DatabaseStorage
from apps.surveys.models import StoredFile

pytestmark = pytest.mark.django_db


def test_database_storage_roundtrip():
    storage = DatabaseStorage()
    assert storage.save("1/abc.png", ContentFile(b"\x89PNG data")) == "1/abc.png"
    assert storage.exists("1/abc.png")
    assert storage.size("1/abc.png") == 9
    assert storage.open("1/abc.png", "rb").read() == b"\x89PNG data"
    storage.delete("1/abc.png")
    assert not storage.exists("1/abc.png")
    assert StoredFile.objects.count() == 0
    with pytest.raises(FileNotFoundError):
        storage.open("1/abc.png", "rb")
    with pytest.raises(NotImplementedError):
        storage.url("1/abc.png")


def test_maintenance_endpoint_disabled_without_token(api_client, settings):
    settings.UNIVOX_MAINTENANCE_TOKEN = ""
    assert api_client.post("/api/v1/maintenance/run/").status_code == 404
    r = api_client.post("/api/v1/maintenance/run/", HTTP_AUTHORIZATION="Bearer ")
    assert r.status_code == 404


def test_maintenance_endpoint_rejects_wrong_token(api_client, settings):
    settings.UNIVOX_MAINTENANCE_TOKEN = "t" * 40
    r = api_client.post("/api/v1/maintenance/run/", HTTP_AUTHORIZATION="Bearer nope")
    assert r.status_code == 404
    assert api_client.get("/api/v1/maintenance/run/").status_code in (404, 405)


def test_maintenance_endpoint_runs_with_token(api_client, settings):
    settings.UNIVOX_MAINTENANCE_TOKEN = "t" * 40
    r = api_client.post("/api/v1/maintenance/run/", HTTP_AUTHORIZATION=f"Bearer {'t' * 40}")
    assert r.status_code == 200
    assert r.json()["lifecycle"] in ("SUCCEEDED", "succeeded", "SKIPPED", "skipped")


def test_mailer_swallows_provider_failure(settings, monkeypatch, caplog):
    def boom(*a, **k):
        raise OSError("smtp down")

    monkeypatch.setattr(mailer, "send_mail", boom)
    mailer.send_otp_email("a@cmu.edu.ph", "REGISTER", "123456")  # must not raise
    assert "OSError" in caplog.text
    assert "123456" not in caplog.text and "a@cmu.edu.ph" not in caplog.text


def test_mailer_still_sends_normally():
    mailer.send_otp_email("a@cmu.edu.ph", "REGISTER", "123456")
    assert len(mail.outbox) == 1
