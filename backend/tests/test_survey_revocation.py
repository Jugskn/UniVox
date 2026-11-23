"""D-032: revoking an organization's accreditation closes its active surveys and cancels its
scheduled ones, atomically and idempotently, without marking anything REMOVED."""

from __future__ import annotations

import io
from datetime import timedelta
from unittest import mock

import pytest
from django.core.management import call_command
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.audit.models import AuditEvent
from apps.common.exceptions import ConflictError
from apps.organizations.models import OrganizationStatus
from apps.organizations.services import revoke_accreditation
from apps.surveys import services
from apps.surveys.models import CloseKind, Survey, SurveyRemoval, SurveyStatus
from tests.survey_support import (
    add_question,
    assign_creator,
    closed,
    make_draft,
    make_org,
    published,
    scheduled,
)

pytestmark = pytest.mark.django_db


def revoke(env, **kw):
    return revoke_accreditation(
        actor=env.admin, organization_id=env.org.pk, reason="Accreditation lapsed", **kw
    )


def state(survey):
    survey.refresh_from_db()
    return survey.status


@pytest.fixture
def portfolio(survey_env):
    org, creator = survey_env.org, survey_env.creator
    removed = published(org, creator, title="Removed earlier")
    services.remove(actor=survey_env.admin, survey_id=removed.pk, reason_category="SPAM", note="x")
    return {
        "draft": make_draft(org, creator, title="Draft"),
        "scheduled": scheduled(org, creator, title="Scheduled"),
        "active": published(org, creator, title="Active"),
        "closed": closed(org, creator, title="Closed"),
        "removed": removed,
    }


def test_revocation_closes_active_and_cancels_scheduled(survey_env, portfolio):
    closed_before = Survey.objects.get(pk=portfolio["closed"].pk).closed_at
    revoke(survey_env)

    active = Survey.objects.get(pk=portfolio["active"].pk)
    assert active.status == SurveyStatus.CLOSED
    assert active.close_kind == CloseKind.REVOKED
    assert active.closed_at is not None

    cancelled = Survey.objects.get(pk=portfolio["scheduled"].pk)
    assert cancelled.status == SurveyStatus.DRAFT
    assert cancelled.published_at is None
    assert cancelled.starts_at is not None  # the planned schedule is kept as metadata

    # Untouched: drafts, already-closed and removed surveys keep their state and records.
    assert state(portfolio["draft"]) == SurveyStatus.DRAFT
    assert Survey.objects.get(pk=portfolio["closed"].pk).closed_at == closed_before
    assert state(portfolio["removed"]) == SurveyStatus.REMOVED
    assert SurveyRemoval.objects.filter(survey=portfolio["removed"]).count() == 1
    # Nothing is marked REMOVED by revocation.
    assert Survey.objects.filter(status=SurveyStatus.REMOVED).count() == 1


def test_revocation_is_audited(survey_env, portfolio):
    revoke(survey_env)
    org_event = AuditEvent.objects.get(action="organization.accreditation_revoked")
    assert org_event.payload["surveys_closed"] == 1
    assert org_event.payload["surveys_unscheduled"] == 1
    closed_event = AuditEvent.objects.get(
        action="survey.closed", target_id=str(portfolio["active"].pk)
    )
    assert closed_event.actor_id == survey_env.admin.pk
    assert closed_event.payload == {"kind": "REVOKED", "source": "accreditation_revoked"}
    unscheduled = AuditEvent.objects.get(
        action="survey.unscheduled", target_id=str(portfolio["scheduled"].pk)
    )
    assert unscheduled.payload == {"source": "accreditation_revoked"}
    # Earlier history is preserved.
    assert AuditEvent.objects.filter(
        action="survey.published", target_id=str(portfolio["active"].pk)
    ).exists()


def test_cancelled_surveys_cannot_activate_later(survey_env, portfolio):
    revoke(survey_env)
    cancelled = portfolio["scheduled"]
    Survey.objects.filter(pk=cancelled.pk).update(starts_at=timezone.now() - timedelta(hours=1))
    call_command("run_survey_lifecycle", stdout=io.StringIO())
    assert state(cancelled) == SurveyStatus.DRAFT
    assert Survey.objects.get(pk=cancelled.pk).effective_status() == SurveyStatus.DRAFT
    response = survey_env.client("anonymous").get(f"/api/v1/surveys/{cancelled.pk}/")
    assert response.status_code == 404


