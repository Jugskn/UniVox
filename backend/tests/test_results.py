"""M3.7-M3.9: aggregation, D-029 suppression, timing x audience, oversight, snapshots."""

from __future__ import annotations

import json

import pytest
from rest_framework.test import APIClient

from apps.memberships.models import MemberType
from apps.organizations.services import end_assignment, revoke_accreditation
from apps.responses.aggregation import compute_live, render
from apps.responses.models import AggregateSnapshot
from apps.surveys import services as survey_services
from apps.surveys.models import ResultsAudience, ResultsTiming, Survey
from tests.response_support import answers, client, full_survey, option_ids, questions, submit

pytestmark = pytest.mark.django_db


def results(user, survey, prefix=""):
    c = client(user) if user is not None else APIClient()
    return c.get(f"/api/v1/{prefix}surveys/{survey.pk}/results/")


def numbers_in(document) -> list:
    """Every integer or float anywhere in a released document."""
    found = []

    def walk(value):
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            found.append(value)
        elif isinstance(value, dict):
            for k, v in value.items():
                if k not in ("position", "minimum", "min", "max", "value"):
                    walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(document)
    return found


# --- Aggregation correctness ------------------------------------------------------------------


def test_aggregates_are_correct_per_question(results_env):
    survey = results_env.survey
    plan = [
        dict(single=0, multi=(0, 1), rating=5, long="a"),
        dict(single=0, multi=(1,), rating=4),
        dict(single=1, multi=(1, 2), rating=4),
        dict(single=2, multi=(0,), rating=2, long="b"),
        dict(single=0, multi=(2,), rating=1),
        dict(single=1, multi=(0, 2), rating=5),
    ]
    for kwargs in plan:
        submit(results_env.make_user(), survey, **kwargs)
    body = results(None, survey).json()
    assert body["suppressed"] is False and body["respondents"]["count"] == 6
    assert body["source"] == "LIVE"
    by_id = {q["id"]: q for q in body["questions"]}
    q = questions(survey)
    single = by_id[str(q["single"].pk)]
    assert [o["count"] for o in single["options"]] == [3, 2, 1]
    assert [o["percent"] for o in single["options"]] == [50.0, 33.3, 16.7]
    multi = by_id[str(q["multi"].pk)]
    assert [o["count"] for o in multi["options"]] == [3, 3, 3]
    assert multi["answered"] == 6 and "note" in multi
    rating = by_id[str(q["rating"].pk)]["rating"]
    assert [d["count"] for d in rating["distribution"]] == [1, 1, 0, 2, 2]
    assert rating["mean"] == 3.5 and rating["median"] == 4.0
    long_q = by_id[str(q["long"].pk)]
    assert long_q["suppressed"] is True and long_q["answered"] is None  # only 2 answered
    short_q = by_id[str(q["short"].pk)]
    assert short_q["text"] == {"answer_count": 6, "public_excerpts": 0}
    assert "not a representative sample" in body["methodology_note"]
    assert "options" not in long_q and "text" not in long_q


def test_no_combined_percentage_and_no_breakdowns(results_env):
    results_env.crowd(5)
    body = results(None, results_env.survey).json()
    assert set(body) == {
        "survey",
        "status",
        "source",
        "suppressed",
        "respondents",
        "questions",
        "methodology_note",
        "basis_note",
        "access",
    }
    text = json.dumps(body)
    for word in ("college", "year_level", "member_type", "breakdown", "overall_percent"):
        assert word not in text


def test_revisions_do_not_double_count(results_env):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    people = results_env.crowd(5, single=0)
    from apps.responses import services

    services.revise(user=people[0], survey_id=survey.pk, payload=answers(survey, single=1))
    services.revise(user=people[0], survey_id=survey.pk, payload=answers(survey, single=2))
    body = results(None, survey).json()
    assert body["respondents"]["count"] == 5
    single = body["questions"][0]
    assert [o["count"] for o in single["options"]] == [4, 0, 1]


def test_query_parameters_cannot_filter_results(results_env):
    results_env.crowd(5)
    plain = results(None, results_env.survey).json()
    filtered = (
        APIClient()
        .get(
            f"/api/v1/surveys/{results_env.survey.pk}/results/?college=CAS&year_level=2&member_type=STUDENT"
        )
        .json()
    )
    assert plain == filtered


# --- D-029 suppression -------------------------------------------------------------------------


@pytest.mark.parametrize("n,visible", [(0, False), (1, False), (4, False), (5, True), (6, True)])
def test_threshold_for_every_viewer(results_env, n, visible):
    results_env.crowd(n)
    viewers = {
        "visitor": None,
        "member": results_env.make_user(),
        "creator": results_env.creator,
        "admin": results_env.admin,
    }
    for name, viewer in viewers.items():
        body = results(viewer, results_env.survey).json()
        assert body["suppressed"] is (not visible), name
        if visible:
            assert body["respondents"]["count"] == n
        else:
            assert body["respondents"] == {"count": None, "suppressed": True, "minimum": 5}
            assert numbers_in(body) == [], (name, numbers_in(body))
            assert all(q["suppressed"] and q["answered"] is None for q in body["questions"])
    for prefix, viewer in (("creator/", results_env.creator), ("admin/", results_env.admin)):
        body = results(viewer, results_env.survey, prefix).json()
        assert body["suppressed"] is (not visible)
        assert body["access"]["oversight"] is True
        if not visible:
            assert numbers_in(body) == []


