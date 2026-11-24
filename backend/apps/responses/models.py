"""Survey participation (Phase 3): guards, submissions, answers, snapshots, text moderation.

Privacy layout (D-009, D-012, D-027; docs/DECISIONS.md "Phase 3 implementation defaults"):

- ``ParticipationGuard`` proves that a member took part in a survey. It holds only a keyed
  hash of the member's stable institutional identifier, per survey, and the day it was
  recorded. It has no account id and no link to the submission, so it survives account
  withdrawal and stops a re-registered account from answering twice.
- ``Submission`` holds the answers under a ``respondent_key``: a keyed, survey-specific
  pseudonym derived from a random per-account salt under a separate secret. The server
  can find a member's own submission (revise, withdraw, view); creators cannot, and no API
  returns the key. Severing (``respondent_key = NULL``) cuts the last link for good.
- No account id, email, membership attribute, IP address or precise guard time is stored
  next to answers. Answer rows carry no timestamps.
- ``AggregateSnapshot`` freezes a survey's aggregates when it stops accepting responses,
  so later withdrawals do not change released results (D-027).
- Raw text lives in ``TextAnswer`` and is deleted 30 days after closure (D-026). Only
  moderator-approved, de-identified ``public_text`` may outlive it.
"""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.surveys.models import RATING_MAX, RATING_MIN, Question, QuestionOption, Survey


def _today():
    return timezone.localdate()


class SubmissionStatus(models.TextChoices):
    SUBMITTED = "SUBMITTED", "Submitted (counted)"
    WITHDRAWN = "WITHDRAWN", "Withdrawn by the respondent (excluded)"


class ParticipationStatus(models.TextChoices):
    """A member's own participation in one survey, as reported to that member."""

    NOT_PARTICIPATED = "NOT_PARTICIPATED", "Not participated"
    SUBMITTED = "SUBMITTED", "Submitted (counted)"
    WITHDRAWN = "WITHDRAWN", "Withdrawn while the survey was open"
    # A guard exists but no answers are linked to this account any more (withdrawn after
    # closure, a re-registered account, or records past retention).
    RECORDED = "RECORDED", "Participation recorded; no answers linked to this account"


class ParticipationGuard(models.Model):
    """One row per member per survey taken part in. Never joined to a submission."""

    survey = models.ForeignKey(Survey, on_delete=models.PROTECT, related_name="+")
    guard = models.CharField(max_length=64)
    # A day, not a timestamp, so the row cannot be matched to a submission by time.
    recorded_on = models.DateField(default=_today)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["survey", "guard"], name="participation_guard_unique")
        ]

    def __str__(self):
        return f"guard for survey {self.survey_id}"


class Submission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    survey = models.ForeignKey(Survey, on_delete=models.PROTECT, related_name="submissions")
    # Survey-specific pseudonym (apps.responses.keys). NULL once severed.
    respondent_key = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001 (NULL = severed; partial unique)
    status = models.CharField(
        max_length=10, choices=SubmissionStatus.choices, default=SubmissionStatus.SUBMITTED
    )
    submitted_at = models.DateTimeField(default=timezone.now)
    revised_at = models.DateTimeField(null=True, blank=True)
    revision_count = models.PositiveSmallIntegerField(default=0)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    severed_at = models.DateTimeField(null=True, blank=True)
    # Keyed hash of the client's Idempotency-Key, so a retried submit can be answered
    # with the original result instead of a conflict.
    idempotency_key_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["survey", "status"])]
        constraints = [
            models.UniqueConstraint(
                fields=["survey", "respondent_key"],
                condition=Q(respondent_key__isnull=False),
                name="submission_one_per_respondent",
            ),
            models.CheckConstraint(
                condition=Q(status=SubmissionStatus.SUBMITTED, withdrawn_at__isnull=True)
                | Q(status=SubmissionStatus.WITHDRAWN, withdrawn_at__isnull=False),
                name="submission_withdrawal_consistent",
            ),
            models.CheckConstraint(
                condition=Q(respondent_key__isnull=True, severed_at__isnull=False)
                | Q(respondent_key__isnull=False, severed_at__isnull=True),
                name="submission_severance_consistent",
            ),
            models.CheckConstraint(
                condition=Q(revision_count=0, revised_at__isnull=True)
                | Q(revision_count__gt=0, revised_at__isnull=False),
                name="submission_revision_consistent",
            ),
            models.CheckConstraint(
                condition=Q(status__in=SubmissionStatus.values), name="submission_status_valid"
            ),
        ]

    def __str__(self):
        return f"submission {self.pk} ({self.status})"

    @property
    def is_counted(self) -> bool:
        return self.status == SubmissionStatus.SUBMITTED


class SubmissionRevision(models.Model):
    """Non-identifying revision metadata: which revision, and on which day. No answers."""

    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="revisions")
    number = models.PositiveSmallIntegerField()
    revised_on = models.DateField(default=_today)

    class Meta:
        ordering = ["submission", "number"]
        constraints = [
            models.UniqueConstraint(fields=["submission", "number"], name="revision_number_unique"),
            models.CheckConstraint(condition=Q(number__gte=1), name="revision_number_positive"),
        ]

    def __str__(self):
        return f"revision {self.number} of {self.submission_id}"


