"""M3.12-M3.13 and D-034: response retention, scheduled maintenance, oversight endpoints."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import connections
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.maintenance.locks import advisory_lock
from apps.maintenance.models import MaintenanceRun
from apps.maintenance.runner import retention_due, run_task
from apps.organizations.services import revoke_accreditation
from apps.responses import moderation
from apps.responses.models import (
    AggregateSnapshot,
    Answer,
    ParticipationGuard,
    Submission,
    SubmissionRevision,
    SurveyDataRetention,
    TextAnswer,
    TextModerationItem,
)
from apps.surveys import services as survey_services
from apps.surveys.models import Survey, SurveyStatus, TextResponseVisibility
from tests.response_support import (
    answers,
    client,
    end_passed,
    full_survey,
    questions,
    submit,
)
from tests.survey_support import make_draft, scheduled

pytestmark = pytest.mark.django_db


def cleanup(*args) -> str:
    out = io.StringIO()
    call_command("retention_cleanup", *args, stdout=out)
    return out.getvalue()


def age_closure(survey, days):
    when = timezone.now() - timedelta(days=days)
    Survey.objects.filter(pk=survey.pk).update(
        published_at=when - timedelta(days=2),
        starts_at=when - timedelta(days=2),
        activated_at=when - timedelta(days=2),
        closed_at=when,
    )


@pytest.fixture
def closed_public_survey(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        allow_response_revision=True,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    people = [results_env.make_user() for _ in range(6)]
    for i, person in enumerate(people):
        submit(person, survey, short=f"word{i}", long="longer text")
    from apps.responses import services

    services.revise(user=people[0], survey_id=survey.pk, payload=answers(survey, short="again"))
    services.withdraw(user=people[1], survey_id=survey.pk)
    short_items = TextModerationItem.objects.filter(
        question=questions(survey)["short"], status="PENDING"
    ).order_by("id")
    approved, rejected = short_items[0], short_items[1]
    moderation.approve(
        actor=results_env.admin,
        item_id=approved.pk,
        public_text="A word",
        acknowledge_findings=True,
    )
    moderation.reject(actor=results_env.admin, item_id=rejected.pk, reason="OTHER")
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    return survey, people, approved.pk, rejected.pk


def test_nothing_happens_before_thirty_days(closed_public_survey):
    survey, *_ = closed_public_survey
    age_closure(survey, 29)
    output = cleanup("--task", "raw-text-responses")
    assert "raw-text-responses: 0" in output
    assert cleanup("--task", "participation-records").count(": 0") == 1
    assert TextAnswer.objects.filter(answer__submission__survey=survey).exists()


def test_raw_text_deleted_after_thirty_days_public_text_kept(closed_public_survey):
    survey, _, approved_id, rejected_id = closed_public_survey
    age_closure(survey, 31)
    texts = TextAnswer.objects.filter(answer__submission__survey=survey).count()
    assert f"raw-text-responses: {texts}" in cleanup("--task", "raw-text-responses", "--dry-run")
    assert TextAnswer.objects.filter(answer__submission__survey=survey).count() == texts
    assert f"raw-text-responses: {texts}" in cleanup("--task", "raw-text-responses")
    assert not TextAnswer.objects.filter(answer__submission__survey=survey).exists()
    approved = TextModerationItem.objects.get(pk=approved_id)
    assert approved.status == "APPROVED" and approved.public_text == "A word"  # D-026
    assert TextModerationItem.objects.get(pk=rejected_id).status == "REJECTED"
    assert not TextModerationItem.objects.filter(survey=survey, status="PENDING").exists()
    assert TextModerationItem.objects.filter(survey=survey, status="EXPIRED").exists()
    # The answered counts survive in the snapshot and in the answer rows.
    short = questions(survey)["short"]
    assert Answer.objects.filter(question=short).count() == 5
    assert SurveyDataRetention.objects.get(survey=survey).raw_text_deleted_at is not None
    assert "raw-text-responses: 0" in cleanup("--task", "raw-text-responses")  # idempotent


def test_participation_records_after_thirty_days(closed_public_survey):
    survey, people, *_ = closed_public_survey
    age_closure(survey, 31)
    assert ParticipationGuard.objects.filter(survey=survey).count() == 6
    cleanup("--task", "participation-records")
    assert not ParticipationGuard.objects.filter(survey=survey).exists()
    assert not Submission.objects.filter(survey=survey, respondent_key__isnull=False).exists()
    assert not Submission.objects.filter(survey=survey, status="WITHDRAWN").exists()
    assert not SubmissionRevision.objects.filter(submission__survey=survey).exists()
    assert Submission.objects.filter(survey=survey, status="SUBMITTED").count() == 5
    assert AggregateSnapshot.objects.get(survey=survey).respondent_count == 5
    assert "participation-records: 0" in cleanup("--task", "participation-records")
    state = client(people[2]).get(f"/api/v1/surveys/{survey.pk}/participation/").json()
    assert state["status"] == "NOT_PARTICIPATED" and state["can_submit"] is False


def test_active_survey_data_is_never_touched(results_env):
    results_env.crowd(3, long="keep")
    cleanup()
    assert TextAnswer.objects.count() == 6
    assert ParticipationGuard.objects.count() == 3


def test_retention_freezes_overdue_closure_first(results_env):
    survey = results_env.survey
    results_env.crowd(5, long="x")
    now = timezone.now()
    Survey.objects.filter(pk=survey.pk).update(
        starts_at=now - timedelta(days=40),
        activated_at=now - timedelta(days=40),
        ends_at=now - timedelta(days=31),
    )
    cleanup("--task", "raw-text-responses")
    survey.refresh_from_db()
    assert survey.status == "CLOSED"
    assert AggregateSnapshot.objects.get(survey=survey).respondent_count == 5


def test_removed_survey_public_text_expires(closed_public_survey, results_env):
    survey, _, approved_id, _ = closed_public_survey
    survey_services.remove(
        actor=results_env.admin, survey_id=survey.pk, reason_category="OTHER", note="x"
    )
    Survey.objects.filter(pk=survey.pk).update(removed_at=timezone.now() - timedelta(days=31))
    age_closure(survey, 31)
    cleanup("--task", "raw-text-responses")
    item = TextModerationItem.objects.get(pk=approved_id)
    assert item.status == "EXPIRED" and item.public_text == ""


def test_archive_is_reported_never_deleted(results_env):
    survey = results_env.survey
    results_env.crowd(1)
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    age_closure(survey, 365 * 5)
    output = cleanup()
    assert "archive-expired-surveys: 1" in output
    assert Survey.objects.filter(pk=survey.pk).exists()
    assert AggregateSnapshot.objects.filter(survey=survey).exists()


def test_cleanup_is_audited_with_counts_only(closed_public_survey):
    survey, *_ = closed_public_survey
    age_closure(survey, 31)
    cleanup()
    event = AuditEvent.objects.filter(action="retention.cleanup_run").latest("occurred_at")
    assert event.payload["removed"]["raw-text-responses"] > 0
    assert "word" not in str(event.payload)


# --- D-034 ---------------------------------------------------------------------------------


def test_revocation_cancelled_draft_keeps_marker_and_is_exempt(results_env):
    upcoming = scheduled(results_env.org, results_env.creator, days=3)
    planned = (upcoming.starts_at, upcoming.ends_at, upcoming.published_at)
    revoke_accreditation(
        actor=results_env.admin, organization_id=results_env.org.pk, reason="lapsed"
    )
    upcoming.refresh_from_db()
    assert upcoming.status == SurveyStatus.DRAFT
    assert upcoming.revocation_cancelled_at is not None
    assert upcoming.revocation_cancellation_reason == "ORGANIZATION_ACCREDITATION_REVOKED"
    entry = upcoming.revocation_cancellations[0]
    assert entry["starts_at"] == planned[0].isoformat()
    assert entry["published_at"] == planned[2].isoformat()
    assert entry["organization_id"] == str(results_env.org.pk)
    ordinary = make_draft(results_env.org, results_env.creator, title="ordinary")
    long_ago = timezone.now() - timedelta(days=400)
    Survey.objects.filter(pk__in=[upcoming.pk, ordinary.pk]).update(updated_at=long_ago)
    output = cleanup("--task", "inactive-drafts")
    assert "inactive-drafts: 1" in output
    assert Survey.objects.filter(pk=upcoming.pk).exists()
    assert not Survey.objects.filter(pk=ordinary.pk).exists()
    assert "revocation-cancelled-drafts-kept: 1" in cleanup()


def test_marker_is_visible_to_administrators(results_env):
    upcoming = scheduled(results_env.org, results_env.creator)
    revoke_accreditation(
        actor=results_env.admin, organization_id=results_env.org.pk, reason="lapsed"
    )
    body = client(results_env.admin).get(f"/api/v1/admin/surveys/{upcoming.pk}/").json()
    assert body["revocation_cancellation"]["reason"] == "ORGANIZATION_ACCREDITATION_REVOKED"
    assert len(body["revocation_cancellation"]["history"]) == 1
    listed = client(results_env.admin).get("/api/v1/admin/surveys/?revocation_cancelled=true")
    assert [s["id"] for s in listed.json()["results"]] == [str(upcoming.pk)]


def test_backfill_migration_marks_earlier_cancellations(results_env):
    import importlib

    from django.apps import apps as global_apps

    upcoming = scheduled(results_env.org, results_env.creator)
    revoke_accreditation(
        actor=results_env.admin, organization_id=results_env.org.pk, reason="lapsed"
    )
    Survey.objects.filter(pk=upcoming.pk).update(
        revocation_cancelled_at=None, revocation_cancellation_reason="", revocation_cancellations=[]
    )
    module = importlib.import_module("apps.surveys.migrations.0004_backfill_revocation_marker")
    module.backfill(global_apps, None)
    module.backfill(global_apps, None)  # idempotent
    upcoming.refresh_from_db()
    assert upcoming.revocation_cancelled_at is not None
    assert len(upcoming.revocation_cancellations) == 1
    assert upcoming.revocation_cancellations[0]["backfilled"] is True


# --- Scheduled maintenance (D-030) ------------------------------------------------------------


def test_run_maintenance_applies_lifecycle_and_records_runs(results_env):
    results_env.crowd(5)
    end_passed(results_env.survey)
    out = io.StringIO()
    call_command("run_maintenance", stdout=out)
    results_env.survey.refresh_from_db()
    assert results_env.survey.status == "CLOSED"
    assert AggregateSnapshot.objects.filter(survey=results_env.survey).exists()
    runs = MaintenanceRun.objects.order_by("task")
    assert [(r.task, r.status) for r in runs] == [
        ("lifecycle", "SUCCEEDED"),
        ("retention", "SUCCEEDED"),
    ]
    assert runs[0].summary == {"activated": 0, "closed": 1}
    assert not retention_due()  # retention ran; next one waits for the interval
    call_command("run_maintenance", stdout=io.StringIO())
    assert MaintenanceRun.objects.filter(task="retention").count() == 1
    assert MaintenanceRun.objects.filter(task="lifecycle").count() == 2


def test_run_maintenance_dry_run_changes_nothing(results_env):
    end_passed(results_env.survey)
    out = io.StringIO()
    call_command("run_maintenance", "--dry-run", stdout=out)
    results_env.survey.refresh_from_db()
    assert results_env.survey.status == "ACTIVE"
    assert "due_closures': 1" in out.getvalue()


def test_concurrent_run_is_skipped(results_env):
    other = connections.create_connection("default")
    try:
        from apps.maintenance.locks import _key

        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [_key("maintenance:lifecycle")])
        run = run_task("lifecycle", dry_run=False, trigger="cli")
        assert run.status == "SKIPPED" and run.pk is None
    finally:
        other.close()
    assert run_task("lifecycle", dry_run=False, trigger="cli").status == "SUCCEEDED"


def test_advisory_lock_is_released(db):
    with advisory_lock("x") as first:
        assert first
    with advisory_lock("x") as again:
        assert again


def test_failed_run_is_recorded_and_audited(results_env, monkeypatch):
    from apps.maintenance import runner

    def boom(now, dry_run):
        raise RuntimeError("simulated")

    monkeypatch.setattr(runner, "_lifecycle", boom)
    run = run_task("lifecycle", dry_run=False, trigger="scheduler")
    assert run.status == "FAILED" and run.error_type == "RuntimeError"
    event = AuditEvent.objects.get(action="maintenance.failed")
    assert event.payload == {
        "task": "lifecycle",
        "error_type": "RuntimeError",
        "source": "scheduler",
    }
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("run_maintenance", "--task", "lifecycle", stdout=io.StringIO())


def test_retention_cleanup_skips_while_locked(results_env):
    other = connections.create_connection("default")
    try:
        from apps.maintenance.locks import _key

        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [_key("maintenance:retention")])
        assert "holds the lock" in cleanup()
    finally:
        other.close()


def test_old_maintenance_runs_are_purged(db):
    old = MaintenanceRun.objects.create(task="lifecycle")
    MaintenanceRun.objects.filter(pk=old.pk).update(started_at=timezone.now() - timedelta(days=400))
    assert "maintenance-runs: 1" in cleanup("--task", "maintenance-runs")
    assert not MaintenanceRun.objects.filter(pk=old.pk).exists()


# --- Administrative oversight (M3.13) -------------------------------------------------------


def test_participation_statistics_are_privacy_safe(results_env):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    people = results_env.crowd(6)
    from apps.responses import services

    services.withdraw(user=people[0], survey_id=survey.pk)
    services.revise(user=people[1], survey_id=survey.pk, payload=answers(survey))
    body = client(results_env.admin).get(f"/api/v1/admin/surveys/{survey.pk}/participation/").json()
    assert body["respondents"]["count"] == 5
    assert body["withdrawn"] == {"count": None, "suppressed": True, "minimum": 5}
    assert body["revised"]["count"] is None
    stats = client(results_env.admin).get("/api/v1/admin/participation-stats/").json()
    row = next(r for r in stats["results"] if r["survey"] == str(survey.pk))
    assert row["respondents"]["count"] == 5
    for person in people:
        assert person.email not in str(stats) and str(person.pk) not in str(stats)


def test_submission_attempts_summary(results_env):
    member = results_env.make_user()
    submit(member, results_env.survey)
    for _ in range(3):
        client(member).post(
            f"/api/v1/surveys/{results_env.survey.pk}/response/",
            answers(results_env.survey),
            format="json",
        )
    body = client(results_env.admin).get("/api/v1/admin/submission-attempts/").json()
    assert body["by_reason"] == [
        {"survey": str(results_env.survey.pk), "reason": "already_submitted", "count": 3}
    ]
    assert body["top_sources"][0]["count"] == 3
    assert len(body["top_sources"][0]["source"]) == 16
    assert "127.0.0.1" not in str(body) and member.email not in str(body)
    bad = client(results_env.admin).get("/api/v1/admin/submission-attempts/?days=x")
    assert bad.status_code == 400


def test_maintenance_runs_endpoint(results_env):
    run_task("lifecycle", dry_run=True, trigger="cli")
    body = client(results_env.admin).get("/api/v1/admin/maintenance-runs/?task=lifecycle").json()
    assert body["count"] == 1 and body["results"][0]["dry_run"] is True


def test_dry_run_counts_exactly_what_a_real_run_changes(results_env):
    """Regression (live walkthrough): a withdrawn shell that still had its key was counted
    twice by the dry run."""
    from apps.responses import services

    survey = results_env.survey
    people = results_env.crowd(5)
    services.withdraw(user=people[0], survey_id=survey.pk)  # shell keeps its key while open
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    age_closure(survey, 31)
    for task in ("participation-records", "raw-text-responses"):
        planned = cleanup("--task", task, "--dry-run").split(f"{task}: ")[1].split()[0]
        done = cleanup("--task", task).split(f"{task}: ")[1].split()[0]
        assert planned == done, task
