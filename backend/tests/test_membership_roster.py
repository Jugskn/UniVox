"""D-051: additive roster imports, review-gated updates, automatic recognition, roster stats."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.memberships.eligibility import get_verified_attributes
from apps.memberships.models import MembershipRecord

from .test_auth import REGISTER_OTP, register

pytestmark = pytest.mark.django_db

MEMBERSHIPS = "/api/v1/admin/memberships/"
IMPORT = f"{MEMBERSHIPS}import/"
HEADER = "institutional_email,full_name,member_type,college_code,year_level,institutional_id,status"


def csv_body(*rows: str) -> str:
    return "\n".join([HEADER, *rows])


def do_import(client, body, *, dry_run, apply_updates=False, expected_sha256=""):
    upload = SimpleUploadedFile("roster.csv", body.encode(), content_type="text/csv")
    data = {"file": upload, "dry_run": dry_run, "apply_updates": apply_updates}
    if expected_sha256:
        data["expected_sha256"] = expected_sha256
    return client.post(IMPORT, data, format="multipart")


def roster(n: int, start: int = 0) -> list[str]:
    return [
        f"m{i:04d}@cmu.edu.ph,Member {i},STUDENT,CAS,{1 + i % 4},ID-{i:05d},"
        for i in range(start, start + n)
    ]


@pytest.fixture
def admin_client(client_for, admin_user, college, other_college):
    return client_for(admin_user)


def imported() -> int:
    return MembershipRecord.objects.filter(institutional_email__startswith="m").count()


def test_supplemental_import_is_additive_and_reimport_creates_nothing(admin_client):
    first = do_import(admin_client, csv_body(*roster(500)), dry_run=False).json()
    assert first["created"] == 500 and imported() == 500
    # The supplemental roster lists only the 15 omitted members: nobody else is touched.
    extra = do_import(admin_client, csv_body(*roster(15, start=500)), dry_run=False).json()
    assert extra["created"] == 15 and imported() == 515
    assert MembershipRecord.objects.filter(status="INACTIVE").count() == 0
    again = do_import(admin_client, csv_body(*roster(15, start=500)), dry_run=False).json()
    assert (again["created"], again["unchanged"], again["updated"]) == (0, 15, 0)
    assert imported() == 515


def test_preview_changes_nothing_and_lists_outcomes(admin_client, make_membership):
    make_membership("m0001@cmu.edu.ph", year_level=1, institutional_id="ID-00001")
    before = list(MembershipRecord.objects.values())
    body = csv_body(
        "m0000@cmu.edu.ph,New Person,STUDENT,CAS,1,ID-00000,",  # new
        "m0001@cmu.edu.ph,Test Member,STUDENT,CAS,3,ID-00001,",  # update (year 1 -> 3)
        "m0002@cmu.edu.ph,Bad,STUDENT,CAS,,,",  # invalid: no year level
        "m0003@cmu.edu.ph,Takes ID,STUDENT,CAS,1,ID-00001,",  # conflict: ID held by m0001
    )
    result = do_import(admin_client, body, dry_run=True).json()
    assert list(MembershipRecord.objects.values()) == before
    counts = ("created", "skipped_updates", "rejected", "conflicts")
    assert [result[k] for k in counts] == [1, 1, 1, 1]
    by_row = {r["row"]: r for r in result["rows"]}
    assert by_row[2]["outcome"] == "NEW"
    assert by_row[3]["outcome"] == "UPDATE"
    assert by_row[3]["changes"] == {"year_level": {"from": 1, "to": 3}}
    assert by_row[4]["outcome"] == "INVALID" and "year_level" in by_row[4]["errors"]
    assert by_row[5]["outcome"] == "CONFLICT" and "institutional_id" in by_row[5]["errors"]
    assert len(result["sha256"]) == 64


def test_updates_need_explicit_confirmation(admin_client, make_membership):
    make_membership("m0001@cmu.edu.ph", year_level=1)
    body = csv_body("m0001@cmu.edu.ph,Test Member,STUDENT,CAS,3,,")
    skipped = do_import(admin_client, body, dry_run=False).json()
    assert (skipped["updated"], skipped["skipped_updates"]) == (0, 1)
    record = MembershipRecord.objects.get(institutional_email="m0001@cmu.edu.ph")
    assert record.year_level == 1
    applied = do_import(admin_client, body, dry_run=False, apply_updates=True).json()
    assert (applied["updated"], applied["skipped_updates"]) == (1, 0)
    record.refresh_from_db()
    assert record.year_level == 3
    event = AuditEvent.objects.filter(action="membership.import_applied").latest("occurred_at")
    assert event.payload["updated"] == 1 and event.payload["apply_updates"] is True
    assert event.payload["outcome"] == "applied"
    assert "m0001" not in str(event.payload)  # counts only, no personal data


def test_inactive_record_is_never_silently_reactivated(admin_client, make_membership):
    make_membership("m0001@cmu.edu.ph", year_level=1, status="INACTIVE")
    # A blank status keeps the stored one: identical otherwise, so unchanged.
    same = csv_body("m0001@cmu.edu.ph,Test Member,STUDENT,CAS,1,,")
    blank = do_import(admin_client, same, dry_run=False)
    assert blank.json()["unchanged"] == 1
    explicit = csv_body("m0001@cmu.edu.ph,Test Member,STUDENT,CAS,1,,ACTIVE")
    preview = do_import(admin_client, explicit, dry_run=True, apply_updates=True).json()
    assert preview["rows"][0]["changes"] == {"status": {"from": "INACTIVE", "to": "ACTIVE"}}
    do_import(admin_client, explicit, dry_run=False)
    assert MembershipRecord.objects.get(institutional_email="m0001@cmu.edu.ph").status == "INACTIVE"


def test_university_id_is_never_silently_replaced(admin_client, make_membership):
    make_membership("m0001@cmu.edu.ph", year_level=1, institutional_id="ID-1")
    body = csv_body("m0001@cmu.edu.ph,Test Member,STUDENT,CAS,1,ID-2,")
    result = do_import(admin_client, body, dry_run=False, apply_updates=True).json()
    assert result["conflicts"] == 1 and result["updated"] == 0
    record = MembershipRecord.objects.get(institutional_email="m0001@cmu.edu.ph")
    assert record.institutional_id == "ID-1"


def test_duplicate_emails_in_the_file_are_conflicts(admin_client):
    body = csv_body(
        "m0001@cmu.edu.ph,One,STUDENT,CAS,1,,", "M0001@CMU.edu.ph,Again,STUDENT,CAS,2,,"
    )
    result = do_import(admin_client, body, dry_run=False).json()
    assert (result["created"], result["conflicts"]) == (1, 1)


def test_confirmation_revalidates_and_refuses_a_changed_file(admin_client, make_membership):
    body = csv_body("m0001@cmu.edu.ph,One,STUDENT,CAS,1,ID-9,")
    preview = do_import(admin_client, body, dry_run=True).json()
    assert preview["created"] == 1
    # Between preview and confirmation another record takes the ID: the stale preview
    # cannot push it through.
    make_membership("other@cmu.edu.ph", institutional_id="ID-9")
    confirmed = do_import(
        admin_client, body, dry_run=False, expected_sha256=preview["sha256"]
    ).json()
    assert (confirmed["created"], confirmed["conflicts"]) == (0, 1)
    changed = do_import(admin_client, body + "\n", dry_run=False, expected_sha256=preview["sha256"])
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "import_file_changed"


def test_import_before_registration_then_verified_signup_is_recognized(admin_client, api_client):
    do_import(admin_client, csv_body("m0001@cmu.edu.ph,One,STUDENT,CAS,2,,"), dry_run=False)
    record = MembershipRecord.objects.get(institutional_email="m0001@cmu.edu.ph")
    assert admin_client.get(f"{MEMBERSHIPS}{record.pk}/").json()["registration_status"] == (
        "NOT_REGISTERED"
    )
    assert register(api_client, "m0001@cmu.edu.ph").status_code == 201
    user = User.objects.get(email="m0001@cmu.edu.ph")
    attrs = get_verified_attributes(user)
    assert attrs is not None and attrs.year_level == 2 and attrs.college_code == "CAS"
    assert admin_client.get(f"{MEMBERSHIPS}{record.pk}/").json()["registration_status"] == (
        "REGISTERED"
    )


def test_import_after_verified_registration_is_recognized(admin_client, make_user):
    user = make_user("m0001@cmu.edu.ph", membership=False)
    assert get_verified_attributes(user) is None
    do_import(admin_client, csv_body("m0001@cmu.edu.ph,One,FACULTY,COE,,,"), dry_run=False)
    user.refresh_from_db()
    attrs = get_verified_attributes(user)
    assert attrs is not None and attrs.member_type == "FACULTY"


def test_unverified_signup_gains_nothing_from_the_roster(admin_client, api_client):
    assert api_client.post(REGISTER_OTP, {"email": "m0001@cmu.edu.ph"}).status_code == 202
    pending = User.objects.create_user(
        "m0002@cmu.edu.ph", "x-unused-password-1", is_active=False, email_verified_at=None
    )
    do_import(
        admin_client,
        csv_body("m0001@cmu.edu.ph,One,STUDENT,CAS,2,,", "m0002@cmu.edu.ph,Two,STUDENT,CAS,2,,"),
        dry_run=False,
    )
    pending.refresh_from_db()
    assert pending.membership_id is None and get_verified_attributes(pending) is None
    record = MembershipRecord.objects.get(institutional_email="m0002@cmu.edu.ph")
    status = admin_client.get(f"{MEMBERSHIPS}{record.pk}/").json()["registration_status"]
    assert status == "PENDING_VERIFICATION"  # never shown as registered


def test_inactive_membership_grants_no_eligibility(admin_client, make_user):
    user = make_user("m0001@cmu.edu.ph", membership=False)
    do_import(admin_client, csv_body("m0001@cmu.edu.ph,One,STUDENT,CAS,2,,INACTIVE"), dry_run=False)
    user.refresh_from_db()
    assert user.membership_id is not None and get_verified_attributes(user) is None


def test_stats_and_registration_filter(admin_client, make_user, make_membership):
    make_user()  # a registered member (fixture links a record)
    make_membership("loose@cmu.edu.ph")
    make_membership("gone@cmu.edu.ph", status="INACTIVE")
    User.objects.create_user("loose@cmu.edu.ph", "x-unused-password-1", is_active=False)
    stats = admin_client.get(f"{MEMBERSHIPS}stats/").json()
    assert stats["total"] == MembershipRecord.objects.count()
    assert stats["inactive"] == 1 and stats["pending_verification"] == 1
    assert stats["registered"] >= 1
    assert stats["total"] == (
        stats["registered"]
        + stats["account_inactive"]
        + stats["pending_verification"]
        + stats["not_registered"]
    )
    pending = admin_client.get(MEMBERSHIPS, {"registration": "PENDING_VERIFICATION"}).json()
    assert [r["institutional_email"] for r in pending["results"]] == ["loose@cmu.edu.ph"]
    registered = admin_client.get(MEMBERSHIPS, {"registration": "REGISTERED"}).json()
    assert registered["count"] == stats["registered"]
    assert all(r["registration_status"] == "REGISTERED" for r in registered["results"])


def test_member_list_has_no_n_plus_one(
    admin_client, make_membership, django_assert_max_num_queries
):
    for i in range(30):
        make_membership(f"bulk{i}@cmu.edu.ph")
    with django_assert_max_num_queries(8):
        response = admin_client.get(MEMBERSHIPS, {"page_size": 30})
    assert response.status_code == 200 and len(response.json()["results"]) == 30


def test_template_is_a_valid_import_with_synthetic_rows(admin_client):
    response = admin_client.get(f"{MEMBERSHIPS}import-template/")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    text = response.content.decode()
    assert text.splitlines()[0] == (
        "institutional_email,institutional_id,full_name,member_type,college_code,year_level,status"
    )
    assert "STUDENT" in text and "FACULTY" in text and "@cmu.edu.ph" in text
    preview = do_import(admin_client, text, dry_run=True).json()
    assert (preview["created"], preview["rejected"], preview["conflicts"]) == (2, 0, 0)


# The exact Accept header the frontend sends (frontend/src/api/endpoints.ts). Django's test
# client sends none by default, which is how the production 406 went unnoticed.
FRONTEND_CSV_ACCEPT = "text/csv"


def test_template_downloads_with_the_frontend_accept_header(admin_client):
    response = admin_client.get(f"{MEMBERSHIPS}import-template/", HTTP_ACCEPT=FRONTEND_CSV_ACCEPT)
    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response["Content-Disposition"] == (
        'attachment; filename="univox-membership-template.csv"'
    )
    text = response.content.decode("utf-8")
    assert text.startswith("institutional_email,institutional_id,full_name,member_type,")
    assert len(text.splitlines()) == 3


def test_template_refusals_stay_structured_json_with_csv_accept(client_for, participant):
    for caller in (client_for(participant), client_for(None)):
        response = caller.get(f"{MEMBERSHIPS}import-template/", HTTP_ACCEPT=FRONTEND_CSV_ACCEPT)
        assert response.status_code in (401, 403)
        assert response["Content-Type"].startswith("application/json")
        assert "csv" not in response.content.decode().lower()
        assert response.json()["error"]["code"] in ("not_authenticated", "permission_denied")


def test_other_roster_endpoints_still_refuse_csv(admin_client):
    response = admin_client.get(f"{MEMBERSHIPS}stats/", HTTP_ACCEPT=FRONTEND_CSV_ACCEPT)
    assert response.status_code == 406


def test_only_administrators_reach_roster_endpoints(client_for, participant, make_user):
    creatorish = client_for(participant)
    body = csv_body("m0001@cmu.edu.ph,One,STUDENT,CAS,2,,")
    assert do_import(creatorish, body, dry_run=True).status_code == 403
    assert do_import(creatorish, body, dry_run=False, apply_updates=True).status_code == 403
    assert creatorish.get(f"{MEMBERSHIPS}stats/").status_code == 403
    assert creatorish.get(f"{MEMBERSHIPS}import-template/").status_code == 403
    anonymous = client_for(None)
    assert anonymous.get(f"{MEMBERSHIPS}stats/").status_code in (401, 403)
    assert not MembershipRecord.objects.filter(institutional_email="m0001@cmu.edu.ph").exists()
