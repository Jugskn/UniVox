"""Response retention (M3.12; D-013, D-026, D-027). Called by ``retention_cleanup`` and
``run_maintenance``. Idempotent: a second run finds nothing left to do. A dry run counts.

A survey's response window "ended" at ``closed_at``, at ``removed_at`` (removed while
active), or at ``ends_at`` when the scheduler has not persisted the closure yet. Due
transitions are applied under the survey lock first, so the D-027 snapshot is frozen
before anything is deleted.

- ``raw-text-responses`` (30 days after the end, D-026): raw ``TextAnswer`` rows are
  deleted. Pending moderation items expire (never published). Approved, de-identified
  public text is kept with the archive, except for removed surveys, whose public text
  expires too (a removed survey publishes nothing). The answered counts stay.
- ``participation-records`` (30 days after the end, D-013): participation guards,
  withdrawn submission shells and revision metadata are deleted, and every remaining
  submission is severed from its respondent key. What remains is anonymous: counted
  answers without any link to a person, kept with the closed-survey archive. Just before
  severing, ``AFTER_PARTICIPATION`` surveys get one results entitlement per counted
  respondent, if entitlements are enabled (D-036; disabled until a retention period is
  approved).
- ``results-entitlements``: expired entitlements, and all of a removed survey, are deleted.

Not deleted here, on purpose: the counted anonymous answers and snapshots (closed-survey
archive, 4 years; deleting the archive awaits an approved procedure, so it is only
reported), approved public text, and anything whose classification is not approved.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from apps.surveys.models import ResultsTiming, Survey, SurveyStatus
from apps.surveys.services import apply_due_transitions

from .models import (
    ModerationStatus,
    ParticipationGuard,
    ResultsEntitlement,
    Submission,
    SubmissionRevision,
    SubmissionStatus,
    SurveyDataRetention,
    TextAnswer,
    TextModerationItem,
)


def _window_ended_before(cutoff: datetime):
    return Survey.objects.filter(
        Q(closed_at__lt=cutoff)
        | Q(status=SurveyStatus.REMOVED, removed_at__lt=cutoff)
        | Q(status=SurveyStatus.ACTIVE, ends_at__lt=cutoff)
    )


def _lock(survey_id, now) -> Survey:
    survey = Survey.objects.select_for_update().get(pk=survey_id)
    apply_due_transitions(survey, now, source="retention")
    return survey


def _mark(survey, field: str, now) -> None:
    state, _ = SurveyDataRetention.objects.get_or_create(survey=survey)
    if getattr(state, field) is None:
        setattr(state, field, now)
        state.save(update_fields=[field])


def raw_text(now: datetime, *, dry_run: bool) -> int:
    days = settings.UNIVOX_RETENTION["RAW_TEXT_RESPONSES_DAYS_AFTER_CLOSE"]
    candidates = _window_ended_before(now - timedelta(days=days))
    has_text = TextAnswer.objects.filter(answer__submission__survey=OuterRef("pk"))
    has_pending = TextModerationItem.objects.filter(
        survey=OuterRef("pk"), status=ModerationStatus.PENDING
    )
    todo = candidates.filter(Exists(has_text) | Exists(has_pending)).values_list("pk", flat=True)
    texts = TextAnswer.objects.filter(answer__submission__survey__in=candidates)
    if dry_run:
        return texts.count()
    removed = 0
    for survey_id in list(todo):
        with transaction.atomic():
            survey = _lock(survey_id, now)
            items = TextModerationItem.objects.filter(survey=survey)
            items.filter(status=ModerationStatus.PENDING).update(status=ModerationStatus.EXPIRED)
            if survey.status == SurveyStatus.REMOVED:
                items.filter(status=ModerationStatus.APPROVED).update(
                    status=ModerationStatus.EXPIRED, public_text=""
                )
            deleted, _ = TextAnswer.objects.filter(answer__submission__survey=survey).delete()
            removed += deleted
            _mark(survey, "raw_text_deleted_at", now)
    return removed


def participation_records(now: datetime, *, dry_run: bool) -> int:
    days = settings.UNIVOX_RETENTION["PARTICIPATION_RECORDS_DAYS_AFTER_CLOSE"]
    candidates = _window_ended_before(now - timedelta(days=days))
    guards = ParticipationGuard.objects.filter(survey__in=candidates)
    linked = Submission.objects.filter(survey__in=candidates, respondent_key__isnull=False)
    shells = Submission.objects.filter(survey__in=candidates, status=SubmissionStatus.WITHDRAWN)
    revisions = SubmissionRevision.objects.filter(submission__survey__in=candidates)
    if dry_run:  # the same rows a real run touches (a withdrawn shell is counted once)
        counted = linked.exclude(status=SubmissionStatus.WITHDRAWN)
        return guards.count() + counted.count() + shells.count() + revisions.count()
    todo = set(guards.values_list("survey_id", flat=True))
    todo |= set(linked.values_list("survey_id", flat=True))
    todo |= set(shells.values_list("survey_id", flat=True))
    todo |= set(revisions.values_list("submission__survey_id", flat=True))
    affected = 0
    for survey_id in sorted(todo):
        with transaction.atomic():
            survey = _lock(survey_id, now)
            affected += ParticipationGuard.objects.filter(survey=survey).delete()[0]
            affected += SubmissionRevision.objects.filter(submission__survey=survey).delete()[0]
            affected += Submission.objects.filter(
                survey=survey, status=SubmissionStatus.WITHDRAWN
            ).delete()[0]
            _write_entitlements(survey, now)
            affected += Submission.objects.filter(
                survey=survey, respondent_key__isnull=False
            ).update(respondent_key=None, severed_at=now, idempotency_key_hash="")
            _mark(survey, "participation_records_deleted_at", now)
    return affected


def entitlement_days() -> int:
    return max(0, int(settings.UNIVOX_RESULTS.get("ENTITLEMENT_RETENTION_DAYS", 0)))


def _window_end(survey):
    return survey.closed_at or survey.removed_at or survey.ends_at


def _write_entitlements(survey, now) -> int:
    """D-036. The caller holds the survey lock and severs the keys right after."""
    from . import keys

    days = entitlement_days()
    if (
        not days
        or survey.results_timing != ResultsTiming.AFTER_PARTICIPATION
        or survey.status == SurveyStatus.REMOVED
    ):
        return 0
    archive_end = survey.archive_until  # closure + 4 years (29 Feb -> 28 Feb)
    if archive_end is None:
        return 0  # no recorded closure, so no archive bound: never write unbounded rows
    # Measured from closure, never from today; the archive end is a hard upper bound. With
    # the approved 1461 days (>= four calendar years) the expiry is exactly the archive end.
    expires = min(survey.closed_at + timedelta(days=days), archive_end)
    if expires <= now:
        return 0
    rows = [
        ResultsEntitlement(
            survey=survey, entitlement=keys.entitlement_for_key(rk), expires_at=expires
        )
        for rk in Submission.objects.filter(
            survey=survey, status=SubmissionStatus.SUBMITTED, respondent_key__isnull=False
        ).values_list("respondent_key", flat=True)
    ]
    ResultsEntitlement.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


def results_entitlements(now: datetime, *, dry_run: bool) -> int:
    stale = ResultsEntitlement.objects.filter(
        Q(expires_at__lte=now) | Q(survey__status=SurveyStatus.REMOVED)
    )
    if dry_run:
        return stale.count()
    return stale.delete()[0]


def archive_expired(now: datetime) -> int:
    """Closed surveys past the 4-year archive (D-013). Reported only: deleting archived
    surveys needs an approved procedure."""
    years = settings.UNIVOX_RETENTION["CLOSED_SURVEY_ARCHIVE_YEARS"]
    cutoff = now - timedelta(days=365 * years)
    return Survey.objects.filter(
        Q(closed_at__lt=cutoff) | Q(status=SurveyStatus.REMOVED, removed_at__lt=cutoff)
    ).count()
