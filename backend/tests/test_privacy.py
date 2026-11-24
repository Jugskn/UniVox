"""M1.6: retention configuration, cleanup commands, withdrawal and participation guard."""

import hashlib
import io
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import EmailOTP, User
from apps.audit.models import AuditEvent
from apps.audit.service import record_event
from apps.organizations.models import (
    AccreditationRequest,
    Organization,
    OrganizationRepresentative,
)
from apps.privacy.guard import participation_guard
from apps.privacy.models import AccountWithdrawal
from apps.privacy.retention import RetentionPolicy
from apps.privacy.signals import account_withdrawn

from .conftest import PASSWORD, last_code, unique_email

pytestmark = pytest.mark.django_db

WITHDRAW = "/api/v1/auth/withdraw"
LOGIN = "/api/v1/auth/login"


def run_cleanup(*args) -> str:
    out = io.StringIO()
    call_command("retention_cleanup", *args, stdout=out)
    return out.getvalue()


def age_audit_event(event, days):
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE audit_auditevent DISABLE TRIGGER audit_auditevent_no_update")
        cursor.execute(
            "UPDATE audit_auditevent SET occurred_at = %s WHERE id = %s",
            [timezone.now() - timedelta(days=days), event.pk],
        )
        cursor.execute("ALTER TABLE audit_auditevent ENABLE TRIGGER audit_auditevent_no_update")


@pytest.fixture
def stale_data(make_user):
    """One of each: stale + fresh unverified account, expired + live OTP, old + new event."""
    now = timezone.now()
    stale_user = make_user(verified=False)
    User.objects.filter(pk=stale_user.pk).update(date_joined=now - timedelta(days=8))
    fresh_user = make_user(verified=False)
    old_otp = EmailOTP.objects.create(
        email=unique_email(),
        purpose="REGISTER",
        code_hash="x" * 64,
        created_at=now - timedelta(days=3),
        expires_at=now - timedelta(days=2),
    )
    live_otp = EmailOTP.objects.create(
        email=unique_email(),
        purpose="REGISTER",
        code_hash="y" * 64,
        created_at=now,
        expires_at=now + timedelta(minutes=10),
    )
    old_event = record_event("old.event")
    age_audit_event(old_event, 400)
    new_event = record_event("new.event")
    return {
        "stale_user": stale_user,
        "fresh_user": fresh_user,
        "old_otp": old_otp,
        "live_otp": live_otp,
        "old_event": old_event,
        "new_event": new_event,
    }


# --- Retention --------------------------------------------------------------------------


def test_retention_defaults_match_d013():
    policy = RetentionPolicy.current()
    assert policy.audit_events == timedelta(days=365)
    assert policy.unverified_accounts == timedelta(days=7)
    assert policy.expired_otps == timedelta(hours=24)
    assert policy.participation_records_after_close == timedelta(days=30)
    assert policy.raw_text_after_close == timedelta(days=30)
    assert policy.reporter_identity_after_resolution == timedelta(days=90)
    assert policy.inactive_drafts == timedelta(days=365)
    assert policy.closed_survey_archive_years == 4


def test_dry_run_changes_nothing(stale_data):
    before = (User.objects.count(), EmailOTP.objects.count(), AuditEvent.objects.count())
    output = run_cleanup("--dry-run")
    assert "DRY RUN" in output
    assert "unverified-accounts: 1" in output and "expired-otps: 1" in output
    assert "audit-events: 1" in output
    assert (User.objects.count(), EmailOTP.objects.count(), AuditEvent.objects.count()) == before


