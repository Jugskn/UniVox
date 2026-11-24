"""Synthetic Phase 3 demo data (development only; called by ``seed_demo_data --with-accounts``).

Each demo survey has a fixed id and is built once, together with its responses. A later run
finds the survey and leaves it, and everything answered in it, untouched, so real test
submissions are never overwritten. Responses come from fictional ``demo.respondentNN``
accounts that cannot sign in (no usable password), and they only answer these surveys.

Scenarios: zero responses, below the five-respondent threshold, exactly five, above it with
revisions and a withdrawal, a closed survey with a frozen snapshot and a withdrawal after
closure, moderated public text (approved, rejected and pending), private text, and
different result timings and audiences.
"""

from __future__ import annotations

from django.utils import timezone

from apps.accounts.models import User
from apps.memberships.eligibility import link_user_to_record
from apps.memberships.models import College, MembershipRecord, MembershipStatus, MemberType
from apps.surveys import services as survey_services
from apps.surveys.demo import demo_survey_id
from apps.surveys.models import (
    QuestionType,
    ResultsAudience,
    ResultsTiming,
    Survey,
    TextResponseVisibility,
)

from . import moderation, services
from .models import ModerationStatus, RejectionReason, TextModerationItem

RESPONDENTS = 12
WORDS = ["Busy", "Hopeful", "Tiring", "Exciting", "Calm", "Productive", "Stressful", "Fun", "Long"]
COMMENTS = [
    "More shaded walkways between buildings would help a lot.",
    "Please extend the library hours during finals week.",
    "The new water stations are great, add more.",
    "Shuttle schedules should be posted online.",
    "Wi-Fi in the east wing drops often in the afternoon.",
    "Thanks for asking students.",
]
LIVE_EVERYONE = {"results_timing": ResultsTiming.LIVE, "results_audience": ResultsAudience.EVERYONE}

SURVEYS = [
    ("p3-zero", "Results demo: no responses yet", LIVE_EVERYONE, 0, {}),
    ("p3-below", "Results demo: below the privacy threshold", LIVE_EVERYONE, 3, {}),
    ("p3-five", "Results demo: exactly five respondents", LIVE_EVERYONE, 5, {}),
    (
        "p3-above",
        "Results demo: revisions and a withdrawal",
        {**LIVE_EVERYONE, "allow_response_revision": True},
        9,
        {"revise": 2, "withdraw": 1},
    ),
    (
        "p3-closed",
        "Results demo: closed with a frozen snapshot",
        {
            "results_timing": ResultsTiming.AFTER_CLOSING,
            "results_audience": ResultsAudience.EVERYONE,
        },
        6,
        {"close": True, "withdraw_after_close": 1},
    ),
    (
        "p3-public-text",
        "Results demo: moderated public comments",
        {
            "results_timing": ResultsTiming.LIVE,
            "results_audience": ResultsAudience.ELIGIBLE_MEMBERS,
            "text_response_visibility": TextResponseVisibility.PUBLIC_AFTER_MODERATION,
        },
        6,
        {"moderate": True},
    ),
    (
        "p3-private-text",
        "Results demo: private comments, results after participation",
        {
            "results_timing": ResultsTiming.AFTER_PARTICIPATION,
            "results_audience": ResultsAudience.EVERYONE,
        },
        5,
        {},
    ),
    (
        "p3-creators-only",
        "Results demo: results for the organization only",
        {
            "results_timing": ResultsTiming.LIVE,
            "results_audience": ResultsAudience.CREATORS_AND_ADMINS,
        },
        5,
        {},
    ),
]


def demo_respondents(college: College) -> list[User]:
    people = []
    for n in range(1, RESPONDENTS + 1):
        email = f"demo.respondent{n:02d}@cmu.edu.ph"
        MembershipRecord.objects.get_or_create(
            institutional_email=email,
            defaults={
                "full_name": f"Demo Respondent {n:02d}",
                "member_type": MemberType.STUDENT,
                "college": college,
                "year_level": 1 + n % 4,
                "institutional_id": f"DEMO-R{n:05d}",
                "status": MembershipStatus.ACTIVE,
            },
        )
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(  # no password: these accounts cannot sign in
                email,
                display_name=f"Demo Respondent {n:02d}",
                is_active=True,
                email_verified_at=timezone.now(),
            )
        link_user_to_record(user)
        user.refresh_from_db()
        people.append(user)
    return people