def test_withdrawal_below_threshold_suppresses_again(results_env):
    people = results_env.crowd(5)
    assert results(None, results_env.survey).json()["suppressed"] is False
    from apps.responses import services

    services.withdraw(user=people[0], survey_id=results_env.survey.pk)
    body = results(None, results_env.survey).json()
    assert body["suppressed"] is True and numbers_in(body) == []


def test_optional_question_has_its_own_threshold(results_env):
    survey = results_env.survey
    for i in range(6):
        submit(results_env.make_user(), survey, long="x" if i < 4 else None)
    long_q = results(None, survey).json()["questions"][4]
    assert long_q["suppressed"] is True and long_q["answered"] is None
    submit(results_env.make_user(), survey, long="y")
    long_q = results(None, survey).json()["questions"][4]
    assert long_q["suppressed"] is False and long_q["answered"] == 5


def test_threshold_cannot_be_lowered_by_settings(results_env, settings):
    settings.UNIVOX_RESULTS = {"MIN_RESPONDENTS": 1, "NOTIFY_COALESCE_SECONDS": 0}
    results_env.crowd(2)
    assert results(None, results_env.survey).json()["suppressed"] is True


def test_render_never_releases_internal_counts_below_threshold(results_env):
    results_env.crowd(4)
    internal = compute_live(results_env.survey)
    assert internal["respondents"] == 4  # the server knows...
    document = render(results_env.survey, internal, source="LIVE")
    assert numbers_in(document) == []  # ...but releases nothing


# --- Timing x audience (D-010, D-025, D-031, D-033) -------------------------------------------


def make(results_env, timing, audience, **fields):
    return full_survey(
        results_env.org,
        results_env.creator,
        results_timing=timing,
        results_audience=audience,
        **fields,
    )


def test_live_everyone_is_public(results_env):
    results_env.crowd(5)
    assert results(None, results_env.survey).status_code == 200


def test_eligible_members_audience(results_env, make_user, make_membership):
    survey = make(
        results_env, ResultsTiming.LIVE, ResultsAudience.ELIGIBLE_MEMBERS, open_to_faculty=False
    )
    for person in [results_env.make_user() for _ in range(5)]:
        submit(person, survey)
    visitor = results(None, survey)
    assert visitor.status_code == 403
    assert visitor.json()["error"]["details"]["reason"] == "authentication_required"
    faculty = make_user(membership=False)
    faculty.membership = make_membership(email=faculty.email, member_type=MemberType.FACULTY)
    faculty.save()
    denied = results(faculty, survey)
    assert denied.json()["error"]["details"]["reason"] == "audience_restricted"
    assert numbers_in(denied.json()) == []
    assert results(results_env.make_user(), survey).status_code == 200


def test_creators_and_admins_audience(results_env):
    survey = make(results_env, ResultsTiming.LIVE, ResultsAudience.CREATORS_AND_ADMINS)
    for person in [results_env.make_user() for _ in range(5)]:
        submit(person, survey)
    assert results(results_env.make_user(), survey).status_code == 403
    assert results(results_env.creator, survey).status_code == 200
    assert results(results_env.admin, survey).status_code == 200


def test_after_participation(results_env):
    survey = make(results_env, ResultsTiming.AFTER_PARTICIPATION, ResultsAudience.EVERYONE)
    people = [results_env.make_user() for _ in range(5)]
    for person in people:
        submit(person, survey)
    bystander = results_env.make_user()
    assert results(bystander, survey).json()["error"]["details"]["reason"] == "after_participation"
    assert results(None, survey).status_code == 403
    assert results(people[0], survey).status_code == 200
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    assert results(bystander, survey).status_code == 403  # D-031: closure does not open it
    assert results(people[1], survey).status_code == 200
    from apps.responses import services

    services.withdraw(user=people[2], survey_id=survey.pk)
    assert results(people[2], survey).status_code == 403  # withdrawn: no longer a participant


def test_after_closing(results_env):
    survey = make(results_env, ResultsTiming.AFTER_CLOSING, ResultsAudience.EVERYONE)
    for person in [results_env.make_user() for _ in range(5)]:
        submit(person, survey)
    assert results(None, survey).json()["error"]["details"]["reason"] == "after_closing"
    assert results(results_env.creator, survey, "creator/").status_code == 200  # D-033
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    body = results(None, survey).json()
    assert body["source"] == "FINAL_SNAPSHOT" and body["respondents"]["count"] == 5


