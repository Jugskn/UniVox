"""Results access (M3.9): who may see which aggregates, and in what form.

Every path (public REST, creator and administrator oversight, WebSocket notifications)
goes through ``results_for`` so the rules cannot drift apart:

1. ``apps.surveys.results_policy.results_access`` decides timing and audience (D-010,
   D-025, D-031) or oversight (D-033). Nothing is shown before a survey opens.
2. ``apps.responses.aggregation.render`` applies the D-029 threshold to whatever is
   released, oversight included.

Text answers have their own rules (``text_release``):

- public text: only for surveys with ``PUBLIC_AFTER_MODERATION``, only moderator-approved
  de-identified copies, only to viewers who may see the results, and only once the
  survey and the question pass the threshold;
- private text (D-038): only to currently assigned creators of the organization, only for
  ``PRIVATE`` surveys, only when the question has at least five counted answers and at
  least five texts are still held, shuffled, without ids, times or links between
  questions, and with direct identifiers and likely names replaced by placeholders.
  Administrators never read private text (D-033); they read raw text only in the
  moderation queue of surveys that asked for public text. Private text is not anonymous:
  authors may describe themselves in ways no screener catches.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Count

from apps.surveys.access import is_survey_manager
from apps.surveys.models import TextResponseVisibility
from apps.surveys.results_policy import ResultsDecision, may_release_text_response, results_access

from .aggregation import internal_aggregates, min_respondents, render
from .models import Answer, ModerationStatus, SubmissionStatus, TextAnswer, TextModerationItem
from .services import has_participated


@dataclass(frozen=True)
class ResultsView:
    decision: ResultsDecision
    document: dict | None
    internal: dict | None = None


def approved_text_counts(survey) -> dict:
    if survey.text_response_visibility != TextResponseVisibility.PUBLIC_AFTER_MODERATION:
        return {}
    rows = (
        TextModerationItem.objects.filter(survey=survey, status=ModerationStatus.APPROVED)
        .values("question")
        .annotate(n=Count("id"))
    )
    return {str(r["question"]): r["n"] for r in rows}


def results_for(user, survey, *, oversight_only: bool = False) -> ResultsView:
    """The results ``user`` may see. ``oversight_only`` is for the creator and
    administrator endpoints, which must not fall back to the public rules."""
    decision = results_access(user, survey, has_participated=has_participated(user, survey))
    if not decision.visible or (oversight_only and not decision.oversight):
        return ResultsView(decision, None)
    internal, source = internal_aggregates(survey)
    document = render(
        survey, internal, source=source, public_text_counts=approved_text_counts(survey)
    )
    document["access"] = {"oversight": decision.oversight, "reason": decision.reason}
    return ResultsView(decision, document, internal)


def public_document(survey) -> dict:
    """The released document without viewer-specific parts (for change digests)."""
    internal, source = internal_aggregates(survey)
    return render(survey, internal, source=source, public_text_counts=approved_text_counts(survey))


def _question_passes(internal: dict, question_id) -> bool:
    threshold = min_respondents()
    stats = internal["questions"].get(str(question_id))
    return (
        internal["respondents"] >= threshold
        and stats is not None
        and stats.get("answered", 0) >= threshold
    )


def public_text(user, survey, question) -> tuple[ResultsDecision, list | None]:
    """Approved, de-identified public text for one question, or None when withheld."""
    view = results_for(user, survey)
    if not view.decision.visible:
        return view.decision, None
    if not may_release_text_response(survey, moderation_approved=True):
        return ResultsDecision(False, "text_not_public"), None
    if not _question_passes(view.internal, question.pk):
        return ResultsDecision(False, "suppressed"), None
    items = TextModerationItem.objects.filter(
        survey=survey, question=question, status=ModerationStatus.APPROVED
    ).order_by("id")
    return view.decision, items


def private_text(user, survey, question) -> tuple[ResultsDecision, list | None]:
    """Raw text of a PRIVATE survey for its active creators, past the threshold."""
    if not is_survey_manager(user, survey):
        return ResultsDecision(False, "creators_only"), None
    view = results_for(user, survey, oversight_only=True)
    if not view.decision.visible:
        return view.decision, None
    if survey.text_response_visibility != TextResponseVisibility.PRIVATE:
        return ResultsDecision(False, "text_is_moderated_public"), None
    if not _question_passes(view.internal, question.pk):
        return ResultsDecision(False, "suppressed"), None
    texts = TextAnswer.objects.filter(
        answer__question=question,
        answer__submission__survey=survey,
        answer__submission__status=SubmissionStatus.SUBMITTED,
    ).order_by("answer_id")  # random UUIDs: an order unrelated to time or identity
    # After closure the snapshot may count answers whose text was since withdrawn: the
    # texts actually released must pass the threshold too.
    if texts.count() < min_respondents():
        return ResultsDecision(False, "suppressed"), None
    return view.decision, texts


def answered_count(survey, question) -> int:
    return Answer.objects.filter(
        question=question,
        submission__survey=survey,
        submission__status=SubmissionStatus.SUBMITTED,
    ).count()
