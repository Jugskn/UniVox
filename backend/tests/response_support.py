"""Helpers for Phase 3 tests: a survey with every question type, respondents, answers."""

from __future__ import annotations

from dataclasses import dataclass

from rest_framework.test import APIClient

from apps.responses import services as response_services
from apps.surveys.models import QuestionType, ResultsAudience, ResultsTiming
from tests.survey_support import add_question, make_draft, publish

CHOICE = QuestionType.SINGLE_CHOICE
MULTI = QuestionType.MULTIPLE_CHOICE
RATING = QuestionType.RATING
SHORT = QuestionType.SHORT_TEXT
LONG = QuestionType.LONG_TEXT


def full_survey(org, creator, *, publish_now=True, optional_long=True, **fields):
    """Five questions: single choice, multiple choice (1-2), rating, short text, and an
    optional long text. Results LIVE to EVERYONE unless overridden."""
    fields.setdefault("results_timing", ResultsTiming.LIVE)
    fields.setdefault("results_audience", ResultsAudience.EVERYONE)
    survey = make_draft(org, creator, **fields)
    add_question(survey, CHOICE, options=("Yes", "No", "Unsure"), prompt="Single?")
    add_question(
        survey,
        MULTI,
        options=("Red", "Green", "Blue"),
        prompt="Multi?",
        min_selections=1,
        max_selections=2,
    )
    add_question(survey, RATING, prompt="Rate?")
    add_question(survey, SHORT, prompt="One word?", text_max_length=20)
    add_question(survey, LONG, prompt="Comments?", is_required=not optional_long)
    return publish(survey, creator) if publish_now else survey


def questions(survey) -> dict:
    """{type-ish key: question} for the full survey."""
    qs = list(survey.questions.prefetch_related("options").order_by("position"))
    return {"single": qs[0], "multi": qs[1], "rating": qs[2], "short": qs[3], "long": qs[4]}


def option_ids(question) -> list[str]:
    return [str(o.pk) for o in question.options.order_by("position")]


def answers(survey, *, single=0, multi=(0,), rating=4, short="Fine", long=None) -> dict:
    q = questions(survey)
    items = [
        {"question": str(q["single"].pk), "selected_options": [option_ids(q["single"])[single]]},
        {
            "question": str(q["multi"].pk),
            "selected_options": [option_ids(q["multi"])[i] for i in multi],
        },
        {"question": str(q["rating"].pk), "rating": rating},
        {"question": str(q["short"].pk), "text": short},
    ]
    if long is not None:
        items.append({"question": str(q["long"].pk), "text": long})
    return {"answers": items}


def client(user) -> APIClient:
    c = APIClient()
    c.force_login(user)
    return c


def submit(user, survey, payload=None, **answer_kwargs):
    """Submit through the service (fast path for building data)."""
    return response_services.submit(
        user=user, survey_id=survey.pk, payload=payload or answers(survey, **answer_kwargs)
    )


def respondents(make_user, n: int) -> list:
    return [make_user() for _ in range(n)]


@dataclass
class ResultsEnv:
    admin: object
    creator: object
    org: object
    survey: object
    make_user: object

    def crowd(self, n: int, **answer_kwargs) -> list:
        people = respondents(self.make_user, n)
        for person in people:
            submit(person, self.survey, **answer_kwargs)
        return people


def end_passed(survey, *, seconds_ago: int = 1):
    """Make the survey's scheduled end lie in the past (the scheduler has not run)."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.surveys.models import Survey

    now = timezone.now()
    Survey.objects.filter(pk=survey.pk).update(
        starts_at=now - timedelta(hours=2),
        activated_at=now - timedelta(hours=2),
        ends_at=now - timedelta(seconds=seconds_ago),
    )
