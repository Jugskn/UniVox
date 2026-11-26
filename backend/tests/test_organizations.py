"""M1.5: accreditation request lifecycle, creator assignment, revocation, history, audit."""

import pytest
from django.db import IntegrityError, transaction

from apps.audit.models import AuditEvent
from apps.organizations.models import (
    AccreditationRequest,
    Organization,
    OrganizationRepresentative,
)
from apps.organizations.permissions import is_active_creator

pytestmark = pytest.mark.django_db

REQUESTS = "/api/v1/accreditation-requests/"
ADMIN_REQUESTS = "/api/v1/admin/accreditation-requests/"
ADMIN_ORGS = "/api/v1/admin/organizations/"
ADMIN_REPS = "/api/v1/admin/representatives/"
ORGS = "/api/v1/organizations/"
ME = "/api/v1/auth/me"


def submit(client, name="Society of Young Scientists", ref="ACC-2026-001", acronym="SYS"):
    return client.post(
        REQUESTS, {"proposed_name": name, "proposed_acronym": acronym, "reference_number": ref}
    )


@pytest.fixture
def member(make_user):
    return make_user()


@pytest.fixture
def admin(make_user):
    return make_user(admin=True)


@pytest.fixture
def second_admin(make_user):
    return make_user(admin=True)


def approve(client, req_id, reason="Documents verified"):
    return client.post(f"{ADMIN_REQUESTS}{req_id}/approve/", {"reason": reason})


def accredited_org(client_for, member, admin, **kwargs):
    req = submit(client_for(member), **kwargs).json()
    approve(client_for(admin), req["id"])
    return Organization.objects.get(name=kwargs.get("name", "Society of Young Scientists"))


# --- Request lifecycle ----------------------------------------------------------------


def test_member_submits_and_admin_approves(client_for, member, admin):
    created = submit(client_for(member))
    assert created.status_code == 201, created.content
    body = created.json()
    assert body["status"] == "PENDING" and body["organization"] is None
    approved = approve(client_for(admin), body["id"])
    assert approved.status_code == 200
    data = approved.json()
    assert data["status"] == "APPROVED" and data["reviewed_by"] == str(admin.pk)
    org = Organization.objects.get(pk=data["organization"])
    assert org.is_accredited and org.accreditation_reference == "ACC-2026-001"
    # Approval does not grant creator access by itself.
    assert not is_active_creator(member, org)
    assert AuditEvent.objects.filter(action="accreditation.approved", actor=admin).exists()
    # The requester sees the decision, but not the reviewer's identity.
    mine = client_for(member).get(f"{REQUESTS}{body['id']}/").json()
    assert mine["status"] == "APPROVED" and "reviewed_by" not in mine


def test_reject_requires_reason_and_records_it(client_for, member, admin):
    req = submit(client_for(member)).json()
    assert client_for(admin).post(f"{ADMIN_REQUESTS}{req['id']}/reject/", {}).status_code == 400
    rejected = client_for(admin).post(
        f"{ADMIN_REQUESTS}{req['id']}/reject/", {"reason": "Reference not found"}
    )
    assert rejected.status_code == 200
    assert rejected.json()["decision_reason"] == "Reference not found"
    assert not Organization.objects.exists()
    # Decided requests cannot be decided again.
    assert approve(client_for(admin), req["id"]).status_code == 409


