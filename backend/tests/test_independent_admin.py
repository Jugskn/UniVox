"""Independent administrator: provisioning, sign-in, limits of the domain exception (D-047)."""

import pytest
from django.contrib.auth.hashers import identify_hasher
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent

from .conftest import PASSWORD

EMAIL = "univox.platform@gmail.com"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
REGISTER_OTP = "/api/v1/auth/register/request-otp"
RECOVER_OTP = "/api/v1/auth/password-recovery/request-otp"
ADMIN_USERS = "/api/v1/admin/users/"


@pytest.fixture
def passwords(monkeypatch):
    """Feed the hidden prompts: a list of answers consumed in order."""
    answers: list[str] = []
    monkeypatch.setattr("getpass.getpass", lambda prompt="": answers.pop(0))

    def feed(*values):
        answers.extend(values)

    return feed


def provision(passwords, email=EMAIL, password=PASSWORD, *extra):
    passwords(password, password)
    call_command("provision_administrator", email, "--reason", "Owner bootstrap", *extra)


@pytest.fixture
def platform_admin(db, passwords):
    provision(passwords)
    return User.objects.get(email=EMAIL)


# --- provisioning ---------------------------------------------------------------


def test_provisioning_creates_verified_active_administrator(platform_admin):
    assert platform_admin.is_active and platform_admin.is_verified
    assert platform_admin.is_administrator
    assert platform_admin.membership is None
    assert not platform_admin.is_staff and not platform_admin.is_superuser
    assert mail.outbox == []  # no OTP, no email at all


def test_password_is_hashed_and_never_audited(platform_admin):
    assert platform_admin.password != PASSWORD
    assert identify_hasher(platform_admin.password)
    assert platform_admin.check_password(PASSWORD)
    event = AuditEvent.objects.get(action="role.administrator_provisioned")
    assert event.target_id == str(platform_admin.pk)
    assert PASSWORD not in str(event.payload) and event.payload["source"] == "cli"


def test_provisioning_is_idempotent_and_keeps_the_password(platform_admin, passwords):
    before = platform_admin.password
    call_command("provision_administrator", EMAIL, "--reason", "again")  # no prompt needed
    platform_admin.refresh_from_db()
    assert platform_admin.password == before
    assert User.objects.filter(email=EMAIL).count() == 1
    assert AuditEvent.objects.filter(action="role.administrator_provisioned").count() == 1


def test_ordinary_account_is_never_escalated(participant, passwords):
    passwords(PASSWORD, PASSWORD)
    with pytest.raises(CommandError):
        call_command("provision_administrator", participant.email, "--reason", "x")
    participant.refresh_from_db()
    assert not participant.is_administrator


def test_ordinary_non_institutional_account_collision_rejected(db, passwords):
    user = User(email=EMAIL, is_active=True, email_verified_at=timezone.now())
    user.set_password("Some-Other-Passw0rd!")
    user.save()
    passwords(PASSWORD, PASSWORD)
    with pytest.raises(CommandError, match="ordinary account"):
        call_command("provision_administrator", EMAIL, "--reason", "x")
    user.refresh_from_db()
    assert not user.is_administrator and user.check_password("Some-Other-Passw0rd!")


@pytest.mark.parametrize("email", ["ana@cmu.edu.ph", "not-an-email", "ünï@example.com"])
def test_unsuitable_addresses_rejected(db, passwords, email):
    passwords(PASSWORD, PASSWORD)
    with pytest.raises(CommandError):
        call_command("provision_administrator", email, "--reason", "x")
    assert not User.objects.exists()


def test_weak_or_mismatched_passwords_rejected(db, passwords):
    passwords("short", "short")
    with pytest.raises(CommandError, match="rejected"):
        call_command("provision_administrator", EMAIL, "--reason", "x")
    passwords(PASSWORD, PASSWORD + "x")
    with pytest.raises(CommandError, match="match"):
        call_command("provision_administrator", EMAIL, "--reason", "x")
    assert not User.objects.exists()


def test_password_reset_command(platform_admin, passwords):
    session = APIClient()
    assert session.post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 200
    new = "Brand-New-Passw0rd-77"
    passwords(new, new)
    call_command("provision_administrator", EMAIL, "--reason", "rotation", "--reset-password")
    assert session.get(ME).status_code == 401  # old session ended
    assert APIClient().post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 401
    assert APIClient().post(LOGIN, {"email": EMAIL, "password": new}).status_code == 200
    event = AuditEvent.objects.get(action="account.administrator_password_reset")
    assert new not in str(event.payload)