def test_cleanup_removes_only_stale_rows_and_is_idempotent(stale_data):
    run_cleanup()
    assert not User.objects.filter(pk=stale_data["stale_user"].pk).exists()
    assert User.objects.filter(pk=stale_data["fresh_user"].pk).exists()
    assert not EmailOTP.objects.filter(pk=stale_data["old_otp"].pk).exists()
    assert EmailOTP.objects.filter(pk=stale_data["live_otp"].pk).exists()
    assert not AuditEvent.objects.filter(pk=stale_data["old_event"].pk).exists()
    assert AuditEvent.objects.filter(pk=stale_data["new_event"].pk).exists()
    cleanup_event = AuditEvent.objects.get(action="retention.cleanup_run")
    assert cleanup_event.payload["removed"] == {
        "unverified-accounts": 1,
        "expired-otps": 1,
        "audit-events": 1,
        "inactive-drafts": 0,  # Phase 2 task; covered in test_survey_admin.py
        # Phase 3 tasks; covered in test_retention_phase3.py
        "raw-text-responses": 0,
        "participation-records": 0,
        "results-entitlements": 0,  # D-036
        "maintenance-runs": 0,
    }

    state = (
        sorted(User.objects.values_list("pk", flat=True)),
        sorted(EmailOTP.objects.values_list("pk", flat=True)),
        sorted(AuditEvent.objects.values_list("pk", flat=True)),
    )
    second = run_cleanup()
    assert "unverified-accounts: 0" in second and "audit-events: 0" in second
    assert state == (
        sorted(User.objects.values_list("pk", flat=True)),
        sorted(EmailOTP.objects.values_list("pk", flat=True)),
        sorted(AuditEvent.objects.values_list("pk", flat=True)),
    )


def test_cleanup_single_task(stale_data):
    run_cleanup("--task", "expired-otps")
    assert not EmailOTP.objects.filter(pk=stale_data["old_otp"].pk).exists()
    assert User.objects.filter(pk=stale_data["stale_user"].pk).exists()


@override_settings(
    UNIVOX_RETENTION={
        "AUDIT_EVENTS_DAYS": 30,
        "UNVERIFIED_ACCOUNTS_DAYS": 7,
        "EXPIRED_OTP_HOURS": 24,
        "PARTICIPATION_RECORDS_DAYS_AFTER_CLOSE": 30,
        "RAW_TEXT_RESPONSES_DAYS_AFTER_CLOSE": 30,
        "REPORTER_IDENTITY_DAYS_AFTER_RESOLUTION": 90,
        "INACTIVE_DRAFTS_DAYS": 365,
        "CLOSED_SURVEY_ARCHIVE_YEARS": 4,
    }
)
def test_retention_is_configurable():
    event = record_event("month.old")
    age_audit_event(event, 40)
    assert "audit-events: 1" in run_cleanup("--task", "audit-events", "--dry-run")


def test_no_cleanup_at_startup(stale_data):
    """App start-up (ready hooks, migrations check) must not delete anything."""
    from django.apps import apps

    for config in apps.get_app_configs():
        config.ready()
    call_command("check", stdout=io.StringIO())
    assert User.objects.filter(pk=stale_data["stale_user"].pk).exists()
    assert EmailOTP.objects.filter(pk=stale_data["old_otp"].pk).exists()


# --- Participation guard ----------------------------------------------------------------


def test_guard_is_stable_normalized_and_keyed():
    email = "Juan.DelaCruz@cmu.edu.ph"
    guard = participation_guard(email)
    assert guard == participation_guard("  juan.delacruz@CMU.EDU.PH")
    assert len(guard) == 64 and int(guard, 16) >= 0
    # Not a plain hash: guessing the email without the server key gives no match.
    for unkeyed in (
        hashlib.sha256(email.lower().encode()).hexdigest(),
        hashlib.sha256(email.encode()).hexdigest(),
    ):
        assert guard != unkeyed
    with override_settings(UNIVOX_PARTICIPATION_GUARD_KEY="a-different-key"):
        assert participation_guard(email) != guard
    assert participation_guard("other@cmu.edu.ph") != guard


# --- Withdrawal --------------------------------------------------------------------------


@pytest.fixture
def withdrawing_member(make_user, admin_user):
    member = make_user()
    org = Organization.objects.create(name="Guild", accreditation_reference="G-1")
    OrganizationRepresentative.objects.create(organization=org, user=member, assigned_by=admin_user)
    AccreditationRequest.objects.create(
        proposed_name="Another Guild", reference_number="G-2", requested_by=member
    )
    return member


