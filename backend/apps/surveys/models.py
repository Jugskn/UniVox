"""Survey domain (Phase 2): surveys, questions, options, eligibility and removal records.

Lifecycle (docs/DECISIONS.md, Phase 2 defaults):

    DRAFT --publish--> SCHEDULED --scheduler at starts_at--> ACTIVE --close--> CLOSED
      |                    |  ^                                 |                |
      +--publish (now)-----|--|------------------------------->-+                |
                           +--unschedule--> DRAFT                                |
    SCHEDULED | ACTIVE | CLOSED --administrator removal--> REMOVED (terminal) <--+

Responses (Phase 3) reference questions and options by their stable UUIDs. Substantive
fields are locked from publication on (stricter than "once responses exist").
"""

from __future__ import annotations

import uuid
from datetime import datetime

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.memberships.models import MAX_YEAR_LEVEL, College

RATING_MIN = 1
RATING_MAX = 5
SHORT_TEXT_LIMITS = (1, 500, 200)  # (minimum, maximum, default) answer length
LONG_TEXT_LIMITS = (1, 5000, 2000)
METHODOLOGY_NOTE = (
    "Voluntary-response survey. Results describe the people who chose to respond and are "
    "not a representative sample. Election-related questions are preference polls, not "
    "official election results."
)


class SurveyStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    SCHEDULED = "SCHEDULED", "Scheduled"
    ACTIVE = "ACTIVE", "Active"
    CLOSED = "CLOSED", "Closed"
    REMOVED = "REMOVED", "Removed by an administrator"


PUBLISHED_STATUSES = (SurveyStatus.SCHEDULED, SurveyStatus.ACTIVE, SurveyStatus.CLOSED)
# D-034: why a scheduled survey went back to DRAFT when its organization was revoked.
REVOCATION_CANCELLATION_REASON = "ORGANIZATION_ACCREDITATION_REVOKED"


class SurveyLanguage(models.TextChoices):
    """Content language (D-011). The interface itself is English."""

    ENGLISH = "en", "English"
    FILIPINO = "fil", "Filipino"
    CEBUANO = "ceb", "Cebuano"


class Discoverability(models.TextChoices):
    PUBLIC = "PUBLIC", "Listed to everyone, including visitors and ineligible members"
    ELIGIBLE_ONLY = "ELIGIBLE_ONLY", "Listed only to eligible members"


class ResultsTiming(models.TextChoices):
    LIVE = "LIVE", "While the survey is active"
    AFTER_PARTICIPATION = "AFTER_PARTICIPATION", "After the viewer has participated"
    AFTER_CLOSING = "AFTER_CLOSING", "After the survey closes"


class ResultsAudience(models.TextChoices):
    EVERYONE = "EVERYONE", "Everyone, including visitors"
    ELIGIBLE_MEMBERS = "ELIGIBLE_MEMBERS", "Members eligible to participate"
    CREATORS_AND_ADMINS = "CREATORS_AND_ADMINS", "The organization's creators and administrators"


class TextResponseVisibility(models.TextChoices):
    PRIVATE = "PRIVATE", "Private to the organization's creators"
    PUBLIC_AFTER_MODERATION = "PUBLIC_AFTER_MODERATION", "Public once anonymized and moderated"


class CloseKind(models.TextChoices):
    SCHEDULED = "SCHEDULED", "Closed at the scheduled end"
    MANUAL = "MANUAL", "Closed manually"
    REVOKED = "REVOKED", "Closed because the organization's accreditation was revoked"


class RemovalCategory(models.TextChoices):
    """Non-identifying reason categories kept with the D-028 removal record."""

    POLICY_VIOLATION = "POLICY_VIOLATION", "Violates platform policy"
    MISLEADING = "MISLEADING", "Misleading or deceptive content"
    HARASSMENT_OR_HATE = "HARASSMENT_OR_HATE", "Harassment, hate or threats"
    PRIVACY_RISK = "PRIVACY_RISK", "Privacy risk to members"
    SPAM = "SPAM", "Spam or duplicate"
    ORGANIZATION_REQUEST = "ORGANIZATION_REQUEST", "Requested by the organization"
    OTHER = "OTHER", "Other"


class SurveyQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status__in=PUBLISHED_STATUSES)


class Survey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="surveys"
    )
    # The account that created the draft. Never exposed outside the organization's team;
    # withdrawal anonymizes the user row, so the key stays valid (D-012, D-027).
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_surveys"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(max_length=2000, blank=True, default="")
    language = models.CharField(
        max_length=3, choices=SurveyLanguage.choices, default=SurveyLanguage.ENGLISH
    )

    # Cover image (D-023): a generated name inside the "covers" storage, never a client name.
    cover_image = models.CharField(max_length=255, blank=True, default="")
    cover_content_type = models.CharField(max_length=32, blank=True, default="")
    cover_width = models.PositiveIntegerField(null=True, blank=True)
    cover_height = models.PositiveIntegerField(null=True, blank=True)
    cover_alt_text = models.CharField(max_length=200, blank=True, default="")

    status = models.CharField(
        max_length=10, choices=SurveyStatus.choices, default=SurveyStatus.DRAFT, db_index=True
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    close_kind = models.CharField(max_length=10, choices=CloseKind.choices, blank=True, default="")
    removed_at = models.DateTimeField(null=True, blank=True)

    # Participation eligibility: read against administrator-managed membership records only.
    open_to_students = models.BooleanField(default=True)
    open_to_faculty = models.BooleanField(default=True)
    # Empty means "every college" / "every year level".
    eligible_colleges = models.ManyToManyField(
        College, through="SurveyEligibleCollege", related_name="+", blank=True
    )
    eligible_year_levels = ArrayField(
        models.PositiveSmallIntegerField(), default=list, blank=True, size=MAX_YEAR_LEVEL
    )
    discoverability = models.CharField(
        max_length=14, choices=Discoverability.choices, default=Discoverability.PUBLIC
    )

    results_timing = models.CharField(
        max_length=20, choices=ResultsTiming.choices, default=ResultsTiming.AFTER_CLOSING
    )
    results_audience = models.CharField(
        max_length=20, choices=ResultsAudience.choices, default=ResultsAudience.ELIGIBLE_MEMBERS
    )
    allow_response_revision = models.BooleanField(default=False)
    text_response_visibility = models.CharField(
        max_length=24,
        choices=TextResponseVisibility.choices,
        default=TextResponseVisibility.PRIVATE,
    )

    # D-034: a scheduled survey cancelled by accreditation revocation (D-032). The marker is
    # durable: it stays after later edits or a new publication, and exempts the draft from
    # inactive-draft cleanup until a specific retention policy is approved.
    revocation_cancelled_at = models.DateTimeField(null=True, blank=True)
    revocation_cancellation_reason = models.CharField(max_length=40, blank=True, default="")
    # One entry per cancellation: the original publication time and schedule.
    revocation_cancellations = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = SurveyQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "starts_at"]),
            models.Index(fields=["status", "ends_at"]),
            models.Index(fields=["organization", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(open_to_students=True) | Q(open_to_faculty=True),
                name="survey_open_to_someone",
            ),
            # Year-level restrictions apply to students only.
            models.CheckConstraint(
                condition=Q(eligible_year_levels=[]) | Q(open_to_students=True),
                name="survey_year_levels_need_students",
            ),
            models.CheckConstraint(
                condition=Q(eligible_year_levels__contained_by=list(range(1, MAX_YEAR_LEVEL + 1))),
                name="survey_year_levels_in_range",
            ),
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True)
                | Q(starts_at__isnull=True)
                | Q(ends_at__gt=F("starts_at")),
                name="survey_ends_after_start",
            ),
            # Published states carry their timestamps; drafts carry none.
            models.CheckConstraint(
                condition=(
                    Q(status=SurveyStatus.DRAFT, published_at__isnull=True, closed_at__isnull=True)
                    | Q(
                        status=SurveyStatus.SCHEDULED,
                        published_at__isnull=False,
                        starts_at__isnull=False,
                        activated_at__isnull=True,
                        closed_at__isnull=True,
                    )
                    | Q(
                        status=SurveyStatus.ACTIVE,
                        published_at__isnull=False,
                        starts_at__isnull=False,
                        activated_at__isnull=False,
                        closed_at__isnull=True,
                    )
                    | Q(
                        status=SurveyStatus.CLOSED,
                        published_at__isnull=False,
                        activated_at__isnull=False,
                        closed_at__isnull=False,
                    )
                    | Q(status=SurveyStatus.REMOVED, published_at__isnull=False)
                ),
                name="survey_status_timestamps_consistent",
            ),
            models.CheckConstraint(
                condition=Q(status=SurveyStatus.REMOVED, removed_at__isnull=False)
                | (~Q(status=SurveyStatus.REMOVED) & Q(removed_at__isnull=True)),
                name="survey_removed_at_consistent",
            ),
            models.CheckConstraint(
                condition=Q(closed_at__isnull=True, close_kind="")
                | Q(closed_at__isnull=False) & ~Q(close_kind=""),
                name="survey_close_kind_consistent",
            ),
            models.CheckConstraint(
                condition=Q(revocation_cancelled_at__isnull=True, revocation_cancellation_reason="")
                | Q(revocation_cancelled_at__isnull=False) & ~Q(revocation_cancellation_reason=""),
                name="survey_revocation_marker_consistent",
            ),
        ]

    def __str__(self):
        return self.title

    # --- Effective lifecycle state -----------------------------------------------------
    # The scheduler persists transitions; reads use the timestamps too, so a late scheduler
    # never presents an expired survey as open, nor a due one as upcoming.

    def effective_status(self, now: datetime | None = None) -> str:
        now = now or timezone.now()
        status = self.status
        if status == SurveyStatus.SCHEDULED and self.starts_at and self.starts_at <= now:
            status = SurveyStatus.ACTIVE
        if status == SurveyStatus.ACTIVE and self.ends_at and self.ends_at <= now:
            status = SurveyStatus.CLOSED
        return status

    def accepts_responses(self, now: datetime | None = None) -> bool:
        return self.effective_status(now) == SurveyStatus.ACTIVE

    @property
    def is_revocation_cancelled(self) -> bool:
        return self.revocation_cancelled_at is not None

    @property
    def is_draft(self) -> bool:
        return self.status == SurveyStatus.DRAFT

    @property
    def archive_until(self) -> datetime | None:
        """End of the D-013 four-year archive for a closed survey."""
        if self.closed_at is None:
            return None
        years = settings.UNIVOX_RETENTION["CLOSED_SURVEY_ARCHIVE_YEARS"]
        try:
            return self.closed_at.replace(year=self.closed_at.year + years)
        except ValueError:  # 29 February
            return self.closed_at.replace(year=self.closed_at.year + years, day=28)


