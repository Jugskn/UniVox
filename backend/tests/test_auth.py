"""M1.2: institutional email, OTP registration, login/logout, recovery, CSRF."""

from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.emails import is_institutional_email
from apps.accounts.models import EmailOTP, OTPPurpose, User
from apps.audit.models import AuditEvent

from .conftest import PASSWORD, last_code, unique_email

pytestmark = pytest.mark.django_db

REGISTER_OTP = "/api/v1/auth/register/request-otp"
REGISTER_VERIFY = "/api/v1/auth/register/verify-otp"
REGISTER_COMPLETE = "/api/v1/auth/register/complete"
LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
RECOVER_OTP = "/api/v1/auth/password-recovery/request-otp"
RECOVER_VERIFY = "/api/v1/auth/password-recovery/verify-otp"
RECOVER_COMPLETE = "/api/v1/auth/password-recovery/complete"


def register(client, email, password=PASSWORD, display_name="Juan"):
    assert client.post(REGISTER_OTP, {"email": email}).status_code == 202
    verify = client.post(REGISTER_VERIFY, {"email": email, "code": last_code(email)})
    assert verify.status_code == 200, verify.content
    return client.post(
        REGISTER_COMPLETE,
        {"ticket": verify.json()["ticket"], "password": password, "display_name": display_name},
    )


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def expire_cooldown(email, purpose=OTPPurpose.REGISTER):
    """Move existing codes past the resend cooldown (no sleeping in tests)."""
    for otp in EmailOTP.objects.filter(email=email, purpose=purpose):
        shift = timedelta(minutes=2)
        EmailOTP.objects.filter(pk=otp.pk).update(
            created_at=otp.created_at - shift, expires_at=otp.expires_at - shift
        )


# --- Institutional email ------------------------------------------------------------


@pytest.mark.parametrize(
    "email",
    ["juan.delacruz@cmu.edu.ph", "  JUAN@CMU.EDU.PH ", "a@cmu.edu.ph", "j_d-2+x@cmu.edu.ph"],
)
def test_institutional_email_accepted(email):
    assert is_institutional_email(email)


@pytest.mark.parametrize(
    "email",
    [
        "juan@gmail.com",
        "juan@sub.cmu.edu.ph",  # subdomain
        "juan@cmu.edu.ph.evil.com",  # suffix trick
        "juan@cmu-edu.ph",  # look-alike
        "juan@cmuedu.ph",
        "juan@cmu.edu.ph.",  # trailing dot
        "juan@сmu.edu.ph",  # Cyrillic "с" homoglyph
        "juán@cmu.edu.ph",  # non-ASCII local part
        "juan@@cmu.edu.ph",
        "@cmu.edu.ph",
        ".juan@cmu.edu.ph",
        "ju..an@cmu.edu.ph",
        "juan.@cmu.edu.ph",
        "juan@CMU.EDU.PH@x.com",
        "",
    ],
)
def test_institutional_email_rejected(api_client, email):
    assert not is_institutional_email(email)
    response = api_client.post(REGISTER_OTP, {"email": email})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert len(mail.outbox) == 0


# --- Registration -------------------------------------------------------------------


def test_full_registration_flow(api_client, make_membership):
    email = unique_email("newbie")
    record = make_membership(email=email)
    response = register(api_client, email)
    assert response.status_code == 201, response.content
    body = response.json()
    assert body["email"] == email and body["email_verified"] is True
    assert body["membership"]["member_type"] == "STUDENT"
    assert body["roles"] == ["PARTICIPANT"]
    user = User.objects.get(email=email)
    assert user.is_active and user.membership_id == record.pk
    assert AuditEvent.objects.filter(action="auth.register.completed", actor=user).exists()


def test_email_is_normalized(api_client):
    raw, normalized = "  Mixed.Case@CMU.edu.ph ", "mixed.case@cmu.edu.ph"
    assert api_client.post(REGISTER_OTP, {"email": raw}).status_code == 202
    verify = api_client.post(REGISTER_VERIFY, {"email": raw, "code": last_code(normalized)})
    assert verify.status_code == 200
    complete = api_client.post(
        REGISTER_COMPLETE, {"ticket": verify.json()["ticket"], "password": PASSWORD}
    )
    assert complete.status_code == 201
    assert User.objects.filter(email=normalized).count() == 1