def test_oversight_still_suppressed_and_creator_endpoint_needs_oversight(results_env):
    survey = make(results_env, ResultsTiming.AFTER_CLOSING, ResultsAudience.EVERYONE)
    submit(results_env.make_user(), survey)
    body = results(results_env.creator, survey, "creator/").json()
    assert body["suppressed"] is True and numbers_in(body) == []


def test_no_results_before_opening(results_env):
    from tests.survey_support import scheduled

    upcoming = scheduled(results_env.org, results_env.creator)
    for viewer, prefix in (
        (None, ""),
        (results_env.creator, "creator/"),
        (results_env.admin, "admin/"),
    ):
        response = results(viewer, upcoming, prefix)
        assert response.status_code == 403
        assert response.json()["error"]["details"]["reason"] == "not_open"


def test_ended_creator_loses_oversight(results_env):
    survey = make(results_env, ResultsTiming.AFTER_CLOSING, ResultsAudience.EVERYONE)
    rep = results_env.creator.representative_roles.get()
    end_assignment(rep, actor=results_env.admin, reason="term over")
    assert results(results_env.creator, survey, "creator/").status_code == 403
    assert results(results_env.creator, survey).status_code == 403  # back to the public rule
    assert results(results_env.admin, survey, "admin/").json()["access"]["oversight"] is True


def test_revocation_closes_and_freezes_and_creators_lose_access(results_env):
    survey = results_env.survey
    results_env.crowd(5)
    revoke_accreditation(
        actor=results_env.admin, organization_id=results_env.org.pk, reason="expired"
    )
    survey.refresh_from_db()
    assert survey.status == "CLOSED" and survey.close_kind == "REVOKED"
    assert AggregateSnapshot.objects.get(survey=survey).respondent_count == 5
    assert results(results_env.creator, survey, "creator/").status_code == 403
    assert results(results_env.admin, survey, "admin/").json()["respondents"]["count"] == 5


def test_removed_survey_results_admin_only(results_env):
    survey = results_env.survey
    results_env.crowd(5)
    survey_services.remove(
        actor=results_env.admin, survey_id=survey.pk, reason_category="SPAM", note="x"
    )
    assert AggregateSnapshot.objects.get(survey=survey).reason == "REMOVED"
    assert results(None, survey).status_code == 404
    assert results(results_env.creator, survey, "creator/").status_code == 403
    assert results(results_env.admin, survey, "admin/").json()["respondents"]["count"] == 5


def test_hidden_survey_results_are_404(results_env):
    from apps.surveys.models import Discoverability

    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(
        discoverability=Discoverability.ELIGIBLE_ONLY, open_to_students=False
    )
    assert results(results_env.make_user(), survey).status_code == 404
    assert results(None, survey).status_code == 404


def test_other_organization_creator_gets_404(results_env, survey_env, make_user):
    from tests.survey_support import assign_creator, make_org

    stranger = make_user()
    assign_creator(make_org(), stranger, results_env.admin)
    assert results(stranger, results_env.survey, "creator/").status_code == 404


def test_closed_snapshot_ignores_later_changes(results_env):
    survey = results_env.survey
    results_env.crowd(5, single=0)
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    before = results(None, survey).json()
    # Even a direct database change to answers does not alter released results.
    from apps.responses.models import AnswerSelection

    AnswerSelection.objects.filter(option_id=option_ids(questions(survey)["single"])[0]).delete()
    assert results(None, survey).json()["questions"] == before["questions"]


# --- Demo data (M3.15) ------------------------------------------------------------------------


def test_demo_results_data_covers_every_scenario_and_is_idempotent(db, _isolated_media):
    import io

    from django.core.management import call_command

    from apps.responses.models import Submission, TextModerationItem
    from apps.surveys.demo import demo_survey_id

    args = ("seed_demo_data", "--with-accounts", "--password", "Demo-Passw0rd-123")
    call_command(*args, stdout=io.StringIO())
    snapshot = sorted(Submission.objects.values_list("id", "status", "revision_count"))
    call_command(*args, stdout=io.StringIO())
    assert sorted(Submission.objects.values_list("id", "status", "revision_count")) == snapshot

    def doc(slug, prefix="admin/"):
        from apps.accounts.models import User

        admin = User.objects.get(email="demo.admin@cmu.edu.ph")
        survey = Survey.objects.get(pk=demo_survey_id(slug))
        return client(admin).get(f"/api/v1/{prefix}surveys/{survey.pk}/results/").json()

    assert doc("p3-zero")["respondents"]["count"] is None
    assert doc("p3-below")["suppressed"] is True
    assert doc("p3-five")["respondents"]["count"] == 5
    above = doc("p3-above")
    assert above["respondents"]["count"] == 8  # 9 submitted, 1 withdrawn, 2 revised
    closed = doc("p3-closed")
    assert closed["source"] == "FINAL_SNAPSHOT" and closed["respondents"]["count"] == 6
    states = set(
        TextModerationItem.objects.filter(survey_id=demo_survey_id("p3-public-text")).values_list(
            "status", flat=True
        )
    )
    assert {"APPROVED", "REJECTED", "PENDING"} <= states
    assert Submission.objects.filter(revision_count__gt=0).exists()