class SurveyEligibleCollege(models.Model):
    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name="college_rules")
    college = models.ForeignKey(College, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["survey", "college"], name="survey_college_unique")
        ]

    def __str__(self):
        return f"{self.survey_id} -> {self.college_id}"


class QuestionType(models.TextChoices):
    SINGLE_CHOICE = "SINGLE_CHOICE", "Single choice"
    MULTIPLE_CHOICE = "MULTIPLE_CHOICE", "Multiple choice"
    RATING = "RATING", "Rating (1 to 5)"
    SHORT_TEXT = "SHORT_TEXT", "Short text"
    LONG_TEXT = "LONG_TEXT", "Long text"


CHOICE_TYPES = (QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE)
TEXT_TYPES = (QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT)


class Question(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name="questions")
    position = models.PositiveSmallIntegerField()
    prompt = models.CharField(max_length=500)
    help_text = models.CharField(max_length=500, blank=True, default="")
    question_type = models.CharField(max_length=16, choices=QuestionType.choices)
    is_required = models.BooleanField(default=True)
    # MULTIPLE_CHOICE only. max_selections null means "up to the number of options".
    min_selections = models.PositiveSmallIntegerField(null=True, blank=True)
    max_selections = models.PositiveSmallIntegerField(null=True, blank=True)
    # SHORT_TEXT / LONG_TEXT only: maximum answer length in characters.
    text_max_length = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["survey", "position"]
        constraints = [
            # Deferred so a reorder can swap positions inside one transaction.
            models.UniqueConstraint(
                fields=["survey", "position"],
                name="question_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.CheckConstraint(
                condition=Q(question_type__in=QuestionType.values), name="question_type_valid"
            ),
            models.CheckConstraint(condition=~Q(prompt=""), name="question_prompt_nonempty"),
            models.CheckConstraint(
                condition=(
                    Q(
                        question_type=QuestionType.MULTIPLE_CHOICE,
                        min_selections__gte=1,
                    )
                    & (Q(max_selections__isnull=True) | Q(max_selections__gte=F("min_selections")))
                )
                | (
                    ~Q(question_type=QuestionType.MULTIPLE_CHOICE)
                    & Q(min_selections__isnull=True, max_selections__isnull=True)
                ),
                name="question_selection_limits_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        question_type=QuestionType.SHORT_TEXT,
                        text_max_length__gte=SHORT_TEXT_LIMITS[0],
                        text_max_length__lte=SHORT_TEXT_LIMITS[1],
                    )
                    | Q(
                        question_type=QuestionType.LONG_TEXT,
                        text_max_length__gte=LONG_TEXT_LIMITS[0],
                        text_max_length__lte=LONG_TEXT_LIMITS[1],
                    )
                    | (~Q(question_type__in=TEXT_TYPES) & Q(text_max_length__isnull=True))
                ),
                name="question_text_length_valid",
            ),
        ]

    def __str__(self):
        return f"Q{self.position}: {self.prompt[:40]}"

    @property
    def is_choice(self) -> bool:
        return self.question_type in CHOICE_TYPES