def test_reset_refuses_ordinary_and_unknown_accounts(participant, passwords, db):
    for email in (participant.email, "ghost@example.com"):
        with pytest.raises(CommandError):
            call_command("provision_administrator", email, "--reason", "x", "--reset-password")
    # A non-admin non-institutional account is not eligible either.
    User.objects.create(email="x@example.com", is_active=True, email_verified_at=timezone.now())
    with pytest.raises(CommandError):
        call_command(
            "provision_administrator", "x@example.com", "--reason", "x", "--reset-password"
        )


# --- sign-in and authorization ----------------------------------------------------


def test_administrator_signs_in_and_reaches_admin_api(platform_admin):
    client = APIClient()
    response = client.post(LOGIN, {"email": EMAIL.upper(), "password": PASSWORD})
    assert response.status_code == 200
    assert "ADMINISTRATOR" in response.json()["roles"]
    assert client.get(ADMIN_USERS).status_code == 200
    assert AuditEvent.objects.filter(action="auth.login.succeeded").exists()


def test_administrator_is_not_a_participant_or_creator(platform_admin, client_for):
    roles = client_for(platform_admin).get(ME).json()["roles"]
    assert roles == ["ADMINISTRATOR"]
    from apps.memberships.eligibility import get_verified_attributes

    assert get_verified_attributes(platform_admin) is None


def test_wrong_password_and_unknown_account_are_indistinguishable(platform_admin):
    wrong = APIClient().post(LOGIN, {"email": EMAIL, "password": "nope-nope"})
    unknown = APIClient().post(LOGIN, {"email": "ghost@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_inactive_administrator_cannot_sign_in(platform_admin):
    User.objects.filter(pk=platform_admin.pk).update(is_active=False)
    assert APIClient().post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 401


def test_revoked_administrator_loses_the_exception(platform_admin, admin_user, client_for):
    response = client_for(admin_user).post(
        f"{ADMIN_USERS}{platform_admin.pk}/revoke-administrator/", {"reason": "left"}
    )
    assert response.status_code == 200
    assert APIClient().post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 401


def test_non_admin_outside_domain_cannot_sign_in(db):
    # Even if such a row somehow existed, it is not an administrator: no exception applies.
    user = User(email="mallory@example.com", is_active=True, email_verified_at=timezone.now())
    user.set_password(PASSWORD)
    user.save()
    assert APIClient().post(LOGIN, {"email": user.email, "password": PASSWORD}).status_code == 401


def test_login_requires_csrf(platform_admin):
    client = APIClient(enforce_csrf_checks=True)
    assert client.post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 403
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    ok = client.post(LOGIN, {"email": EMAIL, "password": PASSWORD}, HTTP_X_CSRFTOKEN=token)
    assert ok.status_code == 200


def test_administrator_login_is_throttled(platform_admin, monkeypatch):
    from apps.accounts.throttles import LoginEmailThrottle

    rates = {**LoginEmailThrottle.THROTTLE_RATES, "login_email": "3/hour"}
    monkeypatch.setattr(LoginEmailThrottle, "THROTTLE_RATES", rates)
    for _ in range(3):
        APIClient().post(LOGIN, {"email": EMAIL, "password": "wrong-wrong"})
    assert APIClient().post(LOGIN, {"email": EMAIL, "password": PASSWORD}).status_code == 429


# --- the exception does not leak into public endpoints ----------------------------


def test_public_registration_still_rejects_non_institutional(db):
    response = APIClient().post(REGISTER_OTP, {"email": "someone@example.com"})
    assert response.status_code == 400
    assert not User.objects.exists() and mail.outbox == []


def test_public_registration_cannot_target_the_administrator_address(platform_admin):
    before = platform_admin.password
    assert APIClient().post(REGISTER_OTP, {"email": EMAIL}).status_code == 400
    platform_admin.refresh_from_db()
    assert platform_admin.password == before and mail.outbox == []


def test_public_recovery_does_not_cover_the_administrator(platform_admin):
    assert APIClient().post(RECOVER_OTP, {"email": EMAIL}).status_code == 400
    assert mail.outbox == []


def test_profile_update_cannot_change_email_or_role(platform_admin, participant, client_for):
    client = client_for(participant)
    client.patch(ME, {"email": "evil@example.com", "is_administrator": True, "display_name": "A"})
    participant.refresh_from_db()
    assert participant.email.endswith("@cmu.edu.ph") and not participant.is_administrator


def test_ordinary_users_cannot_provision_or_escalate(participant, client_for):
    client = client_for(participant)
    assert client.get(ADMIN_USERS).status_code == 403
    assert (
        client.post(
            f"{ADMIN_USERS}{participant.pk}/grant-administrator/", {"reason": "x"}
        ).status_code
        == 403
    )


def test_institutional_flow_is_unchanged(participant):
    assert (
        APIClient().post(LOGIN, {"email": participant.email, "password": PASSWORD}).status_code
        == 200
    )
    assert APIClient().post(REGISTER_OTP, {"email": "new.person@cmu.edu.ph"}).status_code == 202