def test_no_self_approval(client_for, admin, second_admin):
    req = submit(client_for(admin)).json()
    response = approve(client_for(admin), req["id"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "self_review_forbidden"
    reject = client_for(admin).post(f"{ADMIN_REQUESTS}{req['id']}/reject/", {"reason": "x"})
    assert reject.status_code == 403
    assert approve(client_for(second_admin), req["id"]).status_code == 200


def test_self_review_blocked_by_database_constraint(member):
    req = AccreditationRequest.objects.create(
        proposed_name="X", reference_number="R-1", requested_by=member
    )
    req.status = "APPROVED"
    req.reviewed_by = member
    from django.utils import timezone

    req.reviewed_at = timezone.now()
    req.decision_reason = "self"
    with pytest.raises(IntegrityError), transaction.atomic():
        req.save()


def test_duplicate_pending_requests_rejected(client_for, member, make_user):
    assert submit(client_for(member)).status_code == 201
    other = make_user()
    same_name = submit(client_for(other), name="society of young SCIENTISTS", ref="ACC-OTHER")
    assert same_name.status_code == 409
    same_ref = submit(client_for(other), name="Different Org", ref="ACC-2026-001")
    assert same_ref.status_code == 409
    assert AccreditationRequest.objects.count() == 1


def test_cannot_request_already_accredited_org(client_for, member, admin, make_user):
    accredited_org(client_for, member, admin)
    again = submit(client_for(make_user()), ref="ACC-NEW")
    assert again.status_code == 400


def test_withdraw_own_pending_request(client_for, member, make_user):
    req = submit(client_for(member)).json()
    other = make_user()
    assert client_for(other).post(f"{REQUESTS}{req['id']}/withdraw/").status_code == 404
    withdrawn = client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/")
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "WITHDRAWN"
    assert client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/").status_code == 409
    # The name is free again for a new request.
    assert submit(client_for(member), ref="ACC-2026-002").status_code == 201


def test_requests_are_private_to_their_requester(client_for, member, make_user):
    submit(client_for(member))
    other = client_for(make_user())
    assert other.get(REQUESTS).json()["count"] == 0


def test_member_without_active_record_cannot_request(client_for, make_user):
    user = make_user(membership=False)
    assert submit(client_for(user)).status_code == 403


@pytest.mark.parametrize("ref", ["=HYPERLINK()", "has space", ""])
def test_reference_number_validation(client_for, member, ref):
    assert submit(client_for(member), ref=ref).status_code == 400


# --- Creator assignment ----------------------------------------------------------------


def test_admin_assigns_and_ends_creator_access(client_for, member, admin):
    org = accredited_org(client_for, member, admin)
    assigned = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "Officer"}
    )
    assert assigned.status_code == 201, assigned.content
    me = client_for(member).get(ME).json()
    assert "SURVEY_CREATOR" in me["roles"]
    assert me["creator_organizations"][0]["id"] == str(org.pk)

    duplicate = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "again"}
    )
    assert duplicate.status_code == 409

    rep_id = assigned.json()["id"]
    ended = client_for(admin).post(f"{ADMIN_REPS}{rep_id}/end/", {"reason": "Term ended"})
    assert ended.status_code == 200 and ended.json()["is_active"] is False
    assert "SURVEY_CREATOR" not in client_for(member).get(ME).json()["roles"]
    # History is kept, and the member can be assigned again later.
    again = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "Re-elected"}
    )
    assert again.status_code == 201
    history = client_for(admin).get(ADMIN_REPS, {"user": str(member.pk)}).json()
    assert history["count"] == 2
    assert client_for(admin).get(ADMIN_REPS, {"active": "true"}).json()["count"] == 1
    actions = AuditEvent.objects.filter(action__startswith="representative.").values_list(
        "action", flat=True
    )
    assert sorted(actions) == ["representative.assigned"] * 2 + ["representative.ended"]


def test_no_self_granted_creator_access(client_for, member, admin):
    org = accredited_org(client_for, member, admin)
    response = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(admin.pk), "reason": "me"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "self_assignment_forbidden"
    # And a member can never reach the assignment endpoint at all.
    blocked = client_for(member).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "me"}
    )
    assert blocked.status_code == 403
    assert not OrganizationRepresentative.objects.exists()


def test_self_assignment_blocked_by_database_constraint(member, admin):
    org = Organization.objects.create(name="Z", accreditation_reference="Z-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganizationRepresentative.objects.create(organization=org, user=admin, assigned_by=admin)


def test_assignment_requires_active_membership(client_for, member, admin, make_user):
    org = accredited_org(client_for, member, admin)
    no_record = make_user(membership=False)
    response = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(no_record.pk), "reason": "x"}
    )
    assert response.status_code == 400


