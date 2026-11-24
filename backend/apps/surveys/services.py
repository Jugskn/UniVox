"""Survey authoring and lifecycle. Every mutation locks the survey row, re-checks state and
permission under the lock, and writes an audit event with a minimal payload (ids and
field names, never question or answer content).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.audit.service import Actions, record_event
from apps.common.exceptions import BusinessRuleError, ConflictError

from . import covers
from .access import is_administrator, is_survey_manager
from .models import (
    CHOICE_TYPES,
    LONG_TEXT_LIMITS,
    PUBLISHED_STATUSES,
    REVOCATION_CANCELLATION_REASON,
    SHORT_TEXT_LIMITS,
    CloseKind,
    Question,
    QuestionOption,
    QuestionType,
    ResultsAudience,
    ResultsTiming,
    Survey,
    SurveyEligibleCollege,
    SurveyRemoval,
    SurveyStatus,
)
from .signals import survey_transitioned

# Fields that may change after publication (non-substantive), per state.
POST_PUBLICATION_EDITABLE = {
    SurveyStatus.SCHEDULED: {"description", "cover_alt_text", "ends_at"},
    SurveyStatus.ACTIVE: {"description", "cover_alt_text", "ends_at"},
    SurveyStatus.CLOSED: {"description", "cover_alt_text"},
    SurveyStatus.REMOVED: set(),
}


class SurveyLocked(ConflictError):
    default_detail = "This survey is published; its substantive settings are locked."
    default_code = "survey_locked"


class InvalidTransition(ConflictError):
    default_code = "invalid_transition"


class SurveyNotReady(BusinessRuleError):
    default_detail = "The survey is not ready to publish."
    default_code = "survey_not_ready"


def _transitioned(survey: Survey, previous: str) -> None:
    """Tell Phase 3 receivers about a persisted state change (inside the transaction)."""
    survey_transitioned.send(sender=Survey, survey=survey, previous=previous, current=survey.status)


def _limits() -> dict:
    return settings.UNIVOX_SURVEY


def _locked(survey_id) -> Survey:
    try:
        return Survey.objects.select_for_update().get(pk=survey_id)
    except Survey.DoesNotExist as exc:
        raise NotFound() from exc


def _require_manager(actor, survey: Survey) -> None:
    if not is_survey_manager(actor, survey):
        raise PermissionDenied("Creator access for this survey's organization is required.")


def _require_draft(survey: Survey) -> None:
    if survey.status != SurveyStatus.DRAFT:
        raise SurveyLocked(
            "Questions and options can change only while the survey is a draft."
            if survey.status in PUBLISHED_STATUSES
            else "This survey can no longer be edited."
        )


def _touch(survey: Survey) -> None:
    survey.save(update_fields=["updated_at"])


# --- Survey metadata ----------------------------------------------------------------------


def _check_schedule(starts_at, ends_at) -> None:
    if starts_at and ends_at and ends_at <= starts_at:
        raise serializers.ValidationError({"ends_at": ["The end must be after the start."]})


def _check_eligibility(open_to_students, open_to_faculty, year_levels) -> None:
    if not (open_to_students or open_to_faculty):
        raise serializers.ValidationError(
            {"open_to_students": ["Open the survey to students, faculty or both."]}
        )
    if year_levels and not open_to_students:
        raise serializers.ValidationError(
            {"eligible_year_levels": ["Year levels apply to students only."]}
        )


def _set_colleges(survey: Survey, colleges) -> None:
    SurveyEligibleCollege.objects.filter(survey=survey).delete()
    SurveyEligibleCollege.objects.bulk_create(
        SurveyEligibleCollege(survey=survey, college=c) for c in colleges
    )


def create_survey(*, actor, organization, data: dict, http_request=None) -> Survey:
    data = dict(data)
    colleges = data.pop("eligible_colleges", [])
    with transaction.atomic():
        survey = Survey(organization=organization, created_by=actor, **data)
        _require_manager(actor, survey)
        if not organization.is_accredited:
            raise BusinessRuleError("Surveys require an accredited organization.")
        _check_schedule(survey.starts_at, survey.ends_at)
        _check_eligibility(
            survey.open_to_students, survey.open_to_faculty, survey.eligible_year_levels
        )
        survey.save()
        _set_colleges(survey, colleges)
        record_event(
            Actions.SURVEY_CREATED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"organization_id": str(organization.pk)},
        )
    return survey


def _college_codes(survey) -> list[str]:
    return sorted(survey.college_rules.values_list("college__code", flat=True))


def update_survey(*, actor, survey_id, data: dict, http_request=None) -> Survey:
    data = dict(data)
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        _apply_due_transitions(survey, timezone.now())

        changed = {
            k for k, v in data.items() if k != "eligible_colleges" and getattr(survey, k) != v
        }
        colleges = data.pop("eligible_colleges", None)
        if colleges is not None and sorted(c.code for c in colleges) != _college_codes(survey):
            changed.add("eligible_colleges")

        if survey.status != SurveyStatus.DRAFT:
            locked = changed - POST_PUBLICATION_EDITABLE[survey.status]
            if locked:
                raise SurveyLocked(
                    "These settings are locked after publication: " + ", ".join(sorted(locked))
                )
            if "ends_at" in changed:
                new_end = data["ends_at"]
                if new_end is None or new_end <= timezone.now():
                    raise serializers.ValidationError(
                        {"ends_at": ["A published survey's end must be a future time."]}
                    )
        for key in changed - {"eligible_colleges"}:
            setattr(survey, key, data[key])
        _check_schedule(survey.starts_at, survey.ends_at)
        _check_eligibility(
            survey.open_to_students, survey.open_to_faculty, survey.eligible_year_levels
        )
        if not changed:
            return survey
        survey.save()
        if "eligible_colleges" in changed:
            _set_colleges(survey, colleges)
        record_event(
            Actions.SURVEY_UPDATED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"fields": sorted(changed), "status": survey.status},
        )
    return survey


def delete_draft(*, actor, survey_id, http_request=None) -> None:
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        if survey.status != SurveyStatus.DRAFT:
            raise InvalidTransition("Only drafts can be deleted. Close a published survey instead.")
        cover = survey.cover_image
        record_event(
            Actions.SURVEY_DELETED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"organization_id": str(survey.organization_id)},
        )
        survey.delete()
        if cover:
            transaction.on_commit(lambda: covers.delete_cover(cover))


# --- Cover image ------------------------------------------------------------------------


def set_cover(*, actor, survey_id, upload, alt_text=None, http_request=None) -> Survey:
    processed = covers.process_upload(upload)  # validate before taking the row lock
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        if survey.status == SurveyStatus.REMOVED:
            raise SurveyLocked("A removed survey cannot be edited.")
        new_name = covers.save_cover(survey, processed)
        old_name = survey.cover_image
        survey.cover_image = new_name
        survey.cover_content_type = processed.content_type
        survey.cover_width = processed.width
        survey.cover_height = processed.height
        if alt_text is not None:
            survey.cover_alt_text = alt_text
        try:
            survey.save()
            record_event(
                Actions.SURVEY_COVER_SET,
                actor=actor,
                target=survey,
                request=http_request,
                payload={
                    "content_type": processed.content_type,
                    "width": processed.width,
                    "height": processed.height,
                    "replaced": bool(old_name),
                },
            )
        except Exception:
            covers.delete_cover(new_name)  # the row was not updated: drop the orphan file
            raise
        if old_name:
            transaction.on_commit(lambda: covers.delete_cover(old_name))
    return survey


def remove_cover(*, actor, survey_id, http_request=None) -> Survey:
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        if survey.status == SurveyStatus.REMOVED:
            raise SurveyLocked("A removed survey cannot be edited.")
        old_name = survey.cover_image
        if not old_name:
            return survey
        survey.cover_image = ""
        survey.cover_content_type = ""
        survey.cover_width = None
        survey.cover_height = None
        survey.save()
        record_event(Actions.SURVEY_COVER_REMOVED, actor=actor, target=survey, request=http_request)
        transaction.on_commit(lambda: covers.delete_cover(old_name))
    return survey


# --- Questions and options ----------------------------------------------------------------


def _rename_options_safely(question: Question, items: list[dict]) -> None:
    """Replace a question's options with ``items`` (ordered), keeping ids that are reused.

    The case-insensitive label uniqueness cannot be deferred, so labels of kept options go
    through a unique placeholder first; positions use a deferred constraint.
    """
    existing = {o.pk: o for o in question.options.all()}
    keep_ids = {item["id"] for item in items if item.get("id")}
    unknown = keep_ids - set(existing)
    if unknown:
        raise serializers.ValidationError({"options": ["Option ids must belong to this question."]})
    QuestionOption.objects.filter(question=question).exclude(pk__in=keep_ids).delete()
    for pk in keep_ids:
        QuestionOption.objects.filter(pk=pk).update(label=f"__tmp__{pk}")
    for position, item in enumerate(items, start=1):
        if item.get("id"):
            QuestionOption.objects.filter(pk=item["id"]).update(
                label=item["label"], position=position
            )
        else:
            QuestionOption.objects.create(question=question, label=item["label"], position=position)


def _normalize_question(fields: dict) -> dict:
    """Clear configuration that does not apply to the question type and set defaults."""
    qtype = fields["question_type"]
    if qtype != QuestionType.MULTIPLE_CHOICE:
        fields["min_selections"] = None
        fields["max_selections"] = None
    elif fields.get("min_selections") is None:
        fields["min_selections"] = 1
    if qtype == QuestionType.SHORT_TEXT:
        fields["text_max_length"] = fields.get("text_max_length") or SHORT_TEXT_LIMITS[2]
    elif qtype == QuestionType.LONG_TEXT:
        fields["text_max_length"] = fields.get("text_max_length") or LONG_TEXT_LIMITS[2]
    else:
        fields["text_max_length"] = None
    return fields


def _check_question(fields: dict, option_count: int) -> None:
    qtype = fields["question_type"]
    errors: dict[str, list[str]] = {}
    if qtype == QuestionType.MULTIPLE_CHOICE:
        low, high = fields["min_selections"], fields["max_selections"]
        if low < 1:
            errors["min_selections"] = ["At least one selection is the minimum."]
        if high is not None and high < low:
            errors["max_selections"] = ["The maximum cannot be below the minimum."]
    if qtype in (QuestionType.SHORT_TEXT, QuestionType.LONG_TEXT):
        low, high, _ = SHORT_TEXT_LIMITS if qtype == QuestionType.SHORT_TEXT else LONG_TEXT_LIMITS
        if not low <= fields["text_max_length"] <= high:
            errors["text_max_length"] = [f"Use a length between {low} and {high}."]
    if qtype not in CHOICE_TYPES and option_count:
        errors["options"] = ["Only choice questions have options."]
    if option_count > _limits()["MAX_OPTIONS"]:
        errors["options"] = [f"A question has at most {_limits()['MAX_OPTIONS']} options."]
    if errors:
        raise serializers.ValidationError(errors)


QUESTION_FIELDS = (
    "prompt",
    "help_text",
    "question_type",
    "is_required",
    "min_selections",
    "max_selections",
    "text_max_length",
)


def create_question(*, actor, survey_id, data: dict, http_request=None) -> Question:
    data = dict(data)
    options = data.pop("options", None) or []
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        _require_draft(survey)
        if survey.questions.count() >= _limits()["MAX_QUESTIONS"]:
            raise BusinessRuleError(f"A survey has at most {_limits()['MAX_QUESTIONS']} questions.")
        fields = {k: data.get(k) for k in QUESTION_FIELDS}
        fields["help_text"] = fields["help_text"] or ""
        fields["is_required"] = True if fields["is_required"] is None else fields["is_required"]
        fields = _normalize_question(fields)
        _check_question(fields, len(options))
        top = survey.questions.aggregate(top=Max("position"))["top"] or 0
        question = Question.objects.create(survey=survey, position=top + 1, **fields)
        _rename_options_safely(question, options)
        _touch(survey)
        record_event(
            Actions.SURVEY_QUESTION_CREATED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"question_id": str(question.pk), "question_type": question.question_type},
        )
    return question


def update_question(*, actor, question: Question, data: dict, http_request=None) -> Question:
    data = dict(data)
    options = data.pop("options", None)
    with transaction.atomic():
        survey = _locked(question.survey_id)
        _require_manager(actor, survey)
        _require_draft(survey)
        question = Question.objects.select_for_update().get(pk=question.pk)
        fields = {k: getattr(question, k) for k in QUESTION_FIELDS}
        type_changed = "question_type" in data and data["question_type"] != question.question_type
        if type_changed:
            # A new type starts from that type's defaults unless the body sets them.
            for key in ("min_selections", "max_selections", "text_max_length"):
                fields[key] = None
        fields.update({k: data[k] for k in QUESTION_FIELDS if k in data})
        fields = _normalize_question(fields)
        if options is None and fields["question_type"] not in CHOICE_TYPES:
            options = []  # a question that stops being a choice question loses its options
        option_count = len(options) if options is not None else question.options.count()
        _check_question(fields, option_count)
        changed = sorted(k for k, v in fields.items() if getattr(question, k) != v)
        for key, value in fields.items():
            setattr(question, key, value)
        question.save()
        if options is not None:
            before = list(question.options.values_list("pk", "label"))
            _rename_options_safely(question, options)
            if list(question.options.values_list("pk", "label")) != before:
                changed.append("options")
        _touch(survey)
        record_event(
            Actions.SURVEY_QUESTION_UPDATED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"question_id": str(question.pk), "fields": changed},
        )
    return question


def delete_question(*, actor, question: Question, http_request=None) -> None:
    with transaction.atomic():
        survey = _locked(question.survey_id)
        _require_manager(actor, survey)
        _require_draft(survey)
        question_id = str(question.pk)
        Question.objects.filter(pk=question.pk).delete()
        for position, q in enumerate(survey.questions.order_by("position"), start=1):
            if q.position != position:
                Question.objects.filter(pk=q.pk).update(position=position)
        _touch(survey)
        record_event(
            Actions.SURVEY_QUESTION_DELETED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"question_id": question_id},
        )


def reorder_questions(*, actor, survey_id, question_ids: list, http_request=None) -> Survey:
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        _require_draft(survey)
        current = list(survey.questions.values_list("pk", flat=True))
        if len(question_ids) != len(set(question_ids)) or set(question_ids) != set(current):
            raise serializers.ValidationError(
                {"question_ids": ["List every question of this survey exactly once."]}
            )
        for position, pk in enumerate(question_ids, start=1):
            Question.objects.filter(pk=pk).update(position=position)
        _touch(survey)
        record_event(
            Actions.SURVEY_QUESTIONS_REORDERED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"count": len(question_ids)},
        )
    return survey


# --- Readiness and publication --------------------------------------------------------------


@dataclass
class Readiness:
    issues: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.issues

    def add(self, kind: str, code: str, message: str, question=None) -> None:
        item = {"code": code, "message": message}
        if question is not None:
            item["question_id"] = str(question.pk)
            item["position"] = question.position
        (self.issues if kind == "issue" else self.warnings).append(item)

    def as_dict(self) -> dict:
        return {"ready": self.ready, "issues": self.issues, "warnings": self.warnings}


def readiness(survey: Survey, now: datetime | None = None) -> Readiness:
    """Checks that must pass before publication (issues) and advice that does not block."""
    now = now or timezone.now()
    result = Readiness()
    if survey.status != SurveyStatus.DRAFT:
        result.add("issue", "not_draft", "Only drafts can be published.")
    if not survey.title.strip():
        result.add("issue", "title_required", "Give the survey a title.")
    if not survey.organization.is_accredited:
        result.add("issue", "organization_not_accredited", "The organization is not accredited.")

    questions = list(survey.questions.prefetch_related("options").order_by("position"))
    if not questions:
        result.add("issue", "no_questions", "Add at least one question.")
    if len(questions) > _limits()["MAX_QUESTIONS"]:
        result.add("issue", "too_many_questions", "The survey has too many questions.")
    for q in questions:
        count = len(q.options.all())
        if q.is_choice and count < _limits()["MIN_OPTIONS"]:
            result.add(
                "issue",
                "too_few_options",
                f"A choice question needs at least {_limits()['MIN_OPTIONS']} options.",
                q,
            )
        if q.question_type == QuestionType.MULTIPLE_CHOICE and count:
            if q.min_selections > count:
                result.add(
                    "issue",
                    "min_selections_exceed_options",
                    "The minimum number of selections is larger than the number of options.",
                    q,
                )
            if q.max_selections is not None and q.max_selections > count:
                result.add(
                    "issue",
                    "max_selections_exceed_options",
                    "The maximum number of selections is larger than the number of options.",
                    q,
                )

    start = survey.starts_at if survey.starts_at and survey.starts_at > now else now
    if survey.ends_at is not None and survey.ends_at <= start:
        result.add("issue", "ends_at_not_future", "The end time must be after the start time.")
    if survey.ends_at is None:
        result.add(
            "warning", "no_end_time", "Without an end time the survey stays open until closed."
        )
    if (
        survey.results_timing == ResultsTiming.AFTER_PARTICIPATION
        and survey.results_audience == ResultsAudience.EVERYONE
    ):
        result.add(
            "warning",
            "participation_gates_results",
            "Visitors cannot participate, so with AFTER_PARTICIPATION only participants will "
            "see results.",
        )
    inactive = [
        r.college.code
        for r in survey.college_rules.select_related("college")
        if not r.college.is_active
    ]
    if inactive:
        result.add(
            "warning",
            "inactive_college",
            "Eligibility names inactive colleges: " + ", ".join(sorted(inactive)),
        )
    return result


def publish(*, actor, survey_id, http_request=None) -> Survey:
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        if survey.status != SurveyStatus.DRAFT:
            raise InvalidTransition(f"A {survey.status.lower()} survey cannot be published.")
        now = timezone.now()
        check = readiness(survey, now)
        if not check.ready:
            raise SurveyNotReady(error_details={"issues": check.issues})
        survey.published_at = now
        previous = survey.status
        if survey.starts_at and survey.starts_at > now:
            survey.status = SurveyStatus.SCHEDULED
            mode = "scheduled"
        else:
            survey.status = SurveyStatus.ACTIVE
            survey.starts_at = now
            survey.activated_at = now
            mode = "immediate"
        survey.save()
        _transitioned(survey, previous)
        record_event(
            Actions.SURVEY_PUBLISHED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={
                "mode": mode,
                "starts_at": survey.starts_at.isoformat(),
                "ends_at": survey.ends_at.isoformat() if survey.ends_at else None,
            },
        )
    return survey


def unschedule(*, actor, survey_id, http_request=None) -> Survey:
    with transaction.atomic():
        survey = _locked(survey_id)
        _require_manager(actor, survey)
        _apply_due_transitions(survey, timezone.now())
        if survey.status != SurveyStatus.SCHEDULED:
            raise InvalidTransition(
                "Only a scheduled survey that has not opened can be unscheduled."
            )
        survey.status = SurveyStatus.DRAFT
        survey.published_at = None
        survey.save()
        _transitioned(survey, SurveyStatus.SCHEDULED)
        record_event(Actions.SURVEY_UNSCHEDULED, actor=actor, target=survey, request=http_request)
    return survey


def close(*, actor, survey_id, http_request=None) -> Survey:
    """Manual closure by a creator of the organization or an administrator. Idempotent."""
    with transaction.atomic():
        survey = _locked(survey_id)
        if not (is_administrator(actor) or is_survey_manager(actor, survey)):
            raise PermissionDenied()
        now = timezone.now()
        _apply_due_transitions(survey, now)
        if survey.status == SurveyStatus.CLOSED:
            return survey
        if survey.status != SurveyStatus.ACTIVE:
            raise InvalidTransition(f"A {survey.status.lower()} survey cannot be closed.")
        survey.status = SurveyStatus.CLOSED
        survey.closed_at = now
        survey.close_kind = CloseKind.MANUAL
        survey.save()
        _transitioned(survey, SurveyStatus.ACTIVE)
        record_event(
            Actions.SURVEY_CLOSED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={
                "kind": CloseKind.MANUAL,
                "by_administrator": not is_survey_manager(actor, survey),
            },
        )
    return survey


def _removal_retain_until(removed_at: datetime) -> datetime:
    years = settings.UNIVOX_RETENTION["CLOSED_SURVEY_ARCHIVE_YEARS"]
    try:
        return removed_at.replace(year=removed_at.year + years)
    except ValueError:
        return removed_at.replace(year=removed_at.year + years, day=28)


def remove(*, actor, survey_id, reason_category: str, note: str, http_request=None) -> Survey:
    """Administrative removal (D-008, D-028). Terminal: there is no restore workflow."""
    with transaction.atomic():
        survey = _locked(survey_id)
        if not is_administrator(actor):
            raise PermissionDenied()
        now = timezone.now()
        _apply_due_transitions(survey, now)
        if survey.status == SurveyStatus.REMOVED:
            raise InvalidTransition("The survey has already been removed.")
        if survey.status not in PUBLISHED_STATUSES:
            raise InvalidTransition("Only published surveys can be removed. Drafts are private.")
        before = survey.status
        survey.status = SurveyStatus.REMOVED
        survey.removed_at = now
        survey.save()
        _transitioned(survey, before)
        SurveyRemoval.objects.create(
            survey=survey,
            removed_at=now,
            reason_category=reason_category,
            status_before_removal=before,
            retain_until=_removal_retain_until(now),
        )
        # Actor and note live only in the audit log (12-month retention, D-028).
        record_event(
            Actions.SURVEY_REMOVED,
            actor=actor,
            target=survey,
            request=http_request,
            payload={"reason_category": reason_category, "note": note, "status_before": before},
        )
    return survey


# --- Scheduled transitions --------------------------------------------------------------------


def _apply_due_transitions(survey: Survey, now: datetime, *, source: str = "request") -> list:
    """Persist activations and closures that are due. The caller holds the row lock."""
    done = []
    if (
        survey.status == SurveyStatus.SCHEDULED
        and survey.starts_at is not None
        and survey.starts_at <= now
    ):
        survey.status = SurveyStatus.ACTIVE
        survey.activated_at = survey.starts_at
        survey.save()
        _transitioned(survey, SurveyStatus.SCHEDULED)
        record_event(
            Actions.SURVEY_ACTIVATED,
            target=survey,
            payload={"source": source, "starts_at": survey.starts_at.isoformat()},
        )
        done.append("activated")
    if (
        survey.status == SurveyStatus.ACTIVE
        and survey.ends_at is not None
        and survey.ends_at <= now
    ):
        survey.status = SurveyStatus.CLOSED
        survey.closed_at = survey.ends_at
        survey.close_kind = CloseKind.SCHEDULED
        survey.save()
        _transitioned(survey, SurveyStatus.ACTIVE)
        record_event(
            Actions.SURVEY_CLOSED,
            target=survey,
            payload={"source": source, "kind": CloseKind.SCHEDULED},
        )
        done.append("closed")
    return done


def apply_due_transitions(survey: Survey, now: datetime, *, source: str) -> list:
    """Public entry point for other apps (Phase 3 submissions). Caller holds the lock."""
    return _apply_due_transitions(survey, now, source=source)


def due_survey_ids(now: datetime) -> tuple[list, list]:
    activate = list(
        Survey.objects.filter(status=SurveyStatus.SCHEDULED, starts_at__lte=now).values_list(
            "pk", flat=True
        )
    )
    close_ids = list(
        Survey.objects.filter(status=SurveyStatus.ACTIVE, ends_at__lte=now).values_list(
            "pk", flat=True
        )
    )
    return activate, close_ids


def run_due_transitions(now: datetime | None = None) -> dict:
    """Apply every due transition, one survey per transaction. Safe to run concurrently:
    rows locked by another runner are skipped and picked up by the next run."""
    now = now or timezone.now()
    summary = {"activated": 0, "closed": 0}
    activate, close_ids = due_survey_ids(now)
    for pk in dict.fromkeys([*activate, *close_ids]):
        with transaction.atomic():
            survey = Survey.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
            if survey is None:
                continue
            for step in _apply_due_transitions(survey, now, source="scheduler"):
                summary[step] += 1
    return summary


def inactive_draft_cutoff(now: datetime) -> datetime:
    return now - timedelta(days=settings.UNIVOX_RETENTION["INACTIVE_DRAFTS_DAYS"])


# --- Organization revocation (D-032) -------------------------------------------------------


def handle_organization_revoked(*, organization, actor, http_request=None) -> dict:
    """Close the organization's active surveys and cancel its scheduled ones (D-032).

    Must run inside the revocation transaction, so revocation and its survey effects commit
    or roll back together. Idempotent: a second run finds nothing active or scheduled.
    Cancelled schedules return to DRAFT (no responses can exist before a survey opens), and
    a draft cannot be published again while the organization is not accredited. Surveys are
    never marked REMOVED here; that stays a separate administrative action. Due transitions
    are applied first, so a survey whose start or end already passed is treated as it is
    shown to readers.
    """
    summary = {"closed": 0, "unscheduled": 0}
    now = timezone.now()
    surveys = (
        Survey.objects.select_for_update()
        .filter(
            organization=organization,
            status__in=[SurveyStatus.SCHEDULED, SurveyStatus.ACTIVE],
        )
        .order_by("pk")
    )
    for survey in surveys:
        _apply_due_transitions(survey, now, source="accreditation_revoked")
        if survey.status == SurveyStatus.SCHEDULED:
            # D-034: a durable marker with the reason and the original schedule.
            survey.revocation_cancelled_at = now
            survey.revocation_cancellation_reason = REVOCATION_CANCELLATION_REASON
            # History: one entry per cancellation, never overwritten.
            survey.revocation_cancellations = [
                *survey.revocation_cancellations,
                {
                    "cancelled_at": now.isoformat(),
                    "reason": REVOCATION_CANCELLATION_REASON,
                    "organization_id": str(organization.pk),
                    "published_at": survey.published_at.isoformat(),
                    "starts_at": survey.starts_at.isoformat() if survey.starts_at else None,
                    "ends_at": survey.ends_at.isoformat() if survey.ends_at else None,
                },
            ]
            survey.status = SurveyStatus.DRAFT
            survey.published_at = None
            survey.save()
            _transitioned(survey, SurveyStatus.SCHEDULED)
            record_event(
                Actions.SURVEY_UNSCHEDULED,
                actor=actor,
                target=survey,
                request=http_request,
                payload={"source": "accreditation_revoked"},
            )
            summary["unscheduled"] += 1
        elif survey.status == SurveyStatus.ACTIVE:
            survey.status = SurveyStatus.CLOSED
            survey.closed_at = now
            survey.close_kind = CloseKind.REVOKED
            survey.save()
            _transitioned(survey, SurveyStatus.ACTIVE)
            record_event(
                Actions.SURVEY_CLOSED,
                actor=actor,
                target=survey,
                request=http_request,
                payload={"kind": CloseKind.REVOKED, "source": "accreditation_revoked"},
            )
            summary["closed"] += 1
    return summary