def test_registered_user_without_membership_record_is_not_participant(api_client):
    response = register(api_client, unique_email())
    assert response.status_code == 201
    assert response.json()["membership"] is None
    assert response.json()["roles"] == []


def test_otp_and_password_never_stored_in_plain_text(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    code = last_code(email)
    otp = EmailOTP.objects.get(email=email)
    assert code not in otp.code_hash and len(otp.code_hash) == 64
    verify = api_client.post(REGISTER_VERIFY, {"email": email, "code": code})
    ticket = verify.json()["ticket"]
    otp.refresh_from_db()
    assert otp.ticket_hash != ticket
    api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    user = User.objects.get(email=email)
    assert PASSWORD not in user.password
    for event in AuditEvent.objects.all():
        blob = str(event.payload)
        assert code not in blob and PASSWORD not in blob and email not in blob


def test_otp_expiry(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    code = last_code(email)
    EmailOTP.objects.filter(email=email).update(
        created_at=timezone.now() - timedelta(minutes=20),
        expires_at=timezone.now() - timedelta(seconds=1),
    )
    response = api_client.post(REGISTER_VERIFY, {"email": email, "code": code})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


def test_otp_cannot_be_reused(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    code = last_code(email)
    assert api_client.post(REGISTER_VERIFY, {"email": email, "code": code}).status_code == 200
    assert api_client.post(REGISTER_VERIFY, {"email": email, "code": code}).status_code == 400


def test_ticket_is_single_use(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    ticket = api_client.post(REGISTER_VERIFY, {"email": email, "code": last_code(email)}).json()[
        "ticket"
    ]
    first = api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    assert first.status_code == 201
    second = api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    assert second.status_code == 400


def test_ticket_expires(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    ticket = api_client.post(REGISTER_VERIFY, {"email": email, "code": last_code(email)}).json()[
        "ticket"
    ]
    EmailOTP.objects.filter(email=email).update(ticket_expires_at=timezone.now())
    response = api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    assert response.status_code == 400


def test_register_ticket_cannot_reset_password(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    ticket = api_client.post(REGISTER_VERIFY, {"email": email, "code": last_code(email)}).json()[
        "ticket"
    ]
    response = api_client.post(RECOVER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    assert response.status_code == 400


def test_brute_force_lockout(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    code = last_code(email)
    for attempt in range(5):
        response = api_client.post(REGISTER_VERIFY, {"email": email, "code": wrong(code)})
        assert response.status_code == 400, attempt
    assert AuditEvent.objects.filter(action="auth.otp.locked").count() == 1
    # Locked: even the right code now fails.
    assert api_client.post(REGISTER_VERIFY, {"email": email, "code": code}).status_code == 400
    otp = EmailOTP.objects.get(email=email)
    assert otp.invalidated_at is not None and otp.attempts == 5


def test_new_code_invalidates_previous(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    first = last_code(email)
    expire_cooldown(email)
    api_client.post(REGISTER_OTP, {"email": email})
    second = last_code(email)
    if first != second:
        assert api_client.post(REGISTER_VERIFY, {"email": email, "code": first}).status_code == 400
    assert api_client.post(REGISTER_VERIFY, {"email": email, "code": second}).status_code == 200


def test_resend_cooldown_and_hourly_cap(api_client):
    email = unique_email()
    assert api_client.post(REGISTER_OTP, {"email": email}).status_code == 202
    # Within the cooldown: same neutral 202, but nothing is sent.
    assert api_client.post(REGISTER_OTP, {"email": email}).status_code == 202
    assert len(mail.outbox) == 1
    for _ in range(10):
        expire_cooldown(email)
        assert api_client.post(REGISTER_OTP, {"email": email}).status_code == 202
    hour_ago = timezone.now() - timedelta(hours=1)
    sent_last_hour = EmailOTP.objects.filter(email=email, created_at__gte=hour_ago).count()
    assert len(mail.outbox) == 5  # MAX_SENDS_PER_HOUR
    assert sent_last_hour <= 5


def test_register_request_is_enumeration_neutral(api_client, participant):
    new = api_client.post(REGISTER_OTP, {"email": unique_email()})
    existing = api_client.post(REGISTER_OTP, {"email": participant.email})
    assert new.status_code == existing.status_code == 202
    assert new.json() == existing.json()
    # The existing account receives a notice, not a code it could use.
    notice = mail.outbox[-1]
    assert participant.email in notice.to and "already exists" in notice.body
    code = EmailOTP.objects.filter(email=participant.email).latest("created_at")
    assert code is not None
    participant.refresh_from_db()
    assert participant.is_active


def test_existing_account_cannot_be_taken_over_via_registration(api_client, participant):
    api_client.post(REGISTER_OTP, {"email": participant.email})
    # No code was mailed; even with a valid ticket the verified account is not touched.
    from apps.accounts import otp

    code = otp.issue_code(participant.email, OTPPurpose.REGISTER)
    if code is None:
        expire_cooldown(participant.email)
        code = otp.issue_code(participant.email, OTPPurpose.REGISTER)
    ticket = api_client.post(REGISTER_VERIFY, {"email": participant.email, "code": code}).json()[
        "ticket"
    ]
    response = api_client.post(
        REGISTER_COMPLETE, {"ticket": ticket, "password": "Another-Password-99"}
    )
    assert response.status_code == 400
    participant.refresh_from_db()
    assert participant.check_password(PASSWORD)


def test_weak_password_rejected_without_consuming_ticket(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    ticket = api_client.post(REGISTER_VERIFY, {"email": email, "code": last_code(email)}).json()[
        "ticket"
    ]
    weak = api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": "12345678"})
    assert weak.status_code == 400
    assert "password" in weak.json()["error"]["details"]
    assert (
        api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD}).status_code
        == 201
    )


# --- Login / logout -----------------------------------------------------------------


def test_login_and_logout(api_client, participant):
    response = api_client.post(LOGIN, {"email": participant.email.upper(), "password": PASSWORD})
    assert response.status_code == 200
    assert response.cookies["univox_session"]["httponly"]
    assert api_client.get(ME).status_code == 200
    assert api_client.post(LOGOUT).status_code == 204
    assert api_client.get(ME).status_code == 401


def test_unverified_user_cannot_log_in(api_client, make_user):
    user = make_user(verified=False)
    user.set_password(PASSWORD)
    user.save()
    response = api_client.post(LOGIN, {"email": user.email, "password": PASSWORD})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_half_registered_user_cannot_log_in(api_client):
    email = unique_email()
    api_client.post(REGISTER_OTP, {"email": email})
    response = api_client.post(LOGIN, {"email": email, "password": PASSWORD})
    assert response.status_code == 401


def test_login_errors_are_enumeration_neutral(api_client, participant):
    wrong_password = api_client.post(LOGIN, {"email": participant.email, "password": "nope-nope"})
    no_account = api_client.post(LOGIN, {"email": unique_email(), "password": "nope-nope"})
    assert wrong_password.status_code == no_account.status_code == 401
    assert wrong_password.json() == no_account.json()
    assert AuditEvent.objects.filter(action="auth.login.failed").count() == 2


def test_login_rotates_session(api_client, participant):
    api_client.get("/api/v1/auth/csrf")
    api_client.session.save()
    before = api_client.cookies.get("univox_session")
    api_client.post(LOGIN, {"email": participant.email, "password": PASSWORD})
    after = api_client.cookies["univox_session"].value
    assert before is None or before.value != after


def test_login_is_throttled_per_email(participant, monkeypatch):
    from apps.accounts.throttles import LoginEmailThrottle

    rates = {**LoginEmailThrottle.THROTTLE_RATES, "login_email": "3/hour"}
    monkeypatch.setattr(LoginEmailThrottle, "THROTTLE_RATES", rates)
    for _ in range(3):
        # Different clients (IPs are the same in tests, but the IP limit stays generous).
        APIClient().post(LOGIN, {"email": participant.email, "password": "wrong-wrong"})
    response = APIClient().post(LOGIN, {"email": participant.email, "password": PASSWORD})
    assert response.status_code == 429
    body = response.json()["error"]
    assert body["code"] == "throttled" and body["details"]["retry_after_seconds"] > 0
    # Another account is unaffected.
    other = APIClient().post(LOGIN, {"email": unique_email(), "password": "x"})
    assert other.status_code == 401


def test_otp_requests_are_throttled_per_ip(monkeypatch):
    from apps.accounts.throttles import IPScopedThrottle

    rates = {**IPScopedThrottle.THROTTLE_RATES, "auth_ip": "2/hour"}
    monkeypatch.setattr(IPScopedThrottle, "THROTTLE_RATES", rates)
    client = APIClient()
    statuses = [client.post(REGISTER_OTP, {"email": unique_email()}).status_code for _ in range(3)]
    assert statuses == [202, 202, 429]


# --- Recovery -----------------------------------------------------------------------


def recover(client, email, new_password="Brand-New-Passw0rd!"):
    assert client.post(RECOVER_OTP, {"email": email}).status_code == 202
    verify = client.post(RECOVER_VERIFY, {"email": email, "code": last_code(email)})
    assert verify.status_code == 200
    return client.post(
        RECOVER_COMPLETE, {"ticket": verify.json()["ticket"], "password": new_password}
    )


def test_password_recovery_invalidates_existing_sessions(participant):
    old_session = APIClient()
    assert (
        old_session.post(LOGIN, {"email": participant.email, "password": PASSWORD}).status_code
        == 200
    )
    assert old_session.get(ME).status_code == 200

    response = recover(APIClient(), participant.email)
    assert response.status_code == 200

    assert old_session.get(ME).status_code == 401  # the old session is dead
    fresh = APIClient()
    assert fresh.post(LOGIN, {"email": participant.email, "password": PASSWORD}).status_code == 401
    assert (
        fresh.post(
            LOGIN, {"email": participant.email, "password": "Brand-New-Passw0rd!"}
        ).status_code
        == 200
    )
    assert AuditEvent.objects.filter(action="auth.recovery.completed").exists()


def test_recovery_request_is_enumeration_neutral(api_client, participant, make_user):
    unverified = make_user(verified=False)
    responses = [
        api_client.post(RECOVER_OTP, {"email": e})
        for e in (participant.email, unique_email(), unverified.email)
    ]
    assert {r.status_code for r in responses} == {202}
    assert len({str(r.json()) for r in responses}) == 1
    # Only the real, verified account received a code.
    assert [m.to for m in mail.outbox] == [[participant.email]]


def test_recovery_code_cannot_complete_registration(api_client, participant):
    api_client.post(RECOVER_OTP, {"email": participant.email})
    ticket = api_client.post(
        RECOVER_VERIFY, {"email": participant.email, "code": last_code(participant.email)}
    ).json()["ticket"]
    response = api_client.post(REGISTER_COMPLETE, {"ticket": ticket, "password": PASSWORD})
    assert response.status_code == 400


# --- CSRF and profile ---------------------------------------------------------------


def test_csrf_enforced_on_anonymous_login():
    client = APIClient(enforce_csrf_checks=True)
    blocked = client.post(LOGIN, {"email": unique_email(), "password": "x"})
    assert blocked.status_code == 403
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    allowed = client.post(LOGIN, {"email": unique_email(), "password": "x"}, HTTP_X_CSRFTOKEN=token)
    assert allowed.status_code == 401  # passes CSRF, fails credentials


def test_csrf_enforced_for_authenticated_requests(participant):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(participant)
    assert client.patch(ME, {"display_name": "X"}).status_code == 403


def test_self_declared_attributes_are_ignored(client_for, participant):
    from apps.memberships.eligibility import get_verified_attributes

    before = get_verified_attributes(participant)
    client = client_for(participant)
    response = client.patch(
        ME,
        {
            "display_name": "New Name",
            "email": "other@cmu.edu.ph",
            "membership": {"member_type": "FACULTY", "college_code": "COE", "year_level": 4},
            "roles": ["ADMINISTRATOR"],
        },
        format="json",
    )
    assert response.status_code == 200
    participant.refresh_from_db()
    assert participant.display_name == "New Name"
    assert participant.email != "other@cmu.edu.ph"
    assert not participant.is_administrator
    assert get_verified_attributes(participant) == before
