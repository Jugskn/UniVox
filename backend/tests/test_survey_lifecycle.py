"""M2.5: publication, scheduling, activation, closure, removal and the scheduler command."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.organizations.services import revoke_accreditation
from apps.surveys import services
from apps.surveys.models import CloseKind, Survey, SurveyRemoval, SurveyStatus
from tests.survey_support import (
    add_question,
    closed,
    make_draft,
    published,
    ready_draft,
    scheduled,
)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/creator/surveys/"
ADMIN = "/api/v1/admin/surveys/"


def post(env, role, url, body=None):
    return env.client(role).post(url, body or {}, format="json")


def events(action, survey):
    return AuditEvent.objects.filter(action=action, target_id=str(survey.pk))


# --- Publication ----------------------------------------------------------------------------


def test_publish_immediately(survey_env):
    survey = ready_draft(survey_env.org, survey_env.creator)
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/publish/")
    assert res.status_code == 200, res.content
    data = res.json()
    assert data["status"] == "ACTIVE"
    assert data["published_at"] and data["activated_at"] and data["starts_at"]
    assert events("survey.published", survey).get().payload["mode"] == "immediate"


def test_past_start_publishes_immediately(survey_env):
    survey = ready_draft(
        survey_env.org, survey_env.creator, starts_at=timezone.now() - timedelta(days=1)
    )
    data = post(survey_env, "creator", f"{BASE}{survey.pk}/publish/").json()
    assert data["status"] == "ACTIVE"
    survey.refresh_from_db()
    assert survey.starts_at >= survey.published_at - timedelta(seconds=1)


def test_publish_with_future_start_schedules(survey_env):
    start = timezone.now() + timedelta(days=3)
    survey = ready_draft(survey_env.org, survey_env.creator, starts_at=start)
    data = post(survey_env, "creator", f"{BASE}{survey.pk}/publish/").json()
    assert data["status"] == "SCHEDULED"
    assert data["activated_at"] is None
    assert events("survey.published", survey).get().payload["mode"] == "scheduled"


def test_publish_refuses_an_unready_draft(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    add_question(survey, options=("Lonely",))
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/publish/")
    assert res.status_code == 400
    error = res.json()["error"]
    assert error["code"] == "survey_not_ready"
    assert [i["code"] for i in error["details"]["issues"]] == ["too_few_options"]
    survey.refresh_from_db()
    assert survey.status == SurveyStatus.DRAFT
    assert not events("survey.published", survey).exists()


def test_publish_requires_accreditation(survey_env):
    survey = ready_draft(survey_env.org, survey_env.creator)
    revoke_accreditation(actor=survey_env.admin, organization_id=survey_env.org.pk, reason="r")
    # Revocation ended the assignment, so the creator has no access at all.
    assert post(survey_env, "creator", f"{BASE}{survey.pk}/publish/").status_code == 403
    check = services.readiness(Survey.objects.get(pk=survey.pk))
    assert "organization_not_accredited" in {i["code"] for i in check.issues}


def test_publish_twice_is_a_conflict(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/publish/")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "invalid_transition"


def test_only_creators_publish(survey_env):
    survey = ready_draft(survey_env.org, survey_env.creator)
    assert post(survey_env, "participant", f"{BASE}{survey.pk}/publish/").status_code == 403
    assert post(survey_env, "admin", f"{BASE}{survey.pk}/publish/").status_code == 403
    assert post(survey_env, "anonymous", f"{BASE}{survey.pk}/publish/").status_code == 401


# --- Unschedule and close ---------------------------------------------------------------------


def test_unschedule_returns_to_draft(survey_env):
    survey = scheduled(survey_env.org, survey_env.creator)
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/unschedule/")
    assert res.status_code == 200
    assert res.json()["status"] == "DRAFT"
    assert res.json()["published_at"] is None
    assert events("survey.unscheduled", survey).count() == 1
    # It is a draft again: editable and re-publishable.
    patch = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/", {"title": "Again"}, format="json"
    )
    assert patch.status_code == 200


def test_unschedule_after_start_is_refused(survey_env):
    survey = scheduled(survey_env.org, survey_env.creator)
    Survey.objects.filter(pk=survey.pk).update(starts_at=timezone.now() - timedelta(minutes=1))
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/unschedule/")
    assert res.status_code == 409
    survey.refresh_from_db()
    # The refused request rolled back; reads already treat it as open, the scheduler persists.
    assert survey.effective_status() == SurveyStatus.ACTIVE


def test_manual_close_is_idempotent(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    first = post(survey_env, "creator", f"{BASE}{survey.pk}/close/")
    assert first.status_code == 200
    assert first.json()["status"] == "CLOSED"
    assert first.json()["close_kind"] == "MANUAL"
    second = post(survey_env, "creator", f"{BASE}{survey.pk}/close/")
    assert second.status_code == 200
    assert second.json()["closed_at"] == first.json()["closed_at"]
    assert events("survey.closed", survey).count() == 1


@pytest.mark.parametrize("maker", [make_draft, scheduled])
def test_close_requires_an_active_survey(survey_env, maker):
    survey = maker(survey_env.org, survey_env.creator)
    res = post(survey_env, "creator", f"{BASE}{survey.pk}/close/")
    assert res.status_code == 409


def test_administrator_can_close(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    res = post(survey_env, "admin", f"{ADMIN}{survey.pk}/close/")
    assert res.status_code == 200
    assert res.json()["status"] == "CLOSED"
    assert events("survey.closed", survey).get().payload["by_administrator"] is True


def test_closed_survey_allows_only_description_and_alt_text(survey_env):
    survey = closed(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    later = (timezone.now() + timedelta(days=1)).isoformat()
    assert client.patch(f"{BASE}{survey.pk}/", {"ends_at": later}, format="json").status_code == 409
    assert (
        client.patch(f"{BASE}{survey.pk}/", {"description": "Thanks"}, format="json").status_code
        == 200
    )


# --- Scheduler ------------------------------------------------------------------------------


def run_scheduler(*args) -> str:
    out = io.StringIO()
    call_command("run_survey_lifecycle", *args, stdout=out)
    return out.getvalue()


def test_scheduler_activates_and_closes_once(survey_env):
    now = timezone.now()
    due_start = scheduled(survey_env.org, survey_env.creator)
    Survey.objects.filter(pk=due_start.pk).update(starts_at=now - timedelta(minutes=5))
    due_end = published(survey_env.org, survey_env.creator, ends_at=now + timedelta(hours=1))
    Survey.objects.filter(pk=due_end.pk).update(
        starts_at=now - timedelta(hours=2),
        activated_at=now - timedelta(hours=2),
        ends_at=now - timedelta(minutes=1),
    )
    future = scheduled(survey_env.org, survey_env.creator)

    dry = run_scheduler("--dry-run")
    assert "due activations 1, due closures 1" in dry
    assert Survey.objects.get(pk=due_start.pk).status == SurveyStatus.SCHEDULED

    assert "activated 1, closed 1" in run_scheduler()
    due_start.refresh_from_db()
    due_end.refresh_from_db()
    assert due_start.status == SurveyStatus.ACTIVE
    assert due_start.activated_at == due_start.starts_at
    assert due_end.status == SurveyStatus.CLOSED
    assert due_end.close_kind == CloseKind.SCHEDULED
    assert due_end.closed_at == due_end.ends_at
    assert Survey.objects.get(pk=future.pk).status == SurveyStatus.SCHEDULED
    activated = events("survey.activated", due_start).get()
    assert activated.actor_id is None
    assert activated.payload["source"] == "scheduler"

    assert "activated 0, closed 0" in run_scheduler()  # idempotent
    assert events("survey.activated", due_start).count() == 1


def test_scheduler_catches_up_a_survey_that_missed_both(survey_env):
    now = timezone.now()
    survey = scheduled(survey_env.org, survey_env.creator, ends_at=now + timedelta(days=5))
    Survey.objects.filter(pk=survey.pk).update(
        starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1)
    )
    assert "activated 1, closed 1" in run_scheduler()
    survey.refresh_from_db()
    assert survey.status == SurveyStatus.CLOSED
    assert survey.activated_at < survey.closed_at


def test_effective_status_does_not_wait_for_the_scheduler(survey_env):
    now = timezone.now()
    survey = published(survey_env.org, survey_env.creator, ends_at=now + timedelta(hours=1))
    Survey.objects.filter(pk=survey.pk).update(
        starts_at=now - timedelta(hours=2),
        activated_at=now - timedelta(hours=2),
        ends_at=now - timedelta(seconds=1),
    )
    survey.refresh_from_db()
    assert survey.status == SurveyStatus.ACTIVE
    assert survey.effective_status() == SurveyStatus.CLOSED
    assert survey.accepts_responses() is False
    data = survey_env.client("anonymous").get(f"/api/v1/surveys/{survey.pk}/").json()
    assert data["status"] == "CLOSED"
    assert data["accepting_responses"] is False


def test_scheduled_activation_is_unaffected_by_revocation(survey_env):
    survey = scheduled(survey_env.org, survey_env.creator)
    revoke_accreditation(actor=survey_env.admin, organization_id=survey_env.org.pk, reason="r")
    Survey.objects.filter(pk=survey.pk).update(starts_at=timezone.now() - timedelta(minutes=1))
    run_scheduler()
    survey.refresh_from_db()
    assert survey.status == SurveyStatus.ACTIVE  # documented default; admins can remove it


# --- Administrative removal -----------------------------------------------------------------


@pytest.mark.parametrize("maker", [scheduled, published, closed])
def test_admin_removes_published_survey(survey_env, maker):
    survey = maker(survey_env.org, survey_env.creator)
    before = survey.status
    res = post(
        survey_env,
        "admin",
        f"{ADMIN}{survey.pk}/remove/",
        {"reason_category": "MISLEADING", "note": "Reported by several members."},
    )
    assert res.status_code == 200, res.content
    assert res.json()["status"] == "REMOVED"
    record = SurveyRemoval.objects.get(survey=survey)
    assert record.reason_category == "MISLEADING"
    assert record.status_before_removal == before
    assert record.retain_until.year == record.removed_at.year + 4
    # D-028: the long-lived record holds no administrator identity or free text.
    assert {f.name for f in SurveyRemoval._meta.fields} == {
        "id",
        "survey",
        "removed_at",
        "reason_category",
        "status_before_removal",
        "retain_until",
    }
    event = events("survey.removed", survey).get()
    assert event.actor_id == survey_env.admin.pk
    assert event.payload["note"] == "Reported by several members."


def test_removal_is_terminal(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    body = {"reason_category": "SPAM", "note": "dup"}
    assert post(survey_env, "admin", f"{ADMIN}{survey.pk}/remove/", body).status_code == 200
    assert post(survey_env, "admin", f"{ADMIN}{survey.pk}/remove/", body).status_code == 409
    client = survey_env.client("creator")
    for res in (
        client.post(f"{BASE}{survey.pk}/close/", format="json"),
        client.post(f"{BASE}{survey.pk}/publish/", format="json"),
        client.post(f"{BASE}{survey.pk}/unschedule/", format="json"),
        client.patch(f"{BASE}{survey.pk}/", {"description": "x"}, format="json"),
        client.delete(f"{BASE}{survey.pk}/cover/"),
        client.delete(f"{BASE}{survey.pk}/"),
    ):
        assert res.status_code == 409, res.content
    view = client.get(f"{BASE}{survey.pk}/").json()
    assert view["status"] == "REMOVED"
    assert view["removal"]["reason_category"] == "SPAM"
    assert "note" not in view["removal"]


def test_drafts_cannot_be_removed(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = post(
        survey_env, "admin", f"{ADMIN}{survey.pk}/remove/", {"reason_category": "SPAM", "note": "x"}
    )
    assert res.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"reason_category": "SPAM"},
        {"reason_category": "NOPE", "note": "x"},
        {"reason_category": "SPAM", "note": "   "},
    ],
)
def test_removal_needs_a_category_and_documented_reason(survey_env, body):
    survey = published(survey_env.org, survey_env.creator)
    assert post(survey_env, "admin", f"{ADMIN}{survey.pk}/remove/", body).status_code == 400


def test_creators_cannot_remove(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    res = post(
        survey_env,
        "creator",
        f"{ADMIN}{survey.pk}/remove/",
        {"reason_category": "SPAM", "note": "x"},
    )
    assert res.status_code == 403
    with pytest.raises(Exception, match="permission"):
        services.remove(
            actor=survey_env.creator, survey_id=survey.pk, reason_category="SPAM", note="x"
        )


def test_removal_history_endpoint(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    services.remove(actor=survey_env.admin, survey_id=survey.pk, reason_category="SPAM", note="x")
    data = survey_env.client("admin").get("/api/v1/admin/survey-removals/").json()
    assert data["count"] == 1
    item = data["results"][0]
    assert item["survey"] == str(survey.pk)
    assert set(item) == {
        "id",
        "survey",
        "survey_title",
        "removed_at",
        "reason_category",
        "status_before_removal",
        "retain_until",
    }


def test_db_rejects_inconsistent_lifecycle_rows(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    with pytest.raises(IntegrityError), transaction.atomic():
        Survey.objects.filter(pk=survey.pk).update(status=SurveyStatus.REMOVED)  # no removed_at
    with pytest.raises(IntegrityError), transaction.atomic():
        Survey.objects.filter(pk=survey.pk).update(status=SurveyStatus.CLOSED)  # no closed_at


# --- Real commits: the deferred position constraint is checked at COMMIT ----------------------


@pytest.mark.django_db(transaction=True)
def test_reorder_commits_with_the_deferred_constraint(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    a, b, c = (add_question(survey) for _ in range(3))
    res = survey_env.client("creator").post(
        f"{BASE}{survey.pk}/questions/reorder/",
        {"question_ids": [str(c.pk), str(b.pk), str(a.pk)]},
        format="json",
    )
    assert res.status_code == 200
    question = survey.questions.get(pk=a.pk)
    options = [str(o.pk) for o in question.options.order_by("position")]
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/questions/{a.pk}/",
        {"options": [{"id": options[1], "label": "Yes"}, {"id": options[0], "label": "No"}]},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert [o["label"] for o in res.json()["options"]] == ["Yes", "No"]
    assert list(survey.questions.order_by("position").values_list("pk", flat=True)) == [
        c.pk,
        b.pk,
        a.pk,
    ]
