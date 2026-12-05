"""M2.6: public discovery (D-025) and the reusable eligibility service."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.memberships.models import MembershipStatus, MemberType
from apps.surveys import services
from apps.surveys.eligibility import EligibilityStatus, evaluate_participation
from apps.surveys.models import Discoverability, SurveyEligibleCollege
from tests.survey_support import (
    add_question,
    closed,
    make_draft,
    make_org,
    published,
    ready_draft,
    scheduled,
)

pytestmark = pytest.mark.django_db

LIST = "/api/v1/surveys/"


def ids(response):
    return [item["id"] for item in response.json()["results"]]


def login(user):
    client = APIClient()
    client.force_login(user)
    return client


@pytest.fixture
def faculty(make_user, make_membership, other_college):
    user = make_user(membership=False)
    user.membership = make_membership(
        email=user.email, member_type=MemberType.FACULTY, col=other_college
    )
    user.save()
    return user


def test_visitors_see_only_published_public_surveys(survey_env):
    org, creator = survey_env.org, survey_env.creator
    active = published(org, creator, title="Active")
    upcoming = scheduled(org, creator, title="Upcoming")
    done = closed(org, creator, title="Done")
    make_draft(org, creator, title="Draft")
    ready_draft(org, creator, title="Ready draft")
    gone = published(org, creator, title="Gone")
    services.remove(actor=survey_env.admin, survey_id=gone.pk, reason_category="SPAM", note="x")
    published(org, creator, title="Hidden", discoverability=Discoverability.ELIGIBLE_ONLY)

    res = survey_env.client("anonymous").get(LIST)
    assert res.status_code == 200
    assert set(ids(res)) == {str(active.pk), str(upcoming.pk), str(done.pk)}


def test_detail_of_hidden_surveys_is_not_found(survey_env):
    org, creator = survey_env.org, survey_env.creator
    draft = make_draft(org, creator)
    gone = published(org, creator)
    services.remove(actor=survey_env.admin, survey_id=gone.pk, reason_category="SPAM", note="x")
    hidden = published(
        org, creator, discoverability=Discoverability.ELIGIBLE_ONLY, open_to_students=False
    )
    for role in ("anonymous", "participant", "creator", "admin"):
        client = survey_env.client(role)
        for survey in (draft, gone):
            assert client.get(f"{LIST}{survey.pk}/").status_code == 404, role
            assert client.get(f"{LIST}{survey.pk}/eligibility/").status_code == 404
    # A student is not eligible for a faculty-only ELIGIBLE_ONLY survey.
    assert survey_env.client("participant").get(f"{LIST}{hidden.pk}/").status_code == 404
    assert survey_env.client("anonymous").get(f"{LIST}{hidden.pk}/").status_code == 404


def test_ineligible_members_discover_public_surveys_with_a_reason(survey_env):
    survey = published(survey_env.org, survey_env.creator, open_to_students=False)
    item = survey_env.client("participant").get(LIST).json()["results"][0]
    assert item["id"] == str(survey.pk)
    viewer = item["viewer_eligibility"]
    assert viewer["status"] == "INELIGIBLE"
    assert viewer["can_participate"] is False
    assert viewer["accepting_responses"] is True
    assert viewer["reasons"] == [
        {"code": "member_type", "message": "This survey is open to faculty only."}
    ]


def test_eligible_only_surveys_reach_eligible_members(survey_env, faculty):
    survey = published(
        survey_env.org,
        survey_env.creator,
        discoverability=Discoverability.ELIGIBLE_ONLY,
        open_to_students=False,
    )
    assert ids(login(faculty).get(LIST)) == [str(survey.pk)]
    assert ids(survey_env.client("participant").get(LIST)) == []
    assert ids(survey_env.client("anonymous").get(LIST)) == []


def test_visitors_are_told_to_sign_in_not_that_they_are_ineligible(survey_env):
    survey = published(survey_env.org, survey_env.creator, open_to_students=False)
    res = survey_env.client("anonymous").get(f"{LIST}{survey.pk}/eligibility/")
    assert res.status_code == 200
    assert res.json()["status"] == "AUTHENTICATION_REQUIRED"
    assert res.json()["can_participate"] is False
    # The survey's rules are still public.
    detail = survey_env.client("anonymous").get(f"{LIST}{survey.pk}/").json()
    assert detail["eligibility"]["member_types"] == ["FACULTY"]
    assert detail["eligibility"]["label"] == "Faculty of every college"


def test_members_without_an_active_record(survey_env, make_user):
    survey = published(survey_env.org, survey_env.creator)
    no_record = make_user(membership=False)
    inactive = make_user()
    inactive.membership.status = MembershipStatus.INACTIVE
    inactive.membership.save()
    for user in (no_record, inactive):
        data = login(user).get(f"{LIST}{survey.pk}/eligibility/").json()
        assert data["status"] == "MEMBERSHIP_REQUIRED"


def test_eligible_member(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    data = survey_env.client("participant").get(f"{LIST}{survey.pk}/eligibility/").json()
    assert data == {
        "status": "ELIGIBLE",
        "reasons": [],
        "can_participate": True,
        "accepting_responses": True,
        "state_reason": None,
    }


def test_college_and_year_level_rules(survey_env, college, other_college, make_user):
    survey = published(survey_env.org, survey_env.creator, eligible_year_levels=[3, 4])
    SurveyEligibleCollege.objects.create(survey=survey, college=other_college)
    student = survey_env.participant  # CAS, year 2
    result = evaluate_participation(student, survey)
    assert result.eligibility.status == EligibilityStatus.INELIGIBLE
    assert [r.code for r in result.eligibility.reasons] == ["college", "year_level"]

    record = student.membership
    record.college = other_college
    record.year_level = 3
    record.save()
    assert evaluate_participation(student, survey).can_participate


def test_year_levels_do_not_restrict_faculty(survey_env, faculty):
    survey = published(survey_env.org, survey_env.creator, eligible_year_levels=[1])
    assert evaluate_participation(faculty, survey).can_participate


def test_only_the_administrator_managed_record_counts(survey_env):
    """Self-declared profile data cannot change eligibility (D-006)."""
    survey = published(survey_env.org, survey_env.creator, open_to_students=False)
    client = survey_env.client("participant")
    client.patch(
        "/api/v1/auth/me",
        {"display_name": "Prof. X", "member_type": "FACULTY", "membership": None},
        format="json",
    )
    assert client.get(f"{LIST}{survey.pk}/eligibility/").json()["status"] == "INELIGIBLE"


def test_state_reasons(survey_env):
    upcoming = scheduled(survey_env.org, survey_env.creator)
    done = closed(survey_env.org, survey_env.creator)
    client = survey_env.client("participant")
    upcoming_data = client.get(f"{LIST}{upcoming.pk}/eligibility/").json()
    assert upcoming_data["state_reason"]["code"] == "not_open_yet"
    assert upcoming_data["status"] == "ELIGIBLE"
    assert upcoming_data["can_participate"] is False
    done_data = client.get(f"{LIST}{done.pk}/eligibility/").json()
    assert done_data["state_reason"]["code"] == "closed"
    assert done_data["accepting_responses"] is False


def test_no_private_membership_data_is_exposed(survey_env):
    published(survey_env.org, survey_env.creator)
    record = survey_env.participant.membership
    body = survey_env.client("participant").get(LIST).content.decode()
    for secret in (
        record.institutional_email,
        record.full_name,
        survey_env.creator.email,
        str(survey_env.creator.pk),
    ):
        assert secret not in body
    assert "created_by" not in body


def test_scheduled_surveys_hide_questions_until_they_open(survey_env):
    upcoming = scheduled(survey_env.org, survey_env.creator)
    add_question(upcoming)  # direct ORM write, bypassing the lock, just for the count
    active = published(survey_env.org, survey_env.creator)
    client = survey_env.client("anonymous")
    upcoming_data = client.get(f"{LIST}{upcoming.pk}/").json()
    assert upcoming_data["status"] == "SCHEDULED"
    assert upcoming_data["questions_available"] is False
    assert upcoming_data["questions"] == []
    assert upcoming_data["question_count"] == 2
    active_data = client.get(f"{LIST}{active.pk}/").json()
    assert active_data["questions_available"] is True
    question = active_data["questions"][0]
    assert set(question) == {
        "id",
        "position",
        "prompt",
        "help_text",
        "question_type",
        "is_required",
        "options",
        "config",
    }
    assert [o["label"] for o in question["options"]] == ["Yes", "No"]
    assert "Voluntary-response" in active_data["methodology_note"]


def test_carousel_card_shape(survey_env):
    published(survey_env.org, survey_env.creator, description="Short blurb")
    item = survey_env.client("anonymous").get(LIST).json()["results"][0]
    assert set(item) == {
        "id",
        "title",
        "description",
        "language",
        "organization_detail",
        "status",
        "starts_at",
        "ends_at",
        "accepting_responses",
        "cover",
        "question_count",
        "eligibility",
        "viewer_eligibility",
        "viewer_participation",  # Phase 3
        "results",
        "allow_response_revision",
    }
    assert item["cover"] is None
    assert item["organization_detail"] == {
        "id": str(survey_env.org.pk),
        "name": survey_env.org.name,
        "acronym": survey_env.org.acronym,
    }


def test_chronological_order_filters_search_and_pagination(survey_env, make_user):
    org, creator = survey_env.org, survey_env.creator
    now = timezone.now()
    older = published(org, creator, title="Older")
    from apps.surveys.models import Survey

    Survey.objects.filter(pk=older.pk).update(
        starts_at=now - timedelta(days=3), activated_at=now - timedelta(days=3)
    )
    newer = published(org, creator, title="Newer budget poll")
    later = scheduled(org, creator, title="Later")
    other_org = make_org("Chess Club")
    from tests.survey_support import assign_creator

    other_creator = make_user()
    assign_creator(other_org, other_creator, survey_env.admin)
    chess = published(other_org, other_creator, title="Chess night")

    client = survey_env.client("anonymous")
    assert ids(client.get(LIST))[:2] == [str(older.pk), str(newer.pk)]
    assert ids(client.get(LIST))[-1] == str(later.pk)
    assert ids(client.get(LIST, {"ordering": "-starts_at"}))[0] == str(later.pk)
    assert ids(client.get(LIST, {"organization": str(other_org.pk)})) == [str(chess.pk)]
    assert ids(client.get(LIST, {"search": "budget"})) == [str(newer.pk)]
    assert ids(client.get(LIST, {"search": "chess club"})) == [str(chess.pk)]
    assert set(ids(client.get(LIST, {"status": "SCHEDULED"}))) == {str(later.pk)}
    assert len(ids(client.get(LIST, {"status": ["ACTIVE", "SCHEDULED"]}))) == 4
    assert client.get(LIST, {"status": "DRAFT"}).status_code == 400
    page = client.get(LIST, {"page_size": 2}).json()
    assert page["count"] == 4
    assert len(page["results"]) == 2
    assert page["next"]


def test_newest_publication_first_with_a_stable_tie_break(survey_env):
    """The home carousel's order (D-055): by publication time, equal times by id."""
    from apps.surveys.models import Survey

    org, creator = survey_env.org, survey_env.creator
    now = timezone.now()
    first = published(org, creator, title="First")
    upcoming = scheduled(org, creator, title="Upcoming")
    twins = [published(org, creator, title=f"Twin {n}") for n in range(3)]
    make_draft(org, creator, title="Draft")
    Survey.objects.filter(pk=first.pk).update(published_at=now - timedelta(days=2))
    Survey.objects.filter(pk__in=[s.pk for s in twins]).update(published_at=now - timedelta(days=1))
    Survey.objects.filter(pk=upcoming.pk).update(published_at=now)

    client = survey_env.client("anonymous")
    params = {"ordering": "-published_at", "status": ["ACTIVE", "SCHEDULED"]}
    expected = [str(upcoming.pk), *sorted(str(s.pk) for s in twins), str(first.pk)]
    assert ids(client.get(LIST, params)) == expected
    # Pages of one never repeat or skip a survey that shares its timestamp.
    paged = [ids(client.get(LIST, {**params, "page_size": 1, "page": n}))[0] for n in range(1, 6)]
    assert paged == expected


def test_discovery_query_count_is_bounded(survey_env, django_assert_max_num_queries):
    for _ in range(5):
        published(survey_env.org, survey_env.creator)
    client = survey_env.client("participant")
    with django_assert_max_num_queries(15):
        assert client.get(LIST).status_code == 200
