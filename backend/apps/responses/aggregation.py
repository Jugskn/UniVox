"""Aggregation engine (M3.7) and small-group suppression (M3.8, D-029).

Two layers, kept apart on purpose:

``internal_aggregates(survey)``
    Exact counts of the survey's valid (SUBMITTED) submissions: respondents, answers per
    question, selections per option, ratings per value, text answers per question. For a
    survey that stopped accepting responses it reads the frozen snapshot (D-027). This
    dict never leaves the server as is.

``render(survey, internal)``
    The only way out. It applies the threshold to every number it releases:

    * fewer than ``MIN_RESPONDENTS`` (5) distinct valid respondents: no counts, no
      percentages, no means, no respondent total, for anyone (oversight included);
    * a question answered by fewer than five respondents: that question's figures are
      withheld, including its answered count;
    * there are no filters or subgroup breakdowns at all. Submissions store no membership
      attributes, so a breakdown by college, year level or member type cannot be computed,
      which is the D-029 "omit rather than weaken" option.

Percentages use the question's answered count as the base, so a skipped optional question
never inflates or deflates other questions; multiple-choice percentages can add up to
more than 100. No combined percentage across questions is computed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from statistics import median

from django.conf import settings
from django.db.models import Count

from apps.surveys.models import CHOICE_TYPES, METHODOLOGY_NOTE, QuestionType, SurveyStatus

from .models import AggregateSnapshot, Answer, AnswerSelection, Submission, SubmissionStatus

AGGREGATE_FORMAT = 1
BASIS_NOTE = (
    "Counts include each respondent's current answer once; revisions replace earlier answers "
    "and withdrawn responses are excluded. Percentages are of the respondents who answered "
    "that question. Results are withheld until at least {n} people have responded, which "
    "lowers but does not remove the risk of identifying someone."
)


def min_respondents() -> int:
    return max(5, int(settings.UNIVOX_RESULTS["MIN_RESPONDENTS"]))


def band(count: int | None) -> dict:
    """A count that may be small: released only at or above the threshold."""
    threshold = min_respondents()
    if count is None or count < threshold:
        return {"count": None, "suppressed": True, "minimum": threshold}
    return {"count": count, "suppressed": False, "minimum": threshold}


def compute_live(survey) -> dict:
    """Exact aggregates from the current valid submissions."""
    valid = {"submission__survey": survey, "submission__status": SubmissionStatus.SUBMITTED}
    respondents = Submission.objects.filter(
        survey=survey, status=SubmissionStatus.SUBMITTED
    ).count()
    questions: dict[str, dict] = {}
    for question in survey.questions.all():
        questions[str(question.pk)] = {"answered": 0, "options": {}, "ratings": {}}
    for row in Answer.objects.filter(**valid).values("question").annotate(n=Count("id")):
        questions[str(row["question"])]["answered"] = row["n"]
    for row in (
        AnswerSelection.objects.filter(
            answer__submission__survey=survey,
            answer__submission__status=SubmissionStatus.SUBMITTED,
        )
        .values("answer__question", "option")
        .annotate(n=Count("id"))
    ):
        questions[str(row["answer__question"])]["options"][str(row["option"])] = row["n"]
    for row in (
        Answer.objects.filter(rating__isnull=False, **valid)
        .values("question", "rating")
        .annotate(n=Count("id"))
    ):
        questions[str(row["question"])]["ratings"][str(row["rating"])] = row["n"]
    return {"format": AGGREGATE_FORMAT, "respondents": respondents, "questions": questions}


def snapshot_for(survey) -> AggregateSnapshot | None:
    return AggregateSnapshot.objects.filter(survey=survey).first()


def internal_aggregates(survey) -> tuple[dict, str]:
    """(aggregates, source). Source ``FINAL_SNAPSHOT`` once frozen, else ``LIVE``."""
    snapshot = snapshot_for(survey)
    if snapshot is not None:
        return snapshot.data, "FINAL_SNAPSHOT"
    return compute_live(survey), "LIVE"


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 1) if whole else 0.0


def _rating_summary(ratings: dict, answered: int) -> dict:
    values = []
    distribution = []
    for value in range(1, 6):
        count = int(ratings.get(str(value), 0))
        values.extend([value] * count)
        distribution.append({"value": value, "count": count, "percent": _pct(count, answered)})
    return {
        "distribution": distribution,
        "mean": round(sum(values) / len(values), 2) if values else None,
        "median": median(values) if values else None,
        "scale": {"min": 1, "max": 5},
    }


def render(survey, internal: dict, *, source: str, public_text_counts: dict | None = None) -> dict:
    """The releasable results document. Every figure passes the D-029 threshold."""
    threshold = min_respondents()
    respondents = int(internal["respondents"])
    survey_suppressed = respondents < threshold
    questions = []
    for question in survey.questions.prefetch_related("options").order_by("position"):
        stats = internal["questions"].get(str(question.pk), {"answered": 0})
        answered = int(stats.get("answered", 0))
        item = {
            "id": str(question.pk),
            "position": question.position,
            "prompt": question.prompt,
            "question_type": question.question_type,
            "is_required": question.is_required,
        }
        if survey_suppressed or answered < threshold:
            item.update({"suppressed": True, "answered": None})
            questions.append(item)
            continue
        item.update({"suppressed": False, "answered": answered})
        if question.question_type in CHOICE_TYPES:
            counts = stats.get("options", {})
            item["options"] = [
                {
                    "id": str(option.pk),
                    "label": option.label,
                    "count": int(counts.get(str(option.pk), 0)),
                    "percent": _pct(int(counts.get(str(option.pk), 0)), answered),
                }
                for option in question.options.all()
            ]
            if question.question_type == QuestionType.MULTIPLE_CHOICE:
                item["note"] = "Respondents could pick several options; totals exceed 100%."
        elif question.question_type == QuestionType.RATING:
            item["rating"] = _rating_summary(stats.get("ratings", {}), answered)
        else:
            item["text"] = {
                "answer_count": answered,
                "public_excerpts": (public_text_counts or {}).get(str(question.pk), 0),
            }
        questions.append(item)
    return {
        "survey": str(survey.pk),
        "status": survey.effective_status(),
        "source": source,
        "suppressed": survey_suppressed,
        "respondents": band(respondents),
        "questions": questions,
        "methodology_note": METHODOLOGY_NOTE,
        "basis_note": BASIS_NOTE.format(n=threshold),
    }


def released_digest(document: dict) -> str:
    """An opaque version of a released results document, for WebSocket notifications.

    Keyed, so it cannot be brute-forced from guessed counts. While results are
    suppressed the document carries no counts, so the digest does not change with each
    new response and notifications cannot be used to count respondents.
    """
    stable = {k: v for k, v in document.items() if k not in ("status",)}
    payload = json.dumps(stable, sort_keys=True, separators=(",", ":")).encode()
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, b"univox:results-digest:" + payload, hashlib.sha256).hexdigest()[:24]


def accepts_new_answers(survey) -> bool:
    return survey.effective_status() == SurveyStatus.ACTIVE
