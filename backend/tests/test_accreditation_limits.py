"""D-050: one blocking accreditation request per account, withdrawal, submission throttling."""

import threading

import pytest
from django.db import IntegrityError, connection, transaction

from apps.accounts.models import User
from apps.accounts.throttles import UserScopedThrottle
from apps.audit.models import AuditEvent
from apps.organizations import services
from apps.organizations.models import AccreditationRequest, Organization
from apps.organizations.views import AccreditationIPThrottle

pytestmark = pytest.mark.django_db

REQUESTS = "/api/v1/accreditation-requests/"
ADMIN_REQUESTS = "/api/v1/admin/accreditation-requests/"
ADMIN_ORGS = "/api/v1/admin/organizations/"


def submit(client, name="Society of Young Scientists", ref="ACC-2026-001"):
    return client.post(REQUESTS, {"proposed_name": name, "reference_number": ref})


@pytest.fixture
def member(make_user):
    return make_user()


@pytest.fixture
def admin(make_user):
    return make_user(admin=True)


def decide(client, req_id, verb, reason="Checked against the office list"):
    return client.post(f"{ADMIN_REQUESTS}{req_id}/{verb}/", {"reason": reason})


def test_first_request_succeeds(client_for, member):
    response = submit(client_for(member))
    assert response.status_code == 201 and response.json()["status"] == "PENDING"


def test_pending_request_blocks_any_other_submission(client_for, member):
    assert submit(client_for(member)).status_code == 201
    # A different organization name and reference number changes nothing.
    again = submit(client_for(member), name="Chess Club", ref="ACC-CHESS")
    assert again.status_code == 409
    body = again.json()["error"]
    assert body["code"] == "accreditation_request_exists"
    assert "pending" in body["message"] and "withdraw" in body["message"]
    assert AccreditationRequest.objects.filter(requested_by=member).count() == 1


def test_approved_request_blocks_even_after_revocation(client_for, member, admin):
    req = submit(client_for(member)).json()
    assert decide(client_for(admin), req["id"], "approve").status_code == 200
    blocked = submit(client_for(member), name="Chess Club", ref="ACC-CHESS")
    assert blocked.status_code == 409 and "approved" in blocked.json()["error"]["message"]

    org = Organization.objects.get(name="Society of Young Scientists")
    client_for(admin).post(f"{ADMIN_ORGS}{org.pk}/revoke-accreditation/", {"reason": "Lapsed"})
    assert AccreditationRequest.objects.get(pk=req["id"]).status == "APPROVED"  # not reinterpreted
    assert submit(client_for(member), name="Chess Club", ref="ACC-CHESS").status_code == 409


def test_rejected_request_permits_a_new_one_and_stays_in_history(client_for, member, admin):
    req = submit(client_for(member)).json()
    rejected = decide(client_for(admin), req["id"], "reject", "Reference not on file")
    assert rejected.status_code == 200
    again = submit(client_for(member), ref="ACC-2026-002")
    assert again.status_code == 201
    statuses = sorted(r["status"] for r in client_for(member).get(REQUESTS).json()["results"])
    assert statuses == ["PENDING", "REJECTED"]


def test_withdrawn_request_permits_a_new_one(client_for, member):
    req = submit(client_for(member)).json()
    withdrawn = client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/")
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "WITHDRAWN" and withdrawn.json()["withdrawn_at"]
    assert AuditEvent.objects.filter(action="accreditation.withdrawn", actor=member).exists()
    assert submit(client_for(member), ref="ACC-2026-002").status_code == 201


def test_only_the_owner_withdraws_and_only_while_pending(client_for, member, admin, make_user):
    req = submit(client_for(member)).json()
    assert client_for(make_user()).post(f"{REQUESTS}{req['id']}/withdraw/").status_code == 404
    assert client_for(admin).post(f"{REQUESTS}{req['id']}/withdraw/").status_code == 404
    decide(client_for(admin), req["id"], "approve")
    assert client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/").status_code == 409

    other = make_user()
    rejected = submit(client_for(other), name="Chess Club", ref="ACC-CHESS").json()
    decide(client_for(admin), rejected["id"], "reject")
    assert client_for(other).post(f"{REQUESTS}{rejected['id']}/withdraw/").status_code == 409


def test_withdrawn_request_cannot_be_approved_or_rejected(client_for, member, admin):
    req = submit(client_for(member)).json()
    client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/")
    assert decide(client_for(admin), req["id"], "approve").status_code == 409
    assert decide(client_for(admin), req["id"], "reject").status_code == 409
    pending = client_for(admin).get(ADMIN_REQUESTS, {"status": "PENDING"}).json()
    assert pending["count"] == 0  # withdrawn requests never inflate the review queue
    history = client_for(admin).get(ADMIN_REQUESTS).json()
    assert [r["status"] for r in history["results"]] == ["WITHDRAWN"]