def test_revoked_organization_cannot_publish(survey_env, make_user, portfolio):
    revoke(survey_env)
    draft = Survey.objects.get(pk=portfolio["draft"].pk)
    add_question(draft)
    # Even a creator assignment created behind the API's back cannot publish.
    rogue = make_user()
    assign_creator(survey_env.org, rogue, survey_env.admin)
    with pytest.raises(PermissionDenied):
        services.publish(actor=rogue, survey_id=draft.pk)
    assert services.readiness(Survey.objects.get(pk=draft.pk)).issues[0]["code"] == (
        "organization_not_accredited"
    )
    assert state(draft) == SurveyStatus.DRAFT


def test_revoked_organization_cannot_create_surveys(survey_env):
    revoke(survey_env)
    survey_env.org.refresh_from_db()
    with pytest.raises(PermissionDenied):
        services.create_survey(
            actor=survey_env.creator, organization=survey_env.org, data={"title": "New"}
        )


def test_due_transitions_are_applied_first(survey_env):
    now = timezone.now()
    started = scheduled(survey_env.org, survey_env.creator)
    Survey.objects.filter(pk=started.pk).update(starts_at=now - timedelta(minutes=5))
    ended = published(survey_env.org, survey_env.creator, ends_at=now + timedelta(days=1))
    Survey.objects.filter(pk=ended.pk).update(
        starts_at=now - timedelta(hours=2),
        activated_at=now - timedelta(hours=2),
        ends_at=now - timedelta(minutes=1),
    )
    revoke(survey_env)
    started = Survey.objects.get(pk=started.pk)
    assert started.status == SurveyStatus.CLOSED  # it had opened, so it is closed, not cancelled
    assert started.close_kind == CloseKind.REVOKED
    ended = Survey.objects.get(pk=ended.pk)
    assert ended.close_kind == CloseKind.SCHEDULED  # it had already ended on schedule
    assert ended.closed_at == ended.ends_at


def test_revocation_is_idempotent(survey_env, portfolio):
    revoke(survey_env)
    snapshot = list(Survey.objects.order_by("pk").values_list("pk", "status", "closed_at"))
    events = AuditEvent.objects.count()
    with pytest.raises(ConflictError):
        revoke(survey_env)
    # The survey step alone is also a no-op on a second run.
    assert services.handle_organization_revoked(
        organization=survey_env.org, actor=survey_env.admin
    ) == {"closed": 0, "unscheduled": 0}
    assert list(Survey.objects.order_by("pk").values_list("pk", "status", "closed_at")) == snapshot
    assert AuditEvent.objects.count() == events


def test_revocation_is_atomic(survey_env, portfolio):
    with (
        mock.patch(
            "apps.surveys.services.handle_organization_revoked",
            side_effect=RuntimeError("boom"),
        ),
        pytest.raises(RuntimeError),
    ):
        revoke(survey_env)
    survey_env.org.refresh_from_db()
    assert survey_env.org.status == OrganizationStatus.ACCREDITED
    assert state(portfolio["active"]) == SurveyStatus.ACTIVE
    assert state(portfolio["scheduled"]) == SurveyStatus.SCHEDULED
    assert not AuditEvent.objects.filter(action="organization.accreditation_revoked").exists()


def test_other_organizations_are_unaffected(survey_env, make_user):
    other = make_org()
    other_creator = make_user()
    assign_creator(other, other_creator, survey_env.admin)
    theirs = published(other, other_creator)
    their_schedule = scheduled(other, other_creator)
    published(survey_env.org, survey_env.creator)
    revoke(survey_env)
    assert state(theirs) == SurveyStatus.ACTIVE
    assert state(their_schedule) == SurveyStatus.SCHEDULED


def test_reaccreditation_allows_publishing_again(survey_env, make_user, portfolio):
    from apps.organizations.models import AccreditationRequest
    from apps.organizations.services import approve_request

    revoke(survey_env)
    requester = make_user()
    req = AccreditationRequest.objects.create(
        organization=survey_env.org,
        proposed_name=survey_env.org.name,
        reference_number="ACC-RENEW",
        requested_by=requester,
    )
    approve_request(reviewer=survey_env.admin, request_id=req.pk, reason="renewed")
    assign_creator(survey_env.org, survey_env.creator, survey_env.admin)
    survey = services.publish(actor=survey_env.creator, survey_id=portfolio["scheduled"].pk)
    assert survey.status in (SurveyStatus.SCHEDULED, SurveyStatus.ACTIVE)


def test_revocation_through_the_admin_api(survey_env, portfolio):
    org = survey_env.org
    response = survey_env.client("admin").post(
        f"/api/v1/admin/organizations/{org.pk}/revoke-accreditation/",
        {"reason": "lapsed"},
        format="json",
    )
    assert response.status_code == 200
    assert state(portfolio["active"]) == SurveyStatus.CLOSED
    assert state(portfolio["scheduled"]) == SurveyStatus.DRAFT
