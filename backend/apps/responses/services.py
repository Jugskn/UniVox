"""Submissions, revisions and withdrawals (M3.3-M3.6). Every write runs in one transaction
that holds the survey row lock (the same lock every lifecycle transition takes), so:

- a response is never accepted after a closure has committed, and vice versa;
- two requests of the same member, from two devices or a retry, are serialized; the
  unique guard and respondent-key constraints are the database backstop;
- nothing partial is ever stored: validation runs before any write, and any failure rolls
  the whole transaction back.

Nothing here writes an identity-linked audit event: who submitted is exactly what must not
be recorded. Refused attempts are logged without actor or IP (``record_rejection``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound

from apps.audit.service import Actions, client_fingerprint, record_event
from apps.memberships.eligibility import get_verified_attributes
from apps.surveys.access import can_discover, is_administrator, is_survey_manager
from apps.surveys.eligibility import evaluate_participation
from apps.surveys.models import PUBLISHED_STATUSES, Survey, SurveyStatus, TextResponseVisibility
from apps.surveys.services import apply_due_transitions

from . import keys, screening
from .aggregation import compute_live
from .models import (
    AggregateSnapshot,
    Answer,
    AnswerSelection,
    ModerationStatus,
    ParticipationGuard,
    ParticipationStatus,
    ResultsEntitlement,
    SnapshotReason,
    Submission,
    SubmissionRevision,
    SubmissionStatus,
    TextAnswer,
    TextModerationItem,
)
from .validation import CleanAnswer, validate_answers

logger = logging.getLogger("univox.responses")


class ResponseError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"

    def __init__(self, detail=None, code=None, *, error_details=None):
        super().__init__(detail, code)
        self.error_details = error_details


class SurveyNotAccepting(ResponseError):
    default_detail = "This survey is not accepting responses."
    default_code = "survey_not_accepting"


class AlreadySubmitted(ResponseError):
    default_detail = "You have already responded to this survey."
    default_code = "already_submitted"


class RevisionNotAllowed(ResponseError):
    default_detail = "This survey does not allow changing a submitted response."
    default_code = "revision_not_allowed"


class NotEligible(ResponseError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "You are not eligible to take part in this survey."
    default_code = "not_eligible"


class MembershipRequired(ResponseError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Participation requires an active university membership record."
    default_code = "membership_required"


class NoSubmission(ResponseError):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "You have no active response to this survey."
    default_code = "no_submission"


@dataclass
class Outcome:
    submission: Submission
    created: bool = False
    replayed: bool = False


# --- Lookups ---------------------------------------------------------------------------------


def _guards_exist(survey, user) -> bool:
    return ParticipationGuard.objects.filter(
        survey=survey, guard__in=keys.member_guards(survey.pk, user)
    ).exists()


def own_submission(survey, user, *, lock: bool = False) -> Submission | None:
    candidates = keys.respondent_keys(survey.pk, user)
    if not candidates:
        return None
    qs = Submission.objects.filter(survey=survey, respondent_key__in=candidates)
    if lock:
        qs = qs.select_for_update()
    return qs.first()


def _entitled(survey, user) -> bool:
    """D-036: an unexpired results entitlement of this account (after record deletion)."""
    candidates = keys.entitlements(survey.pk, user)
    return (
        bool(candidates)
        and ResultsEntitlement.objects.filter(
            survey=survey, entitlement__in=candidates, expires_at__gt=timezone.now()
        ).exists()
    )


def has_participated(user, survey) -> bool:
    """For AFTER_PARTICIPATION results (D-031): a counted, still-linked submission, or,
    once the participation records were deleted, a results entitlement (D-036)."""
    if not (user and user.is_authenticated):
        return False
    submission = own_submission(survey, user)
    if submission is not None:
        return submission.status == SubmissionStatus.SUBMITTED
    return _entitled(survey, user)


def participation_state(user, survey) -> str:
    submission = own_submission(survey, user)
    if submission is not None:
        return submission.status
    if _guards_exist(survey, user) or _entitled(survey, user):
        return ParticipationStatus.RECORDED
    return ParticipationStatus.NOT_PARTICIPATED


def participation_states(user, surveys) -> dict:
    """Batched ``participation_state`` for a page of surveys (two queries)."""
    if not (user and user.is_authenticated and user.is_active):
        return {}
    surveys = list(surveys)
    by_key, by_guard = {}, {}
    for survey in surveys:
        for value in keys.respondent_keys(survey.pk, user):
            by_key[value] = survey.pk
        for value in keys.member_guards(survey.pk, user):
            by_guard[value] = survey.pk
    states = {s.pk: ParticipationStatus.NOT_PARTICIPATED for s in surveys}
    for guard_value, survey_id in ParticipationGuard.objects.filter(
        guard__in=list(by_guard)
    ).values_list("guard", "survey_id"):
        if by_guard.get(guard_value) == survey_id:
            states[survey_id] = ParticipationStatus.RECORDED
    if by_key:
        for key_value, survey_id, state in Submission.objects.filter(
            respondent_key__in=list(by_key)
        ).values_list("respondent_key", "survey_id", "status"):
            if by_key.get(key_value) == survey_id:
                states[survey_id] = state
    return states


def visible_for_participation(user, survey_id) -> Survey:
    """The survey, if this member may act on it: discoverable to them, or one they already
    have a record in (a member who became ineligible can still view or withdraw)."""
    survey = (
        Survey.objects.filter(pk=survey_id, status__in=[*PUBLISHED_STATUSES, SurveyStatus.REMOVED])
        .select_related("organization")
        .first()
    )
    if survey is None:
        raise NotFound()
    if survey.status != SurveyStatus.REMOVED and can_discover(user, survey):
        return survey
    if user.is_authenticated and (own_submission(survey, user) or _guards_exist(survey, user)):
        return survey
    raise NotFound()


# --- Checks -----------------------------------------------------------------------------------


def _check_can_answer(user, survey) -> None:
    """Eligibility and lifecycle, from the membership record only (D-006)."""
    result = evaluate_participation(user, survey, attrs=get_verified_attributes(user))
    if not result.accepting_responses:
        reason = result.state_reason.as_dict() if result.state_reason else None
        raise SurveyNotAccepting(error_details={"state_reason": reason} if reason else None)
    if result.eligibility.status == "MEMBERSHIP_REQUIRED":
        raise MembershipRequired()
    if not result.eligibility.is_eligible:
        raise NotEligible(error_details={"reasons": result.eligibility.as_dict()["reasons"]})


def record_rejection(survey, reason: str, http_request=None) -> None:
    """Security telemetry for refused attempts (M3.13). No actor, no IP, no user agent:
    only the survey, a reason code and a keyed fingerprint of the client address, so
    bursts from one source can be spotted without identifying anyone."""
    record_event(
        Actions.RESPONSE_REJECTED,
        target=survey,
        payload={"reason": reason, "source": client_fingerprint(http_request)},
    )


def _locked_survey(survey_id) -> Survey:
    survey = Survey.objects.select_for_update().get(pk=survey_id)
    # Persist a closure that is due (the scheduler may be late), so its snapshot exists.
    apply_due_transitions(survey, timezone.now(), source="response")
    return survey


# --- Writing answers -----------------------------------------------------------------------


def _write_answers(submission: Submission, clean: list[CleanAnswer], survey) -> None:
    moderated = survey.text_response_visibility == TextResponseVisibility.PUBLIC_AFTER_MODERATION
    answers = Answer.objects.bulk_create(
        [Answer(submission=submission, question=a.question, rating=a.rating) for a in clean]
    )
    selections, texts = [], []
    for answer, item in zip(answers, clean, strict=True):
        selections.extend(AnswerSelection(answer=answer, option_id=o) for o in item.option_ids)
        if item.text is not None:
            texts.append(TextAnswer(answer=answer, body=item.text))
    AnswerSelection.objects.bulk_create(selections)
    texts = TextAnswer.objects.bulk_create(texts)
    if moderated:
        TextModerationItem.objects.bulk_create(
            TextModerationItem(
                survey=survey,
                question_id=text.answer.question_id,
                text_answer=text,
                flags=screening.finding_codes(text.body),
            )
            for text in texts
        )


def _discard_answers(submission: Submission) -> None:
    """Delete a submission's answers. Any moderation item of its text is withdrawn first
    (approved public text included: the respondent took it back, D-026)."""
    TextModerationItem.objects.filter(text_answer__answer__submission=submission).update(
        status=ModerationStatus.WITHDRAWN, public_text="", rejection_reason=""
    )
    Answer.objects.filter(submission=submission).delete()


def _notify(survey_id) -> None:
    from apps.realtime.notify import results_may_have_changed

    transaction.on_commit(lambda: results_may_have_changed(survey_id))


# --- Snapshots (D-027) -------------------------------------------------------------------


def ensure_final_snapshot(survey, reason: str = SnapshotReason.CLOSED) -> AggregateSnapshot:
    """Freeze the aggregates once. The caller holds the survey row lock."""
    existing = AggregateSnapshot.objects.filter(survey=survey).first()
    if existing is not None:
        return existing
    data = compute_live(survey)
    return AggregateSnapshot.objects.create(
        survey=survey, reason=reason, respondent_count=data["respondents"], data=data
    )


# --- Submit / revise / withdraw ------------------------------------------------------------


def submit(*, user, survey_id, payload, idempotency_key: str = "", http_request=None) -> Outcome:
    survey = visible_for_participation(user, survey_id)
    keys.ensure_respondent_salt(user)  # before any row lock (no lock-order inversion)
    idem = keys.idempotency_hash(survey.pk, idempotency_key) if idempotency_key else ""
    try:
        _check_can_answer(user, survey)
        clean = validate_answers(survey, payload)
        with transaction.atomic():
            survey = _locked_survey(survey.pk)
            _check_can_answer(user, survey)
            guards = keys.member_guards(survey.pk, user)
            if ParticipationGuard.objects.filter(survey=survey, guard__in=guards).exists():
                previous = own_submission(survey, user)
                if (
                    idem
                    and previous is not None
                    and previous.status == SubmissionStatus.SUBMITTED
                    and previous.idempotency_key_hash == idem
                ):
                    return Outcome(previous, replayed=True)  # a retry of the same request
                raise AlreadySubmitted()
            try:
                with transaction.atomic():
                    ParticipationGuard.objects.bulk_create(
                        ParticipationGuard(survey=survey, guard=g)
                        for g in keys.guards_to_store(survey.pk, user)
                    )
                    submission = Submission.objects.create(
                        survey=survey,
                        respondent_key=keys.respondent_keys(survey.pk, user)[0],
                        idempotency_key_hash=idem,
                    )
            except IntegrityError as exc:  # a concurrent request of the same member won
                raise AlreadySubmitted() from exc
            _write_answers(submission, clean, survey)
            _notify(survey.pk)
            return Outcome(submission, created=True)
    except (AlreadySubmitted, NotEligible, SurveyNotAccepting, MembershipRequired) as exc:
        record_rejection(survey, exc.default_code, http_request)
        raise


def revise(*, user, survey_id, payload, http_request=None) -> Submission:
    """Replace the whole active response (M3.5). One respondent, counted once."""
    survey = visible_for_participation(user, survey_id)
    if not survey.allow_response_revision:
        raise RevisionNotAllowed()
    try:
        _check_can_answer(user, survey)
    except (NotEligible, SurveyNotAccepting, MembershipRequired) as exc:
        record_rejection(survey, f"revision_{exc.default_code}", http_request)
        raise
    clean = validate_answers(survey, payload)
    with transaction.atomic():
        survey = _locked_survey(survey.pk)
        _check_can_answer(user, survey)
        submission = own_submission(survey, user, lock=True)
        if submission is None or submission.status != SubmissionStatus.SUBMITTED:
            raise NoSubmission()
        _discard_answers(submission)
        _write_answers(submission, clean, survey)
        now = timezone.now()
        submission.revision_count += 1
        submission.revised_at = now
        submission.save(update_fields=["revision_count", "revised_at"])
        SubmissionRevision.objects.create(submission=submission, number=submission.revision_count)
        _notify(survey.pk)
    return submission


def withdraw(*, user, survey_id, http_request=None) -> str:
    """Withdraw one's response to one survey (M3.6). Idempotent. Returns the new state.

    While the survey accepts responses: the answers are deleted and the response no longer
    counts. After closure (D-027): the snapshot is frozen first, so released results do
    not change; then the answers are deleted and the link to the account is severed. In
    both cases the participation guard stays, so the member cannot answer again.
    """
    survey = visible_for_participation(user, survey_id)
    with transaction.atomic():
        survey = _locked_survey(survey.pk)
        submission = own_submission(survey, user, lock=True)
        if submission is None:
            if _guards_exist(survey, user):
                return ParticipationStatus.RECORDED
            raise NoSubmission()
        if submission.status == SubmissionStatus.WITHDRAWN:
            return ParticipationStatus.WITHDRAWN
        accepting = survey.accepts_responses()
        if not accepting:
            ensure_final_snapshot(
                survey,
                SnapshotReason.REMOVED
                if survey.status == SurveyStatus.REMOVED
                else SnapshotReason.CLOSED,
            )
        _discard_answers(submission)
        now = timezone.now()
        submission.status = SubmissionStatus.WITHDRAWN
        submission.withdrawn_at = now
        submission.idempotency_key_hash = ""
        if accepting:
            submission.save(update_fields=["status", "withdrawn_at", "idempotency_key_hash"])
            _notify(survey.pk)
            return ParticipationStatus.WITHDRAWN
        submission.respondent_key = None
        submission.severed_at = now
        submission.save()
        return ParticipationStatus.RECORDED


# --- Account withdrawal (D-012, D-027) ---------------------------------------------------


def handle_account_withdrawn(user) -> dict:
    """Receiver body for ``account_withdrawn``: runs inside the withdrawal transaction.

    Active surveys: the member's responses are withdrawn (answers deleted, excluded).
    Closed or removed surveys: the snapshot is frozen and only the link is severed; the
    anonymous answers stay as released, and raw text follows the 30-day rule (D-027).
    Public text from the member's responses is withdrawn everywhere. Finally the
    respondent salt is erased, so no respondent key can be derived again. Guards stay.
    """
    summary = {"withdrawn": 0, "severed": 0, "entitlements": 0}
    if not user.respondent_salt:
        return summary
    # D-036: results entitlements end with the account.
    entitlement_values = [
        value
        for survey_id in set(
            ResultsEntitlement.objects.values_list("survey_id", flat=True).distinct()
        )
        for value in keys.entitlements(survey_id, user)
    ]
    if entitlement_values:
        summary["entitlements"] = ResultsEntitlement.objects.filter(
            entitlement__in=entitlement_values
        ).delete()[0]
    survey_ids = Submission.objects.filter(respondent_key__isnull=False).values_list(
        "survey_id", flat=True
    )
    candidates = {}
    for survey_id in set(survey_ids):
        for value in keys.respondent_keys(survey_id, user):
            candidates[value] = survey_id
    now = timezone.now()
    for submission in Submission.objects.filter(respondent_key__in=list(candidates)).order_by(
        "survey_id"
    ):
        survey = _locked_survey(submission.survey_id)
        submission = Submission.objects.select_for_update().get(pk=submission.pk)
        TextModerationItem.objects.filter(text_answer__answer__submission=submission).exclude(
            status__in=[ModerationStatus.REJECTED, ModerationStatus.EXPIRED]
        ).update(status=ModerationStatus.WITHDRAWN, public_text="", rejection_reason="")
        if submission.status == SubmissionStatus.SUBMITTED and survey.accepts_responses():
            Answer.objects.filter(submission=submission).delete()
            submission.status = SubmissionStatus.WITHDRAWN
            submission.withdrawn_at = now
            summary["withdrawn"] += 1
            _notify(survey.pk)
        else:
            if submission.status == SubmissionStatus.SUBMITTED:
                ensure_final_snapshot(
                    survey,
                    SnapshotReason.REMOVED
                    if survey.status == SurveyStatus.REMOVED
                    else SnapshotReason.CLOSED,
                )
            summary["severed"] += 1
        submission.respondent_key = None
        submission.severed_at = now
        submission.idempotency_key_hash = ""
        submission.save()
    from apps.accounts.models import User

    User.objects.filter(pk=user.pk).update(respondent_salt="")
    user.respondent_salt = ""
    return summary


# --- Read helpers -----------------------------------------------------------------------------


def own_answers(submission: Submission) -> list[dict]:
    """The member's own answers, in the request shape (for review and revision)."""
    out = []
    answers = (
        Answer.objects.filter(submission=submission)
        .select_related("question", "text")
        .prefetch_related("selections")
        .order_by("question__position")
    )
    for answer in answers:
        item = {"question": str(answer.question_id)}
        if answer.question.is_choice:
            item["selected_options"] = [str(s.option_id) for s in answer.selections.all()]
        elif answer.rating is not None:
            item["rating"] = answer.rating
        else:
            text = getattr(answer, "text", None)
            item["text"] = text.body if text is not None else None
        out.append(item)
    return out


def can_oversee(user, survey) -> bool:
    return is_administrator(user) or is_survey_manager(user, survey)
