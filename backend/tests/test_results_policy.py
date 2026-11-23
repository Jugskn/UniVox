"""M2.7: result audience x timing (D-010, D-025). Service only; Phase 3 enforces it on
aggregate endpoints and push channels. No counts are computed or fabricated here."""

from __future__ import annotations

import pytest

from apps.surveys import services
from apps.surveys.models import ResultsAudience, ResultsTiming, TextResponseVisibility
from apps.surveys.results_policy import may_release_text_response, results_access
from tests.survey_support import closed, make_draft, published, scheduled

pytestmark = pytest.mark.django_db


class Anonymous:
    is_authenticated = False


@pytest.fixture
def viewers(survey_env, make_user, make_membership):
    faculty = make_user(membership=False)
    faculty.membership = make_membership(email=faculty.email, member_type="FACULTY")
    faculty.save()
    return {
        "anonymous": Anonymous(),
        "eligible": survey_env.participant,  # a student
        "ineligible": faculty,  # surveys below are student-only
        "creator": survey_env.creator,
        "admin": survey_env.admin,
    }


def make(env, maker, audience, timing):
    return maker(
        env.org,
        env.creator,
        results_audience=audience,
        results_timing=timing,
        open_to_faculty=False,
    )


# (audience, timing, survey state) -> viewers that see results (participated=False / True)
CASES = [
    (
        ResultsAudience.EVERYONE,
        ResultsTiming.LIVE,
        "active",
        {"anonymous", "eligible", "ineligible"},
        set(),
    ),
    (ResultsAudience.EVERYONE, ResultsTiming.AFTER_CLOSING, "active", set(), set()),
    (
        ResultsAudience.EVERYONE,
        ResultsTiming.AFTER_CLOSING,
        "closed",
        {"anonymous", "eligible", "ineligible"},
        set(),
    ),
    # "Participated" is supplied by Phase 3; an EVERYONE audience adds no eligibility test.
    (
        ResultsAudience.EVERYONE,
        ResultsTiming.AFTER_PARTICIPATION,
        "active",
        set(),
        {"eligible", "ineligible"},
    ),
    (
        ResultsAudience.EVERYONE,
        ResultsTiming.AFTER_PARTICIPATION,
        "closed",
        set(),
        {"eligible", "ineligible"},
    ),
    (ResultsAudience.ELIGIBLE_MEMBERS, ResultsTiming.LIVE, "active", {"eligible"}, set()),
    (ResultsAudience.ELIGIBLE_MEMBERS, ResultsTiming.AFTER_CLOSING, "active", set(), set()),
    (ResultsAudience.ELIGIBLE_MEMBERS, ResultsTiming.AFTER_CLOSING, "closed", {"eligible"}, set()),
    (
        ResultsAudience.ELIGIBLE_MEMBERS,
        ResultsTiming.AFTER_PARTICIPATION,
        "active",
        set(),
        {"eligible"},
    ),
    (ResultsAudience.CREATORS_AND_ADMINS, ResultsTiming.LIVE, "active", set(), set()),
    (ResultsAudience.CREATORS_AND_ADMINS, ResultsTiming.AFTER_CLOSING, "closed", set(), set()),
]


@pytest.mark.parametrize(("audience", "timing", "state", "seen", "seen_if_participated"), CASES)
def test_audience_and_timing_are_both_required(
    survey_env, viewers, audience, timing, state, seen, seen_if_participated
):
    maker = {"active": published, "closed": closed}[state]
    survey = make(survey_env, maker, audience, timing)
    for name, user in viewers.items():
        expected = name in {"creator", "admin"} or name in seen
        assert bool(results_access(user, survey)) is expected, (name, "not participated")
        expected_after = expected or name in seen_if_participated
        assert bool(results_access(user, survey, has_participated=True)) is expected_after, (
            name,
            "participated",
        )


@pytest.mark.parametrize("maker", [make_draft, scheduled])
def test_nothing_before_the_survey_opens(survey_env, viewers, maker):
    survey = make(survey_env, maker, ResultsAudience.EVERYONE, ResultsTiming.LIVE)
    for user in viewers.values():
        decision = results_access(user, survey, has_participated=True)
        assert not decision
        assert decision.reason == "not_open"


def test_removed_survey_results_are_administrators_only(survey_env, viewers):
    survey = make(survey_env, published, ResultsAudience.EVERYONE, ResultsTiming.LIVE)
    services.remove(actor=survey_env.admin, survey_id=survey.pk, reason_category="SPAM", note="x")
    survey.refresh_from_db()
    for name, user in viewers.items():
        assert bool(results_access(user, survey)) is (name == "admin"), name