class QuestionOption(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options")
    position = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=200)

    class Meta:
        ordering = ["question", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["question", "position"],
                name="option_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.UniqueConstraint(
                F("question"), Lower("label"), name="option_label_ci_unique_per_question"
            ),
            models.CheckConstraint(condition=~Q(label=""), name="option_label_nonempty"),
        ]

    def __str__(self):
        return self.label


class SurveyRemoval(models.Model):
    """The minimal, non-personal removal record kept for the archive (D-028).

    No administrator identity and no free-text note: those live in the audit event, which
    the 12-month audit retention removes.
    """

    survey = models.OneToOneField(Survey, on_delete=models.CASCADE, related_name="removal")
    removed_at = models.DateTimeField(default=timezone.now)
    reason_category = models.CharField(max_length=24, choices=RemovalCategory.choices)
    status_before_removal = models.CharField(max_length=10, choices=SurveyStatus.choices)
    retain_until = models.DateTimeField()

    class Meta:
        ordering = ["-removed_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(retain_until__gt=F("removed_at")), name="removal_retain_after_removed"
            ),
            models.CheckConstraint(
                condition=Q(status_before_removal__in=list(PUBLISHED_STATUSES)),
                name="removal_from_published_state",
            ),
        ]

    def __str__(self):
        return f"removal of {self.survey_id} ({self.reason_category})"


class StoredFile(models.Model):
    """A blob for ``apps.surveys.db_storage.DatabaseStorage`` (persistent cover storage).

    Holds only processed cover images under random generated names; never user file names.
    """

    name = models.CharField(max_length=120, unique=True)
    content = models.BinaryField()
    size = models.PositiveIntegerField()
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.name