def _questions(survey_id, creator):
    specs = [
        (
            "How do you usually get to campus?",
            QuestionType.SINGLE_CHOICE,
            ["Walk", "Jeepney", "Motorcycle", "Shuttle"],
            True,
        ),
        (
            "Which services did you use this month?",
            QuestionType.MULTIPLE_CHOICE,
            ["Library", "Clinic", "Gym", "Canteen"],
            True,
        ),
        ("Rate the campus Wi-Fi.", QuestionType.RATING, None, True),
        ("One word for this semester:", QuestionType.SHORT_TEXT, None, True),
        ("What should the student council fix first?", QuestionType.LONG_TEXT, None, False),
    ]
    for prompt, qtype, options, required in specs:
        data = {
            "prompt": prompt,
            "question_type": qtype,
            "is_required": required,
            "options": [{"label": o} for o in options or []],
        }
        if qtype == QuestionType.MULTIPLE_CHOICE:
            data.update(min_selections=1, max_selections=2)
        survey_services.create_question(actor=creator, survey_id=survey_id, data=data)


def _payload(survey, i: int) -> dict:
    questions = list(survey.questions.prefetch_related("options").order_by("position"))
    single, multi, rating, short, long_q = questions
    s_opts = [str(o.pk) for o in single.options.order_by("position")]
    m_opts = [str(o.pk) for o in multi.options.order_by("position")]
    items = [
        {"question": str(single.pk), "selected_options": [s_opts[i % len(s_opts)]]},
        {
            "question": str(multi.pk),
            "selected_options": sorted({m_opts[i % 4], m_opts[(i * 3) % 4]}),
        },
        {"question": str(rating.pk), "rating": 1 + (i * 2) % 5},
        {"question": str(short.pk), "text": WORDS[i % len(WORDS)]},
    ]
    if i % 3 != 2:
        items.append({"question": str(long_q.pk), "text": COMMENTS[i % len(COMMENTS)]})
    return {"answers": items}


def _build(slug, title, fields, count, extra, *, organization, creator, admin, people) -> None:
    survey_id = demo_survey_id(slug)
    survey_services.create_survey(
        actor=creator,
        organization=organization,
        data={
            "id": survey_id,
            "title": title,
            "description": "Synthetic Phase 3 demo with fictional respondents.",
            **fields,
        },
    )
    _questions(survey_id, creator)
    survey_services.publish(actor=creator, survey_id=survey_id)
    survey = Survey.objects.get(pk=survey_id)
    for i, person in enumerate(people[:count]):
        services.submit(user=person, survey_id=survey_id, payload=_payload(survey, i))
    for i, person in enumerate(people[: extra.get("revise", 0)]):
        services.revise(user=person, survey_id=survey_id, payload=_payload(survey, i + 5))
    for person in people[count - extra.get("withdraw", 0) : count]:
        services.withdraw(user=person, survey_id=survey_id)
    if extra.get("close"):
        survey_services.close(actor=creator, survey_id=survey_id)
        for person in people[: extra.get("withdraw_after_close", 0)]:
            services.withdraw(user=person, survey_id=survey_id)
    if extra.get("moderate"):
        long_items = list(
            TextModerationItem.objects.filter(
                survey_id=survey_id,
                question__question_type=QuestionType.LONG_TEXT,
                status=ModerationStatus.PENDING,
            ).order_by("id")
        )  # a list: decisions below must not shift the slices
        for item in long_items[:2]:
            moderation.approve(
                actor=admin,
                item_id=item.pk,
                public_text=item.text_answer.body,
                acknowledge_findings=True,
                note="Demo data: synthetic comment.",
            )
        for item in long_items[2:3]:
            moderation.reject(
                actor=admin, item_id=item.pk, reason=RejectionReason.OFF_TOPIC, note="Demo data."
            )


def seed_demo_responses(*, organization, creator, admin) -> int:
    college = College.objects.order_by("code").first()
    people = demo_respondents(college)
    created = 0
    for slug, title, fields, count, extra in SURVEYS:
        if Survey.objects.filter(pk=demo_survey_id(slug)).exists():
            continue  # built on an earlier run: never touch its responses
        _build(
            slug,
            title,
            fields,
            count,
            extra,
            organization=organization,
            creator=creator,
            admin=admin,
            people=people,
        )
        created += 1
    return created