def test_withdrawal_leaves_organizations_and_creator_access_alone(client_for, member, admin):
    org = Organization.objects.create(name="Guild", accreditation_reference="G-1")
    client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "x"}
    )
    req = submit(client_for(member), name="Another Guild", ref="G-2").json()
    client_for(member).post(f"{REQUESTS}{req['id']}/withdraw/")
    org.refresh_from_db()
    assert org.is_accredited and org.representatives.active().filter(user=member).exists()


def test_database_constraint_is_the_backstop(member):
    AccreditationRequest.objects.create(
        proposed_name="One", reference_number="R-1", requested_by=member
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AccreditationRequest.objects.create(
            proposed_name="Two", reference_number="R-2", requested_by=member
        )


def test_submission_attempts_are_throttled_per_account(client_for, member, monkeypatch):
    rates = {**UserScopedThrottle.THROTTLE_RATES, "accreditation_user": "5/hour"}
    monkeypatch.setattr(UserScopedThrottle, "THROTTLE_RATES", rates)
    client = client_for(member)
    codes = []
    for i in range(6):  # submit, withdraw, resubmit...
        response = submit(client, ref=f"ACC-{i}")
        codes.append(response.status_code)
        if response.status_code == 201:
            client.post(f"{REQUESTS}{response.json()['id']}/withdraw/")
    assert codes == [201, 201, 201, 201, 201, 429]
    body = submit(client, ref="ACC-9").json()["error"]
    assert body["code"] == "throttled" and body["details"]["retry_after_seconds"] > 0
    # Reading and withdrawing stay available.
    assert client.get(REQUESTS).status_code == 200


def test_submission_attempts_are_throttled_per_ip(client_for, make_user, monkeypatch):
    rates = {**AccreditationIPThrottle.THROTTLE_RATES, "accreditation_ip": "2/hour"}
    monkeypatch.setattr(AccreditationIPThrottle, "THROTTLE_RATES", rates)
    codes = [
        submit(client_for(make_user()), name=f"Org {i}", ref=f"ACC-{i}").status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_approval_and_creator_assignment_still_work(client_for, member, admin):
    req = submit(client_for(member)).json()
    approved = decide(client_for(admin), req["id"], "approve")
    assert approved.status_code == 200
    org = Organization.objects.get(pk=approved.json()["organization"])
    assigned = client_for(admin).post(
        f"{ADMIN_ORGS}{org.pk}/representatives/", {"user": str(member.pk), "reason": "Rep"}
    )
    assert assigned.status_code == 201


# --- Real concurrency ---------------------------------------------------------------------


def _race(n, fn):
    barrier = threading.Barrier(n)
    outcomes = []

    def run(i):
        try:
            barrier.wait()
            outcomes.append(fn(i))
        except Exception as exc:  # the outcome is what is asserted
            outcomes.append(type(exc).__name__)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return outcomes


@pytest.mark.django_db(transaction=True)
def test_concurrent_submissions_create_exactly_one(make_user):
    member = make_user()

    def attempt(i):
        services.submit_request(
            user=User.objects.get(pk=member.pk),
            data={"proposed_name": f"Org {i}", "reference_number": f"REF-{i}"},
        )
        return "ok"

    outcomes = _race(4, attempt)
    assert sorted(outcomes) == ["AccreditationRequestExists"] * 3 + ["ok"]
    assert AccreditationRequest.objects.filter(requested_by=member).count() == 1


@pytest.mark.django_db(transaction=True)
def test_withdrawal_racing_approval_has_one_winner(make_user):
    member, admin = make_user(), make_user(admin=True)
    req = services.submit_request(
        user=member, data={"proposed_name": "Race Org", "reference_number": "RACE-1"}
    )

    def act(i):
        if i == 0:
            services.withdraw_request(user=User.objects.get(pk=member.pk), request_id=req.pk)
            return "withdrawn"
        services.approve_request(
            reviewer=User.objects.get(pk=admin.pk), request_id=req.pk, reason="ok"
        )
        return "approved"

    outcomes = _race(2, act)
    assert "ConflictError" in outcomes and len(set(outcomes)) == 2
    req.refresh_from_db()
    assert req.status in ("WITHDRAWN", "APPROVED")
    assert Organization.objects.count() == (1 if req.status == "APPROVED" else 0)
