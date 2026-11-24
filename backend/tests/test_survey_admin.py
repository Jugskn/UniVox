"""M2.8 oversight, D-027 withdrawal compatibility, D-013 retention and Phase 2 demo data."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.privacy.withdrawal import withdraw_account
from apps.surveys import services
from apps.surveys.models import Survey, SurveyStatus
from tests.survey_support import (
    assign_creator,
    closed,
    make_draft,
    make_org,
    published,
    scheduled,
)

pytestmark = pytest.mark.django_db

ADMIN = "/api/v1/admin/surveys/"


def test_admin_lists_every_survey_across_organizations(survey_env, make_user):
    other_org = make_org()
    other_creator = make_user()
    assign_creator(other_org, other_creator, survey_env.admin)
    draft = make_draft(other_org, other_creator)
    live = published(survey_env.org, survey_env.creator)
    client = survey_env.client("admin")
    listing = client.get(ADMIN).json()
    assert {item["id"] for item in listing["results"]} == {str(draft.pk), str(live.pk)}
    assert client.get(ADMIN, {"status": "DRAFT"}).json()["count"] == 1
    assert client.get(ADMIN, {"organization": str(other_org.pk)}).json()["count"] == 1
    detail = client.get(f"{ADMIN}{draft.pk}/").json()
    assert detail["created_by"] == str(other_creator.pk)
    assert detail["archive_until"] is None
    assert detail["removal_record"] is None


def test_admin_detail_shows_archive_and_removal_metadata(survey_env):
    done = closed(survey_env.org, survey_env.creator)
    data = survey_env.client("admin").get(f"{ADMIN}{done.pk}/").json()
    done.refresh_from_db()
    assert data["archive_until"].startswith(str(done.closed_at.year + 4))
    services.remove(actor=survey_env.admin, survey_id=done.pk, reason_category="OTHER", note="x")
    data = survey_env.client("admin").get(f"{ADMIN}{done.pk}/").json()
    assert data["removal_record"]["reason_category"] == "OTHER"
    assert data["removal_record"]["status_before_removal"] == "CLOSED"


def test_admin_survey_endpoints_are_read_only(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    client = survey_env.client("admin")
    assert client.patch(f"{ADMIN}{survey.pk}/", {"title": "x"}, format="json").status_code == 405
    assert client.delete(f"{ADMIN}{survey.pk}/").status_code == 405
    assert client.post(ADMIN, {"title": "x"}, format="json").status_code == 405


def test_admin_actions_are_audited_with_minimal_payloads(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    services.remove(actor=survey_env.admin, survey_id=survey.pk, reason_category="SPAM", note="n")
    survey_events = AuditEvent.objects.filter(target_id=str(survey.pk)).order_by("id")
    assert [e.action for e in survey_events] == [
        "survey.published",
        "survey.removed",
    ]
    for event in survey_events:
        payload = str(event.payload)
        assert survey.title not in payload  # content is never copied into the audit log
        assert survey_env.creator.email not in payload


def test_audit_events_stay_append_only(survey_env):
    from apps.audit.models import AuditImmutableError

    survey = published(survey_env.org, survey_env.creator)
    event = AuditEvent.objects.filter(target_id=str(survey.pk)).first()
    event.payload = {}
    with pytest.raises(AuditImmutableError):
        event.save()


# --- D-027 / D-012 compatibility --------------------------------------------------------


def test_creator_withdrawal_keeps_surveys_and_hands_over_to_colleagues(survey_env, make_user):
    colleague = make_user()
    assign_creator(survey_env.org, colleague, survey_env.admin)
    draft = make_draft(survey_env.org, survey_env.creator)
    live = published(survey_env.org, survey_env.creator)
    withdraw_account(survey_env.creator)

    for survey in (draft, live):
        survey.refresh_from_db()
        assert survey.created_by.withdrawn_at is not None  # the anonymized row remains
        assert survey.created_by.email.endswith("@withdrawn.invalid")
    assert Survey.objects.get(pk=live.pk).status == SurveyStatus.ACTIVE
    services.close(actor=colleague, survey_id=live.pk)
    services.update_survey(actor=colleague, survey_id=draft.pk, data={"title": "Handed over"})


def test_withdrawn_participant_does_not_affect_published_surveys(survey_env):
    survey = closed(survey_env.org, survey_env.creator)
    withdraw_account(survey_env.participant)
    survey.refresh_from_db()
    assert survey.status == SurveyStatus.CLOSED  # aggregate snapshots are Phase 3 (D-027)


# --- Retention (D-013) --------------------------------------------------------------------


def run_cleanup(*args) -> str:
    out = io.StringIO()
    call_command("retention_cleanup", *args, stdout=out)
    return out.getvalue()


def test_inactive_drafts_are_purged_after_twelve_months(survey_env, _isolated_media):
    stale = make_draft(survey_env.org, survey_env.creator)
    fresh = make_draft(survey_env.org, survey_env.creator)
    old_published = published(survey_env.org, survey_env.creator)
    long_ago = timezone.now() - timedelta(days=400)
    Survey.objects.filter(pk__in=[stale.pk, old_published.pk]).update(updated_at=long_ago)

    assert "inactive-drafts: 1" in run_cleanup("--task", "inactive-drafts", "--dry-run")
    assert Survey.objects.filter(pk=stale.pk).exists()
    assert "inactive-drafts: 1" in run_cleanup("--task", "inactive-drafts")
    assert not Survey.objects.filter(pk=stale.pk).exists()
    assert Survey.objects.filter(pk=fresh.pk).exists()
    assert Survey.objects.filter(pk=old_published.pk).exists()  # only drafts are affected
    assert "inactive-drafts: 0" in run_cleanup("--task", "inactive-drafts")  # idempotent


def test_full_cleanup_lists_the_rules_still_deferred(db):
    output = run_cleanup("--dry-run")
    assert "inactive-drafts" in output
    assert "raw-text-responses" in output  # Phase 3: no longer deferred
    assert "reporter identity links" in output


# --- Demo data ----------------------------------------------------------------------------


def test_demo_data_seeds_surveys_idempotently(db, _isolated_media):
    call_command(
        "seed_demo_data", "--with-accounts", "--password", "Demo-Passw0rd-123", stdout=io.StringIO()
    )
    first = dict(Survey.objects.values_list("title", "status"))
    call_command(
        "seed_demo_data", "--with-accounts", "--password", "Demo-Passw0rd-123", stdout=io.StringIO()
    )
    assert dict(Survey.objects.values_list("title", "status")) == first
    statuses = set(first.values())
    assert statuses == {"DRAFT", "SCHEDULED", "ACTIVE", "CLOSED", "REMOVED"}
    assert Survey.objects.filter(open_to_students=False).exists()
    assert Survey.objects.filter(open_to_faculty=False).exists()
    assert Survey.objects.filter(eligible_year_levels__len__gt=0).exists()
    assert Survey.objects.exclude(college_rules=None).exists()
    assert Survey.objects.exclude(cover_image="").exists()
    multi = Survey.objects.filter(title__startswith="Campus life").get()
    assert multi.questions.count() >= 5
    assert {q.question_type for q in multi.questions.all()} == {
        "SINGLE_CHOICE",
        "MULTIPLE_CHOICE",
        "RATING",
        "SHORT_TEXT",
        "LONG_TEXT",
    }


def test_demo_surveys_need_accounts(db):
    out = io.StringIO()
    call_command("seed_demo_data", stdout=out)
    assert Survey.objects.count() == 0


def test_demo_data_refuses_production(db, settings):
    settings.SETTINGS_MODULE = "config.settings.prod"
    with pytest.raises(CommandError):
        call_command("seed_demo_data", "--with-accounts", "--password", "x" * 12)


def test_scheduled_demo_survey_is_in_the_future(db, _isolated_media):
    call_command(
        "seed_demo_data", "--with-accounts", "--password", "Demo-Passw0rd-123", stdout=io.StringIO()
    )
    upcoming = Survey.objects.get(status=SurveyStatus.SCHEDULED)
    assert upcoming.starts_at > timezone.now()


def test_scheduled_helper(survey_env):
    assert scheduled(survey_env.org, survey_env.creator).status == SurveyStatus.SCHEDULED
