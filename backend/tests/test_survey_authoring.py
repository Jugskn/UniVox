"""M2.1-M2.3: survey drafts, questions and options, locking, organization ownership."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.organizations.services import revoke_accreditation
from apps.surveys.models import Question, QuestionOption, QuestionType, Survey, SurveyStatus
from tests.survey_support import add_question, make_draft, make_org, published, ready_draft

pytestmark = pytest.mark.django_db

BASE = "/api/v1/creator/surveys/"


def q_url(survey, question=None, suffix=""):
    base = f"{BASE}{survey.pk}/questions/"
    return f"{base}{question.pk}/" if question else f"{base}{suffix}"


# --- Survey drafts --------------------------------------------------------------------------


def test_creator_creates_a_draft_with_settings(survey_env, other_college):
    body = {
        "organization": str(survey_env.org.pk),
        "title": "  Library hours  ",
        "description": "Line one\nLine two",
        "language": "fil",
        "open_to_faculty": False,
        "eligible_colleges": ["COE"],
        "eligible_year_levels": [3, 1, 3],
        "discoverability": "ELIGIBLE_ONLY",
        "results_timing": "LIVE",
        "results_audience": "EVERYONE",
        "allow_response_revision": True,
        "text_response_visibility": "PUBLIC_AFTER_MODERATION",
    }
    res = survey_env.client("creator").post(BASE, body, format="json")
    assert res.status_code == 201, res.content
    data = res.json()
    assert data["status"] == "DRAFT"
    assert data["title"] == "Library hours"
    assert data["eligible_colleges"] == ["COE"]
    assert data["eligible_year_levels"] == [1, 3]
    assert data["organization_detail"]["name"] == survey_env.org.name
    assert data["eligibility"]["label"] == "Students of COE (student year levels 1, 3)"
    assert data["results"] == {
        "timing": "LIVE",
        "audience": "EVERYONE",
        "text_responses": "PUBLIC_AFTER_MODERATION",
    }
    assert "title" in data["editable_fields"]
    survey = Survey.objects.get(pk=data["id"])
    assert survey.created_by == survey_env.creator
    assert AuditEvent.objects.filter(action="survey.created", target_id=str(survey.pk)).exists()


def test_defaults_are_private_and_conservative(survey_env):
    res = survey_env.client("creator").post(
        BASE, {"organization": str(survey_env.org.pk), "title": "T"}, format="json"
    )
    data = res.json()
    assert data["discoverability"] == "PUBLIC"
    assert data["results"]["timing"] == "AFTER_CLOSING"
    assert data["results"]["audience"] == "ELIGIBLE_MEMBERS"
    assert data["results"]["text_responses"] == "PRIVATE"
    assert data["allow_response_revision"] is False
    assert data["language"] == "en"


def test_cannot_create_for_another_organization(survey_env):
    other = make_org()
    res = survey_env.client("creator").post(
        BASE, {"organization": str(other.pk), "title": "T"}, format="json"
    )
    assert res.status_code == 400
    assert "organization" in res.json()["error"]["details"]


def test_revoked_organization_ends_creator_access(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    revoke_accreditation(actor=survey_env.admin, organization_id=survey_env.org.pk, reason="r")
    res = survey_env.client("creator").get(f"{BASE}{survey.pk}/")
    assert res.status_code == 403  # no active creator assignment remains


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"title": "   "}, "title"),
        ({"title": "Bad\x07title"}, "title"),
        ({"title": "T", "open_to_students": False, "open_to_faculty": False}, "open_to_students"),
        (
            {"title": "T", "open_to_students": False, "eligible_year_levels": [1]},
            "eligible_year_levels",
        ),
        ({"title": "T", "eligible_year_levels": [7]}, "eligible_year_levels"),
        ({"title": "T", "eligible_colleges": ["NOPE"]}, "eligible_colleges"),
        ({"title": "T", "results_timing": "SOMETIMES"}, "results_timing"),
        ({"title": "T", "results_audience": "FRIENDS"}, "results_audience"),
        ({"title": "T", "language": "xx"}, "language"),
        (
            {
                "title": "T",
                "starts_at": "2030-01-02T00:00:00Z",
                "ends_at": "2030-01-01T00:00:00Z",
            },
            "ends_at",
        ),
    ],
)
def test_draft_validation(survey_env, body, field):
    res = survey_env.client("creator").post(
        BASE, {"organization": str(survey_env.org.pk), **body}, format="json"
    )
    assert res.status_code == 400, res.content
    assert field in res.json()["error"]["details"]


def test_draft_settings_are_editable(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/",
        {"title": "New", "results_timing": "LIVE", "eligible_colleges": ["CAS"]},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert res.json()["eligible_colleges"] == ["CAS"]
    event = AuditEvent.objects.filter(action="survey.updated").latest("id")
    assert event.payload["fields"] == ["eligible_colleges", "results_timing", "title"]


def test_organization_cannot_change(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    other = make_org()
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/", {"organization": str(other.pk)}, format="json"
    )
    assert res.status_code == 200
    survey.refresh_from_db()
    assert survey.organization == survey_env.org


def test_put_is_not_allowed(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").put(f"{BASE}{survey.pk}/", {"title": "x"}, format="json")
    assert res.status_code == 405


def test_drafts_of_other_organizations_are_invisible(survey_env, make_user):
    other_creator = make_user()
    other_org = make_org()
    from tests.survey_support import assign_creator

    assign_creator(other_org, other_creator, survey_env.admin)
    foreign = make_draft(other_org, other_creator)
    mine = make_draft(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    assert client.get(f"{BASE}{foreign.pk}/").status_code == 404
    assert client.patch(f"{BASE}{foreign.pk}/", {"title": "x"}, format="json").status_code == 404
    assert client.delete(f"{BASE}{foreign.pk}/").status_code == 404
    assert client.get(q_url(foreign)).status_code == 404
    ids = [s["id"] for s in client.get(BASE).json()["results"]]
    assert ids == [str(mine.pk)]


def test_fellow_creators_share_the_organization_workspace(survey_env, make_user):
    from tests.survey_support import assign_creator

    colleague = make_user()
    assign_creator(survey_env.org, colleague, survey_env.admin)
    survey = make_draft(survey_env.org, survey_env.creator)
    from rest_framework.test import APIClient

    client = APIClient()
    client.force_login(colleague)
    assert client.patch(f"{BASE}{survey.pk}/", {"title": "Ours"}, format="json").status_code == 200


def test_delete_draft_only(survey_env):
    draft = make_draft(survey_env.org, survey_env.creator)
    live = published(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    assert client.delete(f"{BASE}{draft.pk}/").status_code == 204
    assert not Survey.objects.filter(pk=draft.pk).exists()
    assert AuditEvent.objects.filter(
        action="survey.draft_deleted", target_id=str(draft.pk)
    ).exists()
    res = client.delete(f"{BASE}{live.pk}/")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "invalid_transition"


# --- Locking after publication ------------------------------------------------------------


def test_substantive_fields_lock_after_publication(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    for body in (
        {"title": "Changed"},
        {"results_timing": "LIVE"},
        {"results_audience": "EVERYONE"},
        {"allow_response_revision": True},
        {"open_to_faculty": False},
        {"eligible_colleges": ["CAS"]},
        {"discoverability": "ELIGIBLE_ONLY"},
        {"text_response_visibility": "PUBLIC_AFTER_MODERATION"},
    ):
        res = client.patch(f"{BASE}{survey.pk}/", body, format="json")
        assert res.status_code == 409, body
        assert res.json()["error"]["code"] == "survey_locked"


def test_unchanged_values_do_not_trip_the_lock(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/",
        {"title": survey.title, "results_timing": survey.results_timing, "description": "Hi"},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert res.json()["description"] == "Hi"


def test_whitelisted_edits_after_publication(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    later = timezone.now() + timedelta(days=5)
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/",
        {"description": "Updated", "cover_alt_text": "Students", "ends_at": later.isoformat()},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert sorted(res.json()["editable_fields"]) == ["cover_alt_text", "description", "ends_at"]
    event = AuditEvent.objects.filter(action="survey.updated").latest("id")
    assert event.payload == {
        "fields": ["cover_alt_text", "description", "ends_at"],
        "status": "ACTIVE",
    }


def test_published_end_must_stay_in_the_future(survey_env):
    survey = published(
        survey_env.org, survey_env.creator, ends_at=timezone.now() + timedelta(days=1)
    )
    past = timezone.now() - timedelta(minutes=1)
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/", {"ends_at": past.isoformat()}, format="json"
    )
    assert res.status_code == 400
    res = survey_env.client("creator").patch(
        f"{BASE}{survey.pk}/", {"ends_at": None}, format="json"
    )
    assert res.status_code == 400


def test_questions_lock_after_publication(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    question = survey.questions.get()
    client = survey_env.client("creator")
    create = client.post(q_url(survey), {"prompt": "P", "question_type": "RATING"}, format="json")
    assert create.status_code == 409
    assert create.json()["error"]["code"] == "survey_locked"
    assert client.patch(q_url(survey, question), {"prompt": "X"}, format="json").status_code == 409
    assert client.delete(q_url(survey, question)).status_code == 409
    reorder = client.post(
        q_url(survey, suffix="reorder/"), {"question_ids": [str(question.pk)]}, format="json"
    )
    assert reorder.status_code == 409
    # Reading is still fine.
    assert client.get(q_url(survey)).status_code == 200


# --- Questions and options ----------------------------------------------------------------


def test_create_each_question_type(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    bodies = [
        {
            "prompt": "Pick one",
            "question_type": "SINGLE_CHOICE",
            "options": [{"label": "A"}, {"label": "B"}],
        },
        {
            "prompt": "Pick some",
            "question_type": "MULTIPLE_CHOICE",
            "min_selections": 1,
            "max_selections": 2,
            "options": [{"label": "A"}, {"label": "B"}, {"label": "C"}],
        },
        {"prompt": "Rate it", "question_type": "RATING", "is_required": False},
        {"prompt": "Short", "question_type": "SHORT_TEXT"},
        {"prompt": "Long", "question_type": "LONG_TEXT", "text_max_length": 3000},
    ]
    for body in bodies:
        res = client.post(q_url(survey), body, format="json")
        assert res.status_code == 201, res.content
    items = client.get(q_url(survey)).json()
    assert [q["position"] for q in items] == [1, 2, 3, 4, 5]
    assert items[0]["config"] == {"selection": {"min": 1, "max": 1}}
    assert items[1]["config"] == {"selection": {"min": 1, "max": 2}}
    assert items[2]["config"] == {"scale": {"min": 1, "max": 5}}
    assert items[2]["is_required"] is False
    assert items[3]["config"] == {"max_length": 200}
    assert items[4]["config"] == {"max_length": 3000}
    assert [o["label"] for o in items[1]["options"]] == ["A", "B", "C"]
    assert AuditEvent.objects.filter(action="survey.question_created").count() == 5


def test_multiple_choice_defaults_max_to_option_count(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").post(
        q_url(survey),
        {
            "prompt": "P",
            "question_type": "MULTIPLE_CHOICE",
            "options": [{"label": "A"}, {"label": "B"}, {"label": "C"}],
        },
        format="json",
    )
    assert res.json()["config"] == {"selection": {"min": 1, "max": 3}}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"prompt": "", "question_type": "RATING"}, "prompt"),
        ({"prompt": "  ", "question_type": "RATING"}, "prompt"),
        ({"prompt": "P"}, "question_type"),
        ({"prompt": "P", "question_type": "RANKING"}, "question_type"),
        ({"prompt": "P", "question_type": "RATING", "options": [{"label": "A"}]}, "options"),
        ({"prompt": "P", "question_type": "SHORT_TEXT", "options": [{"label": "A"}]}, "options"),
        (
            {
                "prompt": "P",
                "question_type": "SINGLE_CHOICE",
                "options": [{"label": "Yes"}, {"label": "yes"}],
            },
            "options",
        ),
        ({"prompt": "P", "question_type": "SINGLE_CHOICE", "options": [{"label": " "}]}, "options"),
        (
            {
                "prompt": "P",
                "question_type": "MULTIPLE_CHOICE",
                "min_selections": 3,
                "max_selections": 2,
            },
            "max_selections",
        ),
        (
            {"prompt": "P", "question_type": "MULTIPLE_CHOICE", "min_selections": 0},
            "min_selections",
        ),
        ({"prompt": "P", "question_type": "SHORT_TEXT", "text_max_length": 501}, "text_max_length"),
        ({"prompt": "P", "question_type": "LONG_TEXT", "text_max_length": 6000}, "text_max_length"),
        (
            {
                "prompt": "P",
                "question_type": "SINGLE_CHOICE",
                "options": [{"label": f"O{i}"} for i in range(21)],
            },
            "options",
        ),
    ],
)
def test_question_validation(survey_env, body, field):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").post(q_url(survey), body, format="json")
    assert res.status_code == 400, res.content
    assert field in res.json()["error"]["details"]
    assert not Question.objects.filter(survey=survey).exists()


def test_selection_limits_are_ignored_for_other_types(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").post(
        q_url(survey),
        {"prompt": "P", "question_type": "RATING", "min_selections": 2, "text_max_length": 9},
        format="json",
    )
    assert res.status_code == 201
    q = Question.objects.get(pk=res.json()["id"])
    assert (q.min_selections, q.max_selections, q.text_max_length) == (None, None, None)


def test_option_replacement_keeps_stable_ids(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    question = add_question(survey, options=("Red", "Green", "Blue"))
    red, green, blue = question.options.order_by("position")
    res = survey_env.client("creator").patch(
        q_url(survey, question),
        {
            "options": [
                {"id": str(blue.pk), "label": "Blue"},
                {"id": str(red.pk), "label": "Green"},  # rename onto a label in use
                {"label": "Yellow"},
            ]
        },
        format="json",
    )
    assert res.status_code == 200, res.content
    options = res.json()["options"]
    assert [o["label"] for o in options] == ["Blue", "Green", "Yellow"]
    assert options[0]["id"] == str(blue.pk)
    assert options[1]["id"] == str(red.pk)
    assert not QuestionOption.objects.filter(pk=green.pk).exists()
    assert [o["position"] for o in options] == [1, 2, 3]
    event = AuditEvent.objects.filter(action="survey.question_updated").latest("id")
    assert "options" in event.payload["fields"]


def test_option_ids_from_another_question_are_rejected(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    first = add_question(survey)
    second = add_question(survey)
    foreign = second.options.first()
    res = survey_env.client("creator").patch(
        q_url(survey, first),
        {"options": [{"id": str(foreign.pk), "label": "X"}, {"label": "Y"}]},
        format="json",
    )
    assert res.status_code == 400
    assert foreign.question_id == second.pk
    assert first.options.count() == 2


def test_changing_type_drops_options_and_resets_config(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    question = add_question(survey, QuestionType.MULTIPLE_CHOICE, max_selections=2)
    res = survey_env.client("creator").patch(
        q_url(survey, question), {"question_type": "LONG_TEXT"}, format="json"
    )
    assert res.status_code == 200, res.content
    question.refresh_from_db()
    assert question.options.count() == 0
    assert (question.min_selections, question.max_selections) == (None, None)
    assert question.text_max_length == 2000


def test_reorder_questions(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    a, b, c = (add_question(survey) for _ in range(3))
    res = survey_env.client("creator").post(
        q_url(survey, suffix="reorder/"),
        {"question_ids": [str(c.pk), str(a.pk), str(b.pk)]},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert [q["id"] for q in res.json()] == [str(c.pk), str(a.pk), str(b.pk)]
    assert [q["position"] for q in res.json()] == [1, 2, 3]


@pytest.mark.parametrize("mode", ["missing", "duplicate", "foreign"])
def test_reorder_requires_an_exact_permutation(survey_env, mode):
    survey = make_draft(survey_env.org, survey_env.creator)
    a, b = add_question(survey), add_question(survey)
    other = add_question(make_draft(survey_env.org, survey_env.creator))
    ids = {
        "missing": [a.pk],
        "duplicate": [a.pk, a.pk],
        "foreign": [a.pk, other.pk],
    }[mode]
    res = survey_env.client("creator").post(
        q_url(survey, suffix="reorder/"), {"question_ids": [str(i) for i in ids]}, format="json"
    )
    assert res.status_code == 400
    assert list(survey.questions.order_by("position").values_list("pk", flat=True)) == [a.pk, b.pk]


def test_delete_question_renumbers(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    a, b, c = (add_question(survey) for _ in range(3))
    assert survey_env.client("creator").delete(q_url(survey, b)).status_code == 204
    assert list(survey.questions.order_by("position").values_list("pk", "position")) == [
        (a.pk, 1),
        (c.pk, 2),
    ]


def test_question_limit(survey_env, settings):
    settings.UNIVOX_SURVEY = {**settings.UNIVOX_SURVEY, "MAX_QUESTIONS": 2}
    survey = make_draft(survey_env.org, survey_env.creator)
    client = survey_env.client("creator")
    for _ in range(2):
        assert (
            client.post(
                q_url(survey), {"prompt": "P", "question_type": "RATING"}, format="json"
            ).status_code
            == 201
        )
    res = client.post(q_url(survey), {"prompt": "P", "question_type": "RATING"}, format="json")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "business_rule_violation"


def test_question_of_another_survey_is_not_found(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    other = make_draft(survey_env.org, survey_env.creator)
    question = add_question(other)
    assert survey_env.client("creator").get(q_url(survey, question)).status_code == 404


# --- Database constraints (defence in depth) -------------------------------------------


def test_db_rejects_duplicate_positions_and_labels(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    question = add_question(survey)
    with pytest.raises(IntegrityError), transaction.atomic():
        Question.objects.create(
            survey=survey, position=1, prompt="Dup", question_type=QuestionType.RATING
        )
        # The position constraint is deferred (for reordering); check it now.
        connection.cursor().execute("SET CONSTRAINTS ALL IMMEDIATE")
    with pytest.raises(IntegrityError), transaction.atomic():
        QuestionOption.objects.create(question=question, position=9, label="YES")


@pytest.mark.parametrize(
    "fields",
    [
        {"question_type": QuestionType.RATING, "min_selections": 1},
        {"question_type": QuestionType.MULTIPLE_CHOICE, "min_selections": 0},
        {"question_type": QuestionType.MULTIPLE_CHOICE, "min_selections": 3, "max_selections": 2},
        {"question_type": QuestionType.SHORT_TEXT, "text_max_length": 501},
        {"question_type": QuestionType.SINGLE_CHOICE, "text_max_length": 10},
        {"question_type": QuestionType.RATING, "prompt": ""},
    ],
)
def test_db_question_check_constraints(survey_env, fields):
    survey = make_draft(survey_env.org, survey_env.creator)
    fields.setdefault("prompt", "P")
    with pytest.raises(IntegrityError), transaction.atomic():
        Question.objects.create(survey=survey, position=1, **fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"open_to_students": False, "open_to_faculty": False},
        {"open_to_students": False, "eligible_year_levels": [1]},
        {"eligible_year_levels": [0]},
        {"status": SurveyStatus.ACTIVE},  # published state without timestamps
    ],
)
def test_db_survey_check_constraints(survey_env, fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_draft(survey_env.org, survey_env.creator, **fields)


# --- Preview and readiness --------------------------------------------------------------


def test_preview_matches_participant_questionnaire(survey_env):
    survey = ready_draft(survey_env.org, survey_env.creator)
    add_question(survey, QuestionType.RATING)
    res = survey_env.client("creator").get(f"{BASE}{survey.pk}/preview/")
    assert res.status_code == 200
    data = res.json()
    assert data["survey"]["status"] == "DRAFT"
    assert [q["question_type"] for q in data["questions"]] == ["SINGLE_CHOICE", "RATING"]
    assert "Voluntary-response" in data["methodology_note"]
    assert "min_selections" not in data["questions"][0]  # participant shape


def test_readiness_reports_blocking_issues_and_warnings(survey_env):
    survey = make_draft(
        survey_env.org,
        survey_env.creator,
        results_timing="AFTER_PARTICIPATION",
        results_audience="EVERYONE",
    )
    res = survey_env.client("creator").get(f"{BASE}{survey.pk}/readiness/")
    data = res.json()
    assert data["ready"] is False
    assert [i["code"] for i in data["issues"]] == ["no_questions"]
    assert {w["code"] for w in data["warnings"]} == {"no_end_time", "participation_gates_results"}

    add_question(survey, options=("Only one",))
    add_question(survey, QuestionType.MULTIPLE_CHOICE, options=("A", "B"), min_selections=3)
    codes = [
        i["code"]
        for i in survey_env.client("creator").get(f"{BASE}{survey.pk}/readiness/").json()["issues"]
    ]
    assert codes == ["too_few_options", "min_selections_exceed_options"]


def test_readiness_flags_a_past_end(survey_env):
    survey = ready_draft(
        survey_env.org, survey_env.creator, ends_at=timezone.now() - timedelta(hours=1)
    )
    codes = [
        i["code"]
        for i in survey_env.client("creator").get(f"{BASE}{survey.pk}/readiness/").json()["issues"]
    ]
    assert codes == ["ends_at_not_future"]


def test_max_selection_above_option_count_blocks(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    add_question(survey, QuestionType.MULTIPLE_CHOICE, options=("A", "B"), max_selections=3)
    codes = [
        i["code"]
        for i in survey_env.client("creator").get(f"{BASE}{survey.pk}/readiness/").json()["issues"]
    ]
    assert codes == ["max_selections_exceed_options"]


def test_inactive_college_warning(survey_env, other_college):
    survey = ready_draft(survey_env.org, survey_env.creator)
    from apps.surveys.models import SurveyEligibleCollege

    SurveyEligibleCollege.objects.create(survey=survey, college=other_college)
    other_college.is_active = False
    other_college.save()
    data = survey_env.client("creator").get(f"{BASE}{survey.pk}/readiness/").json()
    assert data["ready"] is True
    assert "inactive_college" in {w["code"] for w in data["warnings"]}
