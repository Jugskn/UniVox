"""M1.4: append-only audit log, administrator role management, permission classes."""

import io
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.utils import DatabaseError
from django.utils import timezone

from apps.audit.models import AuditEvent, AuditImmutableError
from apps.audit.service import record_event

pytestmark = pytest.mark.django_db

AUDIT = "/api/v1/admin/audit-events/"
USERS = "/api/v1/admin/users/"


# --- Audit immutability -------------------------------------------------------------


def test_audit_event_cannot_be_updated_or_deleted_via_orm():
    event = record_event("test.action", payload={"n": 1})
    event.payload = {"n": 2}
    with pytest.raises(AuditImmutableError):
        event.save()
    with pytest.raises(AuditImmutableError):
        event.delete()
    with pytest.raises(AuditImmutableError):
        AuditEvent.objects.filter(pk=event.pk).update(action="tampered")
    with pytest.raises(AuditImmutableError):
        AuditEvent.objects.all().delete()


def test_database_trigger_rejects_raw_update():
    event = record_event("test.action")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE audit_auditevent SET action = 'tampered' WHERE id = %s", [event.pk])
    assert AuditEvent.objects.get(pk=event.pk).action == "test.action"


def test_purge_before_is_the_only_delete_path():
    old = record_event("old.event")
    new = record_event("new.event")
    # Test-only: age one row by briefly disabling the trigger (requires table ownership).
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE audit_auditevent DISABLE TRIGGER audit_auditevent_no_update")
        cursor.execute(
            "UPDATE audit_auditevent SET occurred_at = %s WHERE id = %s",
            [timezone.now() - timedelta(days=400), old.pk],
        )
        cursor.execute("ALTER TABLE audit_auditevent ENABLE TRIGGER audit_auditevent_no_update")
    removed = AuditEvent.objects.purge_before(timezone.now() - timedelta(days=365))
    assert removed == 1
    assert list(AuditEvent.objects.values_list("pk", flat=True)) == [new.pk]


def test_audit_api_is_read_only(client_for, admin_user):
    client = client_for(admin_user)
    event = record_event("test.action", actor=admin_user)
    assert client.get(AUDIT).status_code == 200
    detail = client.get(f"{AUDIT}{event.pk}/")
    assert detail.status_code == 200 and detail.json()["actor_id"] == str(admin_user.pk)
    assert client.post(AUDIT, {"action": "forged"}).status_code == 405
    assert client.put(f"{AUDIT}{event.pk}/", {"action": "x"}).status_code == 405
    assert client.patch(f"{AUDIT}{event.pk}/", {"action": "x"}).status_code == 405
    assert client.delete(f"{AUDIT}{event.pk}/").status_code == 405
    assert AuditEvent.objects.filter(pk=event.pk, action="test.action").exists()


def test_audit_api_filters(client_for, admin_user):
    client = client_for(admin_user)
    record_event("auth.login.failed")
    record_event("membership.created", actor=admin_user)
    assert client.get(AUDIT, {"action_prefix": "auth."}).json()["count"] == 1
    assert client.get(AUDIT, {"actor": str(admin_user.pk)}).json()["count"] == 1
    future = (timezone.now() + timedelta(days=1)).isoformat()
    assert client.get(AUDIT, {"occurred_after": future}).json()["count"] == 0


def test_audit_records_request_metadata(api_client):
    api_client.post(
        "/api/v1/auth/login",
        {"email": "nobody@cmu.edu.ph", "password": "x"},
        HTTP_USER_AGENT="pytest-agent",
        HTTP_X_REQUEST_ID="req-12345678",
    )
    event = AuditEvent.objects.get(action="auth.login.failed")
    assert event.user_agent == "pytest-agent"
    assert event.request_id == "req-12345678"
    assert event.ip_address == "127.0.0.1"
    assert "nobody" not in str(event.payload)  # fingerprint only


# --- Administrator role ---------------------------------------------------------------


def test_grant_and_revoke_administrator_is_audited(client_for, admin_user, participant):
    client = client_for(admin_user)
    granted = client.post(f"{USERS}{participant.pk}/grant-administrator/", {"reason": "Staff"})
    assert granted.status_code == 200 and "ADMINISTRATOR" in granted.json()["roles"]
    revoked = client.post(f"{USERS}{participant.pk}/revoke-administrator/", {"reason": "Left"})
    assert revoked.status_code == 200 and "ADMINISTRATOR" not in revoked.json()["roles"]
    events = AuditEvent.objects.filter(target_id=str(participant.pk)).order_by("id")
    assert [e.action for e in events] == [
        "role.administrator_granted",
        "role.administrator_revoked",
    ]
    assert all(e.actor_id == admin_user.pk for e in events)
    assert events[0].payload["reason"] == "Staff"


def test_role_change_requires_reason(client_for, admin_user, participant):
    response = client_for(admin_user).post(f"{USERS}{participant.pk}/grant-administrator/", {})
    assert response.status_code == 400


def test_last_administrator_cannot_be_revoked(client_for, admin_user):
    response = client_for(admin_user).post(
        f"{USERS}{admin_user.pk}/revoke-administrator/", {"reason": "oops"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "business_rule_violation"
    admin_user.refresh_from_db()
    assert admin_user.is_administrator


def test_unverified_account_cannot_become_admin(client_for, admin_user, make_user):
    pending = make_user(verified=False)
    response = client_for(admin_user).post(
        f"{USERS}{pending.pk}/grant-administrator/", {"reason": "x"}
    )
    assert response.status_code == 400


def test_participant_cannot_self_grant_admin(client_for, participant):
    response = client_for(participant).post(
        f"{USERS}{participant.pk}/grant-administrator/", {"reason": "me"}
    )
    assert response.status_code == 403
    participant.refresh_from_db()
    assert not participant.is_administrator


def test_admin_user_list_filters(client_for, admin_user, participant, make_user):
    make_user(verified=False)
    client = client_for(admin_user)
    assert client.get(USERS, {"is_administrator": "true"}).json()["count"] == 1
    assert client.get(USERS, {"email_verified": "false"}).json()["count"] == 1
    assert client.get(USERS, {"search": participant.email}).json()["count"] == 1


def test_grant_administrator_command(participant):
    out = io.StringIO()
    call_command("grant_administrator", participant.email, "--reason", "bootstrap", stdout=out)
    participant.refresh_from_db()
    assert participant.is_administrator
    event = AuditEvent.objects.get(action="role.administrator_granted")
    assert event.actor_id is None and event.payload["source"] == "cli"
    call_command("grant_administrator", participant.email, "--reason", "again", stdout=out)
    assert AuditEvent.objects.filter(action="role.administrator_granted").count() == 1
    with pytest.raises(CommandError):
        call_command("grant_administrator", "ghost@cmu.edu.ph", "--reason", "x", stdout=out)


def test_inactive_admin_session_loses_access(client_for, admin_user):
    client = client_for(admin_user)
    assert client.get(AUDIT).status_code == 200
    admin_user.is_active = False
    admin_user.save()
    assert client.get(AUDIT).status_code == 401
