"""Validation of a whole questionnaire submission (M3.3). Pure: it reads the survey's
questions and options and writes nothing, so a refused submission leaves no trace.

Request shape::

    {"answers": [
        {"question": "<uuid>", "selected_options": ["<uuid>", ...]},   # choice questions
        {"question": "<uuid>", "rating": 4},                            # RATING (1-5)
        {"question": "<uuid>", "text": "..."}                           # SHORT_TEXT / LONG_TEXT
    ]}

Optional questions may be left out, or sent with ``null`` / ``[]`` / blank text. Errors
come back together, keyed by question id, each with a machine-readable code::

    {"error": {"code": "validation_error", "message": "...",
               "details": {"answers": {"<question id>": [{"code": "required", ...}]},
                           "non_field_errors": [{"code": "...", "message": "..."}]}}}
"""

from __future__ import annotations

import unicodedata
import uuid
from dataclasses import dataclass, field

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.surveys.models import RATING_MAX, RATING_MIN, QuestionType

MAX_ANSWER_ITEMS = 200
ANSWER_KEYS = {"question", "selected_options", "rating", "text"}
VALUE_KEY = {
    QuestionType.SINGLE_CHOICE: "selected_options",
    QuestionType.MULTIPLE_CHOICE: "selected_options",
    QuestionType.RATING: "rating",
    QuestionType.SHORT_TEXT: "text",
    QuestionType.LONG_TEXT: "text",
}


class AnswersInvalid(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Some answers are missing or invalid."
    default_code = "validation_error"

    def __init__(self, errors: dict):
        super().__init__()
        self.error_details = errors


@dataclass(frozen=True)
class CleanAnswer:
    question: object
    option_ids: tuple = ()
    rating: int | None = None
    text: str | None = None


@dataclass
class _Errors:
    by_question: dict = field(default_factory=dict)
    general: list = field(default_factory=list)

    def add(self, question_id, code: str, message: str) -> None:
        self.by_question.setdefault(str(question_id), []).append({"code": code, "message": message})

    def add_general(self, code: str, message: str) -> None:
        self.general.append({"code": code, "message": message})

    def raise_if_any(self) -> None:
        if self.by_question or self.general:
            details = {}
            if self.by_question:
                details["answers"] = self.by_question
            if self.general:
                details["non_field_errors"] = self.general
            raise AnswersInvalid(details)


def _uuid(value) -> uuid.UUID | None:
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _clean_text(raw: str, question) -> tuple[str | None, str | None]:
    """Normalized text, or an error code."""
    text = unicodedata.normalize("NFC", raw).replace("\r\n", "\n").replace("\r", "\n")
    if question.question_type == QuestionType.SHORT_TEXT:
        text = " ".join(text.split("\n"))
    allowed = {"\n", "\t"}
    if any(unicodedata.category(ch) in ("Cc", "Cs") and ch not in allowed for ch in text):
        return None, "invalid_characters"
    text = text.strip()
    return text, None


def validate_answers(survey, payload) -> list[CleanAnswer]:
    """Check a full questionnaire against the survey. Raises ``AnswersInvalid``."""
    errors = _Errors()
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), list):
        errors.add_general("invalid_payload", 'Send {"answers": [...]}.')
        errors.raise_if_any()
    unknown_top = set(payload) - {"answers"}
    if unknown_top:
        errors.add_general("unknown_field", "Unknown fields: " + ", ".join(sorted(unknown_top)))
    items = payload["answers"]
    if len(items) > MAX_ANSWER_ITEMS:
        errors.add_general("too_many_answers", f"At most {MAX_ANSWER_ITEMS} answers.")
        errors.raise_if_any()

    questions = {q.pk: q for q in survey.questions.prefetch_related("options")}
    seen: dict = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.add_general("invalid_answer", f"Answer #{index + 1} must be an object.")
            continue
        qid = _uuid(item.get("question"))
        if qid is None:
            errors.add_general("invalid_question", f"Answer #{index + 1} needs a question id.")
            continue
        question = questions.get(qid)
        if question is None:
            # Unknown, or a question of another survey: the same answer either way.
            errors.add(qid, "unknown_question", "This question is not part of the survey.")
            continue
        if qid in seen:
            errors.add(qid, "duplicate_answer", "The question is answered more than once.")
            continue
        extra = set(item) - ANSWER_KEYS
        expected = VALUE_KEY[question.question_type]
        wrong = (set(item) & ANSWER_KEYS) - {"question", expected}
        if extra:
            errors.add(qid, "unknown_field", "Unknown fields: " + ", ".join(sorted(extra)))
        if wrong and any(item.get(k) is not None for k in wrong):
            errors.add(
                qid,
                "wrong_answer_field",
                f"This {question.question_type} question takes '{expected}' only.",
            )
        seen[qid] = item

    clean: list[CleanAnswer] = []
    for question in sorted(questions.values(), key=lambda q: q.position):
        item = seen.get(question.pk)
        answer = _clean_one(question, item, errors) if item is not None else None
        if answer is None and question.is_required and str(question.pk) not in errors.by_question:
            errors.add(question.pk, "required", "This question needs an answer.")
        if answer is not None:
            clean.append(answer)
    errors.raise_if_any()
    return clean


def _clean_one(question, item: dict, errors: _Errors) -> CleanAnswer | None:
    qid = question.pk
    kind = question.question_type
    value = item.get(VALUE_KEY[kind])
    if value is None:
        return None

    if kind in (QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE):
        if not isinstance(value, list):
            errors.add(qid, "invalid_type", "'selected_options' must be a list of option ids.")
            return None
        if not value:
            return None
        valid = {o.pk for o in question.options.all()}
        ids = []
        for raw in value:
            oid = _uuid(raw)
            if oid is None or oid not in valid:
                errors.add(qid, "unknown_option", "An option does not belong to this question.")
                return None
            ids.append(oid)
        if len(set(ids)) != len(ids):
            errors.add(qid, "duplicate_selection", "An option is selected more than once.")
            return None
        if kind == QuestionType.SINGLE_CHOICE:
            low = high = 1
        else:
            low = question.min_selections or 1
            high = question.max_selections or len(valid)
        if not low <= len(ids) <= high:
            message = (
                "Select exactly one option."
                if low == high == 1
                else f"Select between {low} and {high} options."
            )
            errors.add(qid, "selection_count", message)
            return None
        return CleanAnswer(question=question, option_ids=tuple(ids))

    if kind == QuestionType.RATING:
        if isinstance(value, bool) or not isinstance(value, int):
            errors.add(qid, "invalid_type", "'rating' must be a whole number.")
            return None
        if not RATING_MIN <= value <= RATING_MAX:
            errors.add(qid, "out_of_range", f"Ratings go from {RATING_MIN} to {RATING_MAX}.")
            return None
        return CleanAnswer(question=question, rating=value)

    # SHORT_TEXT / LONG_TEXT
    if not isinstance(value, str):
        errors.add(qid, "invalid_type", "'text' must be a string.")
        return None
    text, problem = _clean_text(value, question)
    if problem:
        errors.add(qid, problem, "The text contains control characters.")
        return None
    if not text:
        return None
    limit = question.text_max_length
    if len(text) > limit:
        errors.add(qid, "too_long", f"At most {limit} characters.")
        return None
    return CleanAnswer(question=question, text=text)