def test_revocation_ends_creator_access_and_keeps_history(client_for, member, admin, make_user):
    org = accredited_org(client_for, member, admin)
    officer = make_user()
    for user in (member, officer):
        client_for(admin).post(
            f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(user.pk), "reason": "Officer"}
        )
    revoked = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/revoke-accreditation/", {"reason": "Lapsed accreditation"}
    )
    assert revoked.status_code == 200 and revoked.json()["status"] == "REVOKED"
    assert not OrganizationRepresentative.objects.active().exists()
    assert OrganizationRepresentative.objects.count() == 2
    assert all(
        r.end_reason.startswith("Accreditation revoked")
        for r in OrganizationRepresentative.objects.all()
    )
    assert "SURVEY_CREATOR" not in client_for(member).get(ME).json()["roles"]
    event = AuditEvent.objects.get(action="organization.accreditation_revoked")
    assert event.payload["assignments_ended"] == 2
    # Revoked organizations disappear from the member list and cannot get new creators.
    assert client_for(member).get(ORGS).json()["count"] == 0
    blocked = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "x"}
    )
    assert blocked.status_code == 400
    assert (
        client_for(admin)
        .post(f"{ADMIN_ORGS}{org.pk}/revoke-accreditation/", {"reason": "x"})
        .status_code
        == 409
    )


def test_reaccreditation_of_revoked_org(client_for, member, admin, make_user):
    org = accredited_org(client_for, member, admin)
    client_for(admin).post(f"{ADMIN_ORGS}{org.pk}/revoke-accreditation/", {"reason": "Lapsed"})
    # D-050: the original requester's approved request still blocks; a new officer renews.
    renewal = submit(client_for(make_user()), ref="ACC-2027-001")
    assert renewal.status_code == 201
    assert renewal.json()["organization"] == str(org.pk)
    assert approve(client_for(admin), renewal.json()["id"]).status_code == 200
    org.refresh_from_db()
    assert org.is_accredited and org.accreditation_reference == "ACC-2027-001"
    assert org.revoked_at is None
    assert Organization.objects.count() == 1
    assert AccreditationRequest.objects.filter(organization=org).count() == 2


def test_creator_sees_only_own_organization_team(client_for, member, admin, make_user):
    org = accredited_org(client_for, member, admin)
    other_org = accredited_org(client_for, make_user(), admin, name="Chess Club", ref="ACC-CHESS")
    client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "x"}
    )
    team = client_for(member).get(f"{ORGS}{org.pk}/representatives/")
    assert team.status_code == 200
    assert set(team.json()["results"][0]) == {"id", "display_name", "role", "start_at"}
    assert client_for(member).get(f"{ORGS}{other_org.pk}/representatives/").status_code == 403
    assert client_for(make_user()).get(f"{ORGS}{org.pk}/representatives/").status_code == 403


def test_admin_updates_organization_details(client_for, member, admin):
    org = accredited_org(client_for, member, admin)
    response = client_for(admin).patch(
        f"{ADMIN_ORGS}{org.pk}/", {"description": "Updated", "status": "REVOKED"}
    )
    assert response.status_code == 200
    org.refresh_from_db()
    assert org.description == "Updated" and org.is_accredited  # status is read-only
    assert client_for(admin).delete(f"{ADMIN_ORGS}{org.pk}/").status_code == 405
    assert AuditEvent.objects.filter(action="organization.updated").exists()


def test_every_decision_is_audited(client_for, member, admin, make_user):
    a = submit(client_for(member)).json()
    b = submit(client_for(make_user()), name="Other", ref="ACC-B").json()
    c = submit(client_for(make_user()), name="Third", ref="ACC-C").json()
    approve(client_for(admin), a["id"])
    client_for(admin).post(f"{ADMIN_REQUESTS}{b['id']}/reject/", {"reason": "No"})
    actions = list(
        AuditEvent.objects.filter(action__startswith="accreditation.").values_list(
            "action", flat=True
        )
    )
    assert actions.count("accreditation.requested") == 3
    assert "accreditation.approved" in actions and "accreditation.rejected" in actions
    assert c["status"] == "PENDING"
