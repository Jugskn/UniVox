"""M1.3: colleges, membership records, eligibility source, CSV import, demo data."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.memberships.eligibility import get_verified_attributes
from apps.memberships.models import College, MembershipRecord

from .conftest import unique_email

pytestmark = pytest.mark.django_db

COLLEGES = "/api/v1/admin/colleges/"
MEMBERSHIPS = "/api/v1/admin/memberships/"
IMPORT = "/api/v1/admin/memberships/import/"
HEADER = "institutional_email,full_name,member_type,college_code,year_level,institutional_id,status"


def csv_file(body: str, name="members.csv", content_type="text/csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, body.encode("utf-8"), content_type=content_type)


def do_import(client, body, dry_run, **kwargs):
    return client.post(
        IMPORT, {"file": csv_file(body, **kwargs), "dry_run": dry_run}, format="multipart"
    )


@pytest.fixture
def admin_client(client_for, admin_user, college, other_college):
    return client_for(admin_user)


# --- Colleges -----------------------------------------------------------------------


def test_college_crud_and_audit(admin_client):
    created = admin_client.post(COLLEGES, {"code": "cfes", "name": "College of Forestry"})
    assert created.status_code == 201 and created.json()["code"] == "CFES"
    pk = created.json()["id"]
    assert admin_client.patch(f"{COLLEGES}{pk}/", {"name": "Forestry"}).status_code == 200
    assert admin_client.delete(f"{COLLEGES}{pk}/").status_code == 204
    actions = list(
        AuditEvent.objects.filter(target_type="memberships.college").values_list(
            "action", flat=True
        )
    )
    assert sorted(actions) == ["college.created", "college.deleted", "college.updated"]


def test_college_in_use_cannot_be_deleted(admin_client, college, make_membership):
    make_membership(col=college)
    response = admin_client.delete(f"{COLLEGES}{college.pk}/")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_college_name_is_case_insensitively_unique(admin_client):
    response = admin_client.post(COLLEGES, {"code": "X1", "name": "college of engineering"})
    assert response.status_code == 400


# --- Membership records -------------------------------------------------------------


def test_membership_crud(admin_client):
    payload = {
        "institutional_email": "  New.Student@CMU.edu.ph",
        "full_name": "Tala Bagwis",
        "member_type": "STUDENT",
        "college": "CAS",
        "year_level": 2,
    }
    created = admin_client.post(MEMBERSHIPS, payload)
    assert created.status_code == 201, created.content
    body = created.json()
    assert body["institutional_email"] == "new.student@cmu.edu.ph"
    assert body["status"] == "ACTIVE" and body["linked_account"] is False
    url = f"{MEMBERSHIPS}{body['id']}/"
    assert admin_client.patch(url, {"year_level": 3}).json()["year_level"] == 3
    assert admin_client.patch(url, {"institutional_email": "x@cmu.edu.ph"}).status_code == 400
    assert admin_client.delete(url).status_code == 204
    assert {"membership.created", "membership.updated", "membership.deleted"} <= set(
        AuditEvent.objects.values_list("action", flat=True)
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"member_type": "STUDENT", "year_level": None},
        {"member_type": "STUDENT", "year_level": 7},
        {"member_type": "FACULTY", "year_level": 2},
        {"member_type": "ALUMNI", "year_level": None},
        {"institutional_email": "x@gmail.com"},
        {"full_name": '=HYPERLINK("http://evil")'},
        {"college": "NOPE"},
    ],
)
def test_membership_validation(admin_client, payload):
    base = {
        "institutional_email": unique_email(),
        "full_name": "Valid Name",
        "member_type": "STUDENT",
        "college": "CAS",
        "year_level": 1,
    }
    response = admin_client.post(MEMBERSHIPS, {**base, **payload}, format="json")
    assert response.status_code == 400, response.content


def test_membership_filter_search_sort_paginate(admin_client, make_membership, other_college):
    for i in range(25):
        make_membership(email=f"bulk{i:02d}@cmu.edu.ph", full_name=f"Bulk {i:02d}")
    make_membership(email="faculty.x@cmu.edu.ph", member_type="FACULTY", col=other_college)
    page = admin_client.get(MEMBERSHIPS, {"page_size": 10, "ordering": "-institutional_email"})
    data = page.json()
    assert data["count"] >= 26 and len(data["results"]) == 10 and data["next"]
    assert admin_client.get(MEMBERSHIPS, {"member_type": "FACULTY"}).json()["count"] >= 1
    assert admin_client.get(MEMBERSHIPS, {"college": "coe"}).json()["count"] == 1
    assert admin_client.get(MEMBERSHIPS, {"search": "Bulk 07"}).json()["count"] == 1


def test_linking_on_record_creation(admin_client, make_user):
    user = make_user(membership=False)
    response = admin_client.post(
        MEMBERSHIPS,
        {
            "institutional_email": user.email,
            "full_name": "Late Record",
            "member_type": "FACULTY",
            "college": "COE",
        },
    )
    assert response.status_code == 201
    user.refresh_from_db()
    assert get_verified_attributes(user).member_type == "FACULTY"


def test_eligibility_follows_record_status(participant):
    assert get_verified_attributes(participant) is not None
    record = participant.membership
    record.status = "INACTIVE"
    record.save()
    participant.refresh_from_db()
    assert get_verified_attributes(participant) is None


# --- CSV import ---------------------------------------------------------------------


def imported_count() -> int:
    """Records created by imports (fixture users' own records are linked to accounts)."""
    return MembershipRecord.objects.filter(account__isnull=True).count()


GOOD_CSV = "\n".join(
    [
        HEADER,
        "alpha@cmu.edu.ph,Alon Kalaw,STUDENT,CAS,1,2024-0001,ACTIVE",
        "beta@cmu.edu.ph,Bituin Halili,student,cas,4,,",
        "gamma@cmu.edu.ph,Diwa Lacson,FACULTY,COE,,F-0003,ACTIVE",
    ]
)


def test_csv_dry_run_changes_nothing(admin_client):
    response = do_import(admin_client, GOOD_CSV, dry_run=True)
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["dry_run"] is True
    assert (body["created"], body["updated"], body["unchanged"], body["rejected"]) == (3, 0, 0, 0)
    assert imported_count() == 0
    assert AuditEvent.objects.filter(action="membership.import_previewed").count() == 1


def test_csv_import_is_idempotent(admin_client):
    first = do_import(admin_client, GOOD_CSV, dry_run=False).json()
    assert first["created"] == 3
    snapshot = list(MembershipRecord.objects.order_by("institutional_email").values())
    second = do_import(admin_client, GOOD_CSV, dry_run=False).json()
    assert (second["created"], second["updated"], second["unchanged"]) == (0, 0, 3)
    assert list(MembershipRecord.objects.order_by("institutional_email").values()) == snapshot


def test_csv_import_updates_changed_rows(admin_client):
    do_import(admin_client, GOOD_CSV, dry_run=False)
    changed = GOOD_CSV.replace(
        "alpha@cmu.edu.ph,Alon Kalaw,STUDENT,CAS,1", "alpha@cmu.edu.ph,Alon Kalaw,STUDENT,CAS,2"
    )
    # D-051: a differing row is flagged and left alone unless updates are confirmed.
    body = do_import(admin_client, changed, dry_run=False).json()
    assert (body["created"], body["skipped_updates"], body["unchanged"]) == (0, 1, 2)
    assert MembershipRecord.objects.get(institutional_email="alpha@cmu.edu.ph").year_level == 1
    response = admin_client.post(
        IMPORT,
        {"file": csv_file(changed), "dry_run": False, "apply_updates": True},
        format="multipart",
    )
    body = response.json()
    assert (body["created"], body["updated"], body["unchanged"]) == (0, 1, 2)
    assert MembershipRecord.objects.get(institutional_email="alpha@cmu.edu.ph").year_level == 2


def test_csv_malformed_rows_are_reported_and_skipped(admin_client):
    body = "\n".join(
        [
            HEADER,
            "ok@cmu.edu.ph,Okay Person,STUDENT,CAS,2,,",
            "bad@gmail.com,Wrong Domain,STUDENT,CAS,2,,",
            "nolevel@cmu.edu.ph,No Level,STUDENT,CAS,,,",
            "fac@cmu.edu.ph,Faculty With Level,FACULTY,CAS,3,,",
            "ghost@cmu.edu.ph,Ghost College,STUDENT,XYZ,1,,",
            "ok@cmu.edu.ph,Duplicate Row,STUDENT,CAS,2,,",
            "formula@cmu.edu.ph,=CMD|' /C calc'!A0,STUDENT,CAS,1,,",
            "extra@cmu.edu.ph,Extra Cell,STUDENT,CAS,1,,,surprise",
            "badtype@cmu.edu.ph,Bad Type,ALUMNI,CAS,1,,",
        ]
    )
    result = do_import(admin_client, body, dry_run=False).json()
    # The in-file duplicate (row 8) is an identity conflict; the rest are invalid.
    assert result["created"] == 1 and result["rejected"] == 7 and result["conflicts"] == 1
    assert sorted(e["row"] for e in result["errors"]) == [3, 4, 5, 6, 7, 8, 9, 10]
    assert imported_count() == 1
    assert not MembershipRecord.objects.filter(institutional_email="formula@cmu.edu.ph").exists()


def test_csv_error_report_neutralizes_formulas(admin_client):
    body = HEADER + "\n=1+1@cmu.edu.ph,Name,STUDENT,CAS,1,,"
    result = do_import(admin_client, body, dry_run=True).json()
    assert result["errors"][0]["institutional_email"].startswith("'=")


@pytest.mark.parametrize(
    ("body", "kwargs"),
    [
        (GOOD_CSV, {"name": "members.xlsx"}),
        (GOOD_CSV, {"content_type": "application/pdf"}),
        ("institutional_email,full_name\nx@cmu.edu.ph,X", {}),  # missing columns
        (HEADER + ",secret_column\n", {}),  # unknown column
        ("a,b\x00c", {}),
    ],
)
def test_csv_file_level_rejections(admin_client, body, kwargs):
    response = do_import(admin_client, body, dry_run=True, **kwargs)
    assert response.status_code == 400
    assert imported_count() == 0


def test_csv_non_utf8_rejected(admin_client):
    upload = SimpleUploadedFile(
        "m.csv", (HEADER + "\nñ").encode("latin-1"), content_type="text/csv"
    )
    response = admin_client.post(IMPORT, {"file": upload, "dry_run": True}, format="multipart")
    assert response.status_code == 400


@override_settings(UNIVOX_CSV_IMPORT={"MAX_BYTES": 200, "MAX_ROWS": 2})
def test_csv_size_and_row_limits(admin_client):
    too_big = do_import(admin_client, HEADER + "\n" + "x" * 300, dry_run=True)
    assert too_big.status_code == 400
    three_rows = HEADER + "".join(f"\nr{i}@cmu.edu.ph,R,STUDENT,CAS,1,," for i in range(3))
    assert len(three_rows) < 200
    too_many = do_import(admin_client, three_rows, dry_run=True)
    assert too_many.status_code == 400
    assert imported_count() == 0


def test_csv_bom_is_accepted(admin_client):
    upload = SimpleUploadedFile("m.csv", ("﻿" + GOOD_CSV).encode("utf-8"), content_type="text/csv")
    response = admin_client.post(IMPORT, {"file": upload, "dry_run": True}, format="multipart")
    assert response.status_code == 200 and response.json()["created"] == 3


def test_only_admins_can_import_or_edit(client_for, participant, college):
    client = client_for(participant)
    assert do_import(client, GOOD_CSV, dry_run=False).status_code == 403
    assert client.get(MEMBERSHIPS).status_code == 403
    assert client.post(COLLEGES, {"code": "Z", "name": "Z"}).status_code == 403
    assert MembershipRecord.objects.count() == 1  # only the participant's own record


# --- Synthetic demo data --------------------------------------------------------------


def test_seed_demo_data_is_idempotent_and_fictional():
    out = io.StringIO()
    call_command("seed_demo_data", "--students", "5", "--faculty", "2", stdout=out)
    call_command("seed_demo_data", "--students", "5", "--faculty", "2", stdout=out)
    assert MembershipRecord.objects.count() == 7
    assert College.objects.count() == 6
    assert all(r.institutional_email.startswith("demo.") for r in MembershipRecord.objects.all())


def test_seed_demo_accounts_requires_password():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed_demo_data", "--with-accounts", stdout=io.StringIO())


def test_seed_demo_accounts():
    call_command(
        "seed_demo_data",
        "--students",
        "1",
        "--faculty",
        "0",
        "--with-accounts",
        "--password",
        "Demo-Password-2026",
        stdout=io.StringIO(),
    )
    admin = User.objects.get(email="demo.admin@cmu.edu.ph")
    assert admin.is_administrator and admin.check_password("Demo-Password-2026")
    participant = User.objects.get(email="demo.participant@cmu.edu.ph")
    assert get_verified_attributes(participant).year_level == 3