def test_withdrawal_removes_pii_and_keeps_guard(withdrawing_member):
    member = withdrawing_member
    original_email = member.email
    record_id = member.membership_id
    client = APIClient()
    client.post(LOGIN, {"email": original_email, "password": PASSWORD})
    received = []

    def receiver(sender, user, participation_guard, **kwargs):
        received.append((user.pk, participation_guard))

    account_withdrawn.connect(receiver)
    try:
        response = client.post(WITHDRAW, {"password": PASSWORD, "confirm": "WITHDRAW"})
    finally:
        account_withdrawn.disconnect(receiver)
    assert response.status_code == 204

    member.refresh_from_db()
    assert member.email != original_email and member.email.endswith("@withdrawn.invalid")
    assert member.display_name == "" and not member.has_usable_password()
    assert not member.is_active and member.withdrawn_at and member.membership is None
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        APIClient().post(LOGIN, {"email": original_email, "password": PASSWORD}).status_code == 401
    )

    guard = participation_guard(original_email)
    assert AccountWithdrawal.objects.filter(participation_guard=guard).count() == 1
    assert received == [(member.pk, guard)]  # Phase 3 hook fired
    assert not OrganizationRepresentative.objects.active().filter(user=member).exists()
    assert OrganizationRepresentative.objects.filter(user=member).count() == 1  # history kept
    assert AccreditationRequest.objects.get(requested_by=member).status == "WITHDRAWN"
    # The institutional membership record stays (admin-managed), now unlinked.
    from apps.memberships.models import MembershipRecord

    assert MembershipRecord.objects.filter(pk=record_id).exists()
    event = AuditEvent.objects.get(action="account.withdrawn")
    assert event.actor_id == member.pk and original_email not in str(event.payload)


def test_reregistration_maps_to_same_guard(withdrawing_member):
    original_email = withdrawing_member.email
    client = APIClient()
    client.force_login(withdrawing_member)
    assert client.post(WITHDRAW, {"password": PASSWORD, "confirm": "WITHDRAW"}).status_code == 204

    fresh = APIClient()
    assert (
        fresh.post("/api/v1/auth/register/request-otp", {"email": original_email}).status_code
        == 202
    )
    ticket = fresh.post(
        "/api/v1/auth/register/verify-otp",
        {"email": original_email, "code": last_code(original_email)},
    ).json()["ticket"]
    created = fresh.post("/api/v1/auth/register/complete", {"ticket": ticket, "password": PASSWORD})
    assert created.status_code == 201
    new_account = User.objects.get(email=original_email)
    assert new_account.pk != withdrawing_member.pk
    assert AccountWithdrawal.objects.filter(
        participation_guard=participation_guard(new_account.email)
    ).exists()


def test_withdrawal_requires_password_and_confirmation(client_for, participant):
    client = client_for(participant)
    assert (
        client.post(WITHDRAW, {"password": "wrong-password", "confirm": "WITHDRAW"}).status_code
        == 400
    )
    assert client.post(WITHDRAW, {"password": PASSWORD, "confirm": "yes"}).status_code == 400
    participant.refresh_from_db()
    assert participant.is_active and participant.withdrawn_at is None
    assert not AccountWithdrawal.objects.exists()


def test_last_administrator_cannot_withdraw(client_for, admin_user):
    response = client_for(admin_user).post(WITHDRAW, {"password": PASSWORD, "confirm": "WITHDRAW"})
    assert response.status_code == 400
    admin_user.refresh_from_db()
    assert admin_user.is_active


def test_failing_phase3_hook_aborts_withdrawal(client_for, participant):
    def broken(**kwargs):
        raise RuntimeError("phase 3 receiver failed")

    account_withdrawn.connect(broken)
    try:
        response = client_for(participant).post(
            WITHDRAW, {"password": PASSWORD, "confirm": "WITHDRAW"}
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "server_error"
    finally:
        account_withdrawn.disconnect(broken)
    participant.refresh_from_db()
    assert participant.is_active and not AccountWithdrawal.objects.exists()