class Answer(models.Model):
    """One answered question of a submission. Skipped optional questions have no row."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="answers")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "question"], name="answer_one_per_question"
            ),
            models.CheckConstraint(
                condition=Q(rating__isnull=True)
                | Q(rating__gte=RATING_MIN, rating__lte=RATING_MAX),
                name="answer_rating_in_scale",
            ),
        ]

    def __str__(self):
        return f"answer to {self.question_id}"


class AnswerSelection(models.Model):
    answer = models.ForeignKey(Answer, on_delete=models.CASCADE, related_name="selections")
    option = models.ForeignKey(QuestionOption, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["answer", "option"], name="selection_unique")
        ]
        indexes = [models.Index(fields=["option"])]

    def __str__(self):
        return f"{self.answer_id} -> {self.option_id}"


class TextAnswer(models.Model):
    """Raw free text. Deleted 30 days after closure (D-026), or when the response is
    withdrawn. Never public: public text is a separate, moderated copy."""

    answer = models.OneToOneField(Answer, on_delete=models.CASCADE, related_name="text")
    body = models.TextField(max_length=5000)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(body=""), name="text_answer_nonempty")]

    def __str__(self):
        return f"text for {self.answer_id}"


class SnapshotReason(models.TextChoices):
    CLOSED = "CLOSED", "Survey closed"
    REMOVED = "REMOVED", "Survey removed by an administrator"


class AggregateSnapshot(models.Model):
    """Aggregates frozen when a survey stops accepting responses (D-027).

    ``data`` holds the internal, unsuppressed counts. It is never returned as is: every
    read goes through the D-029 suppression in ``apps.responses.aggregation``.
    """

    survey = models.OneToOneField(Survey, on_delete=models.PROTECT, related_name="snapshot")
    reason = models.CharField(max_length=8, choices=SnapshotReason.choices)
    computed_at = models.DateTimeField(default=timezone.now)
    respondent_count = models.PositiveIntegerField()
    data = models.JSONField()

    def __str__(self):
        return f"snapshot of {self.survey_id}"


class ModerationStatus(models.TextChoices):
    PENDING = "PENDING", "Awaiting review"
    APPROVED = "APPROVED", "Approved as de-identified public text"
    REJECTED = "REJECTED", "Rejected; never published"
    WITHDRAWN = "WITHDRAWN", "Withdrawn or replaced by the respondent; never shown"
    EXPIRED = "EXPIRED", "Raw text deleted before a decision; never published"


class RejectionReason(models.TextChoices):
    CONTAINS_IDENTIFIERS = "CONTAINS_IDENTIFIERS", "Contains personal identifiers"
    CANNOT_DEIDENTIFY = "CANNOT_DEIDENTIFY", "Cannot be safely de-identified"
    HARMFUL = "HARMFUL", "Harassment, hate, threats or other harm"
    OFF_TOPIC = "OFF_TOPIC", "Off topic or spam"
    OTHER = "OTHER", "Other"


class TextModerationItem(models.Model):
    """Review of one text answer for public release (surveys with
    ``PUBLIC_AFTER_MODERATION`` only).

    The moderator's identity and notes live only in the audit log (12 months), like
    removal records (D-028). ``public_text`` is set only on approval: the moderator's
    de-identified version, which is what may be shown and archived (D-026).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    survey = models.ForeignKey(Survey, on_delete=models.PROTECT, related_name="+")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="+")
    text_answer = models.OneToOneField(
        TextAnswer, null=True, blank=True, on_delete=models.SET_NULL, related_name="moderation"
    )
    status = models.CharField(
        max_length=10, choices=ModerationStatus.choices, default=ModerationStatus.PENDING
    )
    # Deterministic screening result for the raw text: finding codes only, never matches.
    flags = models.JSONField(default=list, blank=True)
    public_text = models.TextField(max_length=5000, blank=True, default="")
    rejection_reason = models.CharField(
        max_length=24, choices=RejectionReason.choices, blank=True, default=""
    )
    created_on = models.DateField(default=_today)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "survey"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(status=ModerationStatus.APPROVED, decided_at__isnull=False)
                & ~Q(public_text="")
                | ~Q(status=ModerationStatus.APPROVED) & Q(public_text=""),
                name="moderation_public_text_only_when_approved",
            ),
            models.CheckConstraint(
                condition=Q(status=ModerationStatus.REJECTED) & ~Q(rejection_reason="")
                | ~Q(status=ModerationStatus.REJECTED) & Q(rejection_reason=""),
                name="moderation_rejection_reason_consistent",
            ),
            models.CheckConstraint(
                condition=~Q(status=ModerationStatus.PENDING) | Q(text_answer__isnull=False),
                name="moderation_pending_has_text",
            ),
        ]

    def __str__(self):
        return f"moderation {self.pk} ({self.status})"


class ResultsEntitlement(models.Model):
    """D-036: proof that an account took part, kept only to show AFTER_PARTICIPATION results
    after the participation records are deleted (30 days after closure).

    It holds a keyed value derived from the respondent key just before that key is erased,
    so it identifies nobody by itself and points to no submission or answer. Only the
    account's own salt and the server secret can recompute it (to answer "may I see these
    results?"). Account withdrawal deletes it. Retention (D-036, approved 2026-11-24): until
    the end of the four-year closed-survey archive, measured from closure
    (``ENTITLEMENT_RETENTION_DAYS`` = 1461, capped at ``Survey.archive_until``). Setting it
    to 0 stops new entitlements.
    """

    survey = models.ForeignKey(Survey, on_delete=models.PROTECT, related_name="+")
    entitlement = models.CharField(max_length=64)
    created_on = models.DateField(default=_today)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["survey", "entitlement"], name="results_entitlement_unique"
            )
        ]
        indexes = [models.Index(fields=["expires_at"])]

    def __str__(self):
        return f"results entitlement for {self.survey_id}"


class SurveyDataRetention(models.Model):
    """Which D-013/D-026 retention steps already ran for a survey (idempotency, oversight)."""

    survey = models.OneToOneField(Survey, on_delete=models.PROTECT, related_name="retention")
    raw_text_deleted_at = models.DateTimeField(null=True, blank=True)
    participation_records_deleted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"retention state of {self.survey_id}"