def test_reasons_are_machine_readable(survey_env, viewers):
    survey = make(survey_env, published, ResultsAudience.ELIGIBLE_MEMBERS, ResultsTiming.LIVE)
    assert results_access(viewers["anonymous"], survey).reason == "authentication_required"
    assert results_access(viewers["ineligible"], survey).reason == "audience_restricted"
    assert results_access(viewers["eligible"], survey).reason == "allowed"


def test_former_creator_loses_result_access(survey_env, viewers):
    from apps.organizations.models import OrganizationRepresentative
    from apps.organizations.services import end_creator

    survey = make(survey_env, published, ResultsAudience.CREATORS_AND_ADMINS, ResultsTiming.LIVE)
    rep = OrganizationRepresentative.objects.get(user=survey_env.creator)
    end_creator(actor=survey_env.admin, representative_id=rep.pk, reason="term ended")
    assert not results_access(survey_env.creator, survey)


def test_settings_are_two_independent_dimensions(survey_env):
    combos = {(a, t) for a in ResultsAudience.values for t in ResultsTiming.values}
    for audience, timing in combos:
        survey = make(survey_env, make_draft, audience, timing)
        assert (survey.results_audience, survey.results_timing) == (audience, timing)
    assert len(combos) == 9


def test_text_responses_need_both_opt_in_and_moderation(survey_env):
    private = published(survey_env.org, survey_env.creator)
    public = published(
        survey_env.org,
        survey_env.creator,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    assert private.text_response_visibility == TextResponseVisibility.PRIVATE  # default
    assert not may_release_text_response(private, moderation_approved=True)
    assert not may_release_text_response(public, moderation_approved=False)
    assert may_release_text_response(public, moderation_approved=True)
    services.remove(actor=survey_env.admin, survey_id=public.pk, reason_category="SPAM", note="x")
    public.refresh_from_db()
    assert not may_release_text_response(public, moderation_approved=True)


# --- D-031 and D-033 (approved 2026-11-24) ---------------------------------------------


def test_after_participation_stays_closed_to_non_participants_after_closure(survey_env, viewers):
    """D-031: closure alone never unlocks AFTER_PARTICIPATION results."""
    for audience in ResultsAudience.values:
        survey = make(survey_env, closed, audience, ResultsTiming.AFTER_PARTICIPATION)
        for name in ("anonymous", "eligible", "ineligible"):
            decision = results_access(viewers[name], survey)
            assert not decision, (audience, name)
        # The audience still applies to participants.
        participant_view = results_access(viewers["eligible"], survey, has_participated=True)
        assert bool(participant_view) is (audience != ResultsAudience.CREATORS_AND_ADMINS)


@pytest.mark.parametrize("timing", ResultsTiming.values)
@pytest.mark.parametrize("audience", ResultsAudience.values)
def test_oversight_ignores_release_timing(survey_env, viewers, timing, audience):
    """D-033: active creators and administrators see available aggregates while the survey
    is active, whatever the public release timing, flagged as oversight."""
    survey = make(survey_env, published, audience, timing)
    for name in ("creator", "admin"):
        decision = results_access(viewers[name], survey)
        assert decision.visible and decision.oversight, name
        assert decision.reason == "organization_or_administrator"


def test_public_decisions_are_not_flagged_as_oversight(survey_env, viewers):
    survey = make(survey_env, published, ResultsAudience.EVERYONE, ResultsTiming.LIVE)
    decision = results_access(viewers["anonymous"], survey)
    assert decision.visible and not decision.oversight


def test_oversight_never_opens_unopened_surveys(survey_env, viewers):
    survey = make(survey_env, scheduled, ResultsAudience.EVERYONE, ResultsTiming.LIVE)
    for name in ("creator", "admin"):
        assert not results_access(viewers[name], survey)


def test_oversight_does_not_release_unmoderated_text(survey_env):
    """D-033 authorizes aggregates only: text release still needs opt-in and moderation."""
    survey = published(
        survey_env.org,
        survey_env.creator,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    assert results_access(survey_env.creator, survey).oversight
    assert not may_release_text_response(survey, moderation_approved=False)


def test_revocation_ends_creator_oversight_but_not_administrator_oversight(survey_env, viewers):
    from apps.organizations.services import revoke_accreditation

    survey = make(survey_env, published, ResultsAudience.CREATORS_AND_ADMINS, ResultsTiming.LIVE)
    revoke_accreditation(actor=survey_env.admin, organization_id=survey_env.org.pk, reason="r")
    survey.refresh_from_db()
    assert survey.status == "CLOSED"
    assert not results_access(survey_env.creator, survey)
    assert results_access(survey_env.admin, survey).oversight
