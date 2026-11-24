"""Final Phase 3 policy corrections (D-035 to D-039): institutional-ID guards, results
entitlements, private-text safeguards, withdrawal confirmation, D-034 under maintenance,
and real-time / caching privacy."""

from __future__ import annotations

import io
import json
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.memberships.models import MembershipRecord, MembershipStatus
from apps.organizations.services import end_assignment, revoke_accreditation
from apps.privacy.withdrawal import withdraw_account
from apps.responses import keys
from apps.responses import services as response_services
from apps.responses.models import (
    ParticipationGuard,
    ResultsEntitlement,
    Submission,
    TextAnswer,
)
from apps.surveys import services as survey_services
from apps.surveys.models import ResultsAudience, ResultsTiming, Survey
from tests.conftest import PASSWORD
from tests.response_support import answers, client, full_survey, questions, submit
from tests.survey_support import assign_creator, make_draft, make_org, scheduled

pytestmark = pytest.mark.django_db


def cleanup(*args) -> str:
    out = io.StringIO()
    call_command("retention_cleanup", *args, stdout=out)
    return out.getvalue()


def age_closure(survey, days):
    when = timezone.now() - timedelta(days=days)
    Survey.objects.filter(pk=survey.pk).update(
        published_at=when - timedelta(days=2),
        starts_at=when - timedelta(days=2),
        activated_at=when - timedelta(days=2),
        closed_at=when,
    )


def member_with_id(make_user, institutional_id):
    user = make_user()
    user.membership.institutional_id = institutional_id
    user.membership.save()
    return User.objects.get(pk=user.pk)


# --- D-035: participation guards -------------------------------------------------------------


def test_institutional_id_normalization():
    assert keys.normalize_institutional_id(" 2021- 0045a ") == "2021-0045A"
    assert keys.normalize_institutional_id(None) == ""
    assert keys.id_guards("s", "2021-0045a") == keys.id_guards("s", " 2021-0045A")
    assert keys.id_guards("s", "") == []


def test_email_and_id_guards_are_stored_for_members_with_an_id(results_env, make_user):
    with_id = member_with_id(make_user, "2021-0001")
    without_id = make_user()
    submit(with_id, results_env.survey)
    submit(without_id, results_env.survey)
    assert ParticipationGuard.objects.filter(survey=results_env.survey).count() == 3
    stored = set(ParticipationGuard.objects.values_list("guard", flat=True))
    assert "2021-0001" not in str(stored) and with_id.email not in str(stored)
    assert keys.id_guards(results_env.survey.pk, "2021-0001")[0] in stored


def test_replaced_record_with_new_email_but_same_id_cannot_answer_again(
    results_env, make_user, make_membership
):
    first = member_with_id(make_user, "2021-0777")
    submit(first, results_env.survey)
    # The administrator replaces the record: new email, same university ID.
    MembershipRecord.objects.filter(pk=first.membership_id).update(institutional_id=None)
    second = make_user()
    second.membership.institutional_id = "2021-0777"
    second.membership.save()
    second = User.objects.get(pk=second.pk)
    response = client(second).post(
        f"/api/v1/surveys/{results_env.survey.pk}/response/",
        answers(results_env.survey),
        format="json",
    )
    assert (response.status_code, response.json()["error"]["code"]) == (409, "already_submitted")
    state = client(second).get(f"/api/v1/surveys/{results_env.survey.pk}/participation/").json()
    assert state["status"] == "RECORDED"


def test_legacy_email_only_guards_still_block(results_env, make_user):
    member = member_with_id(make_user, "2020-0100")
    legacy = keys.survey_guards(results_env.survey.pk, member.email)[0]
    ParticipationGuard.objects.create(survey=results_env.survey, guard=legacy)  # pre-D-035 row
    with pytest.raises(response_services.AlreadySubmitted):
        submit(member, results_env.survey)
    assert ParticipationGuard.objects.count() == 1  # nothing rewritten or deleted


def test_id_guards_follow_key_rotation(results_env, make_user, settings):
    member = member_with_id(make_user, "2019-0042")
    submit(member, results_env.survey)
    ParticipationGuard.objects.filter(  # keep only the ID guard
        guard=keys.survey_guards(results_env.survey.pk, member.email)[0]
    ).delete()
    old = settings.UNIVOX_PARTICIPATION_GUARD_KEY
    settings.UNIVOX_PARTICIPATION_GUARD_KEY = "rotated-guard-key"
    settings.UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS = old
    with pytest.raises(response_services.AlreadySubmitted):
        submit(User.objects.get(pk=member.pk), results_env.survey)


def test_guards_never_appear_in_api_responses(results_env, make_user):
    member = member_with_id(make_user, "2018-0009")
    submit(member, results_env.survey)
    guards = list(ParticipationGuard.objects.values_list("guard", flat=True))
    bodies = [
        client(member).get(f"/api/v1/surveys/{results_env.survey.pk}/participation/").content,
        client(member).get(f"/api/v1/surveys/{results_env.survey.pk}/response/").content,
        client(results_env.admin)
        .get(f"/api/v1/admin/surveys/{results_env.survey.pk}/participation/")
        .content,
    ]
    for body in bodies:
        for guard in guards:
            assert guard.encode() not in body


# --- D-036: AFTER_PARTICIPATION results entitlements ---------------------------------------------


@pytest.fixture
def after_participation(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="After participation",
        results_timing=ResultsTiming.AFTER_PARTICIPATION,
        results_audience=ResultsAudience.EVERYONE,
    )
    people = [results_env.make_user() for _ in range(6)]
    for person in people:
        submit(person, survey)
    return survey, people


def results(user, survey):
    return (client(user) if user else APIClient()).get(f"/api/v1/surveys/{survey.pk}/results/")


def close_and_expire_records(results_env, survey, days=31):
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    age_closure(survey, days)
    cleanup("--task", "participation-records")


def enable(settings, days=1461):
    settings.UNIVOX_RESULTS = {**settings.UNIVOX_RESULTS, "ENTITLEMENT_RETENTION_DAYS": days}


def test_participant_access_before_the_records_deadline(results_env, after_participation):
    survey, people = after_participation
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    assert results(people[0], survey).status_code == 200
    assert results(results_env.make_user(), survey).status_code == 403


def test_setting_zero_disables_entitlements(results_env, after_participation, settings):
    enable(settings, 0)
    survey, people = after_participation
    close_and_expire_records(results_env, survey)
    assert ResultsEntitlement.objects.count() == 0  # nothing retained without approval
    assert results(people[0], survey).status_code == 403
    assert results(results_env.creator, survey).status_code == 200  # oversight unchanged


def test_enabled_entitlements_keep_participant_access(results_env, after_participation, settings):
    enable(settings)
    survey, people = after_participation
    response_services.withdraw(user=people[5], survey_id=survey.pk)  # withdrew: not entitled
    close_and_expire_records(results_env, survey)
    assert ResultsEntitlement.objects.filter(survey=survey).count() == 5
    assert not ParticipationGuard.objects.filter(survey=survey).exists()  # 30-day rule kept
    assert not Submission.objects.filter(survey=survey, respondent_key__isnull=False).exists()
    assert results(people[0], survey).status_code == 200
    assert results(people[5], survey).status_code == 403
    assert results(results_env.make_user(), survey).status_code == 403
    assert results(None, survey).status_code == 403
    state = client(people[0]).get(f"/api/v1/surveys/{survey.pk}/participation/").json()
    assert state["status"] == "RECORDED"


def test_entitlements_are_not_linked_to_answers(results_env, after_participation, settings):
    enable(settings)
    survey, _ = after_participation
    close_and_expire_records(results_env, survey)
    fields = {f.name for f in ResultsEntitlement._meta.get_fields()}
    assert fields == {"id", "survey", "entitlement", "created_on", "expires_at"}
    values = set(ResultsEntitlement.objects.values_list("entitlement", flat=True))
    guards = set(ParticipationGuard.objects.values_list("guard", flat=True))
    keys_left = set(Submission.objects.values_list("respondent_key", flat=True))
    assert values.isdisjoint(guards) and keys_left == {None}
    assert len({e.created_on for e in ResultsEntitlement.objects.all()}) == 1  # a day, no time


def test_entitlements_do_not_bypass_audience_or_threshold(results_env, settings):
    enable(settings)
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="Members only",
        results_timing=ResultsTiming.AFTER_PARTICIPATION,
        results_audience=ResultsAudience.ELIGIBLE_MEMBERS,
    )
    people = [results_env.make_user() for _ in range(4)]
    for person in people:
        submit(person, survey)
    close_and_expire_records(results_env, survey)
    body = results(people[0], survey).json()
    assert body["suppressed"] is True and body["respondents"]["count"] is None  # 4 < 5
    record = people[1].membership
    record.status = MembershipStatus.INACTIVE
    record.save()
    denied = results(User.objects.get(pk=people[1].pk), survey)
    assert denied.json()["error"]["details"]["reason"] == "audience_restricted"


def test_entitlements_end_with_account_withdrawal(results_env, after_participation, settings):
    enable(settings)
    survey, people = after_participation
    close_and_expire_records(results_env, survey)
    withdraw_account(User.objects.get(pk=people[0].pk))
    assert ResultsEntitlement.objects.filter(survey=survey).count() == 5
    email = people[0].email
    again = User.objects.create_user(
        email, PASSWORD, is_active=True, email_verified_at=timezone.now()
    )
    again.membership = MembershipRecord.objects.get(institutional_email=email)
    again.save()
    assert results(again, survey).status_code == 403


def test_removed_survey_and_expiry(results_env, after_participation, settings):
    enable(settings)
    survey, people = after_participation
    close_and_expire_records(results_env, survey)
    ResultsEntitlement.objects.filter(survey=survey).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    assert results(people[0], survey).status_code == 403  # expired
    assert "results-entitlements: 6" in cleanup("--task", "results-entitlements")
    assert "results-entitlements: 0" in cleanup("--task", "results-entitlements")

    other, others = (
        full_survey(
            results_env.org,
            results_env.creator,
            title="Removed AP",
            results_timing=ResultsTiming.AFTER_PARTICIPATION,
        ),
        [results_env.make_user() for _ in range(5)],
    )
    for person in others:
        submit(person, other)
    close_and_expire_records(results_env, other)
    assert ResultsEntitlement.objects.filter(survey=other).count() == 5
    survey_services.remove(
        actor=results_env.admin, survey_id=other.pk, reason_category="OTHER", note="x"
    )
    assert results(others[0], other).status_code == 404
    cleanup("--task", "results-entitlements")
    assert not ResultsEntitlement.objects.filter(survey=other).exists()


def test_entitlements_are_capped_by_the_archive(results_env, after_participation, settings):
    enable(settings, days=100_000)
    survey, _ = after_participation
    close_and_expire_records(results_env, survey)
    survey.refresh_from_db()
    assert {e.expires_at for e in ResultsEntitlement.objects.all()} == {survey.archive_until}


def test_entitlements_only_for_after_participation_surveys(results_env, settings):
    enable(settings)
    results_env.crowd(5)  # LIVE survey
    close_and_expire_records(results_env, results_env.survey)
    assert ResultsEntitlement.objects.count() == 0


# --- D-037: public text moderation by administrators only ---------------------------------------


def test_survey_creators_cannot_moderate_even_their_own_survey(results_env):
    from apps.responses.models import TextModerationItem
    from apps.surveys.models import TextResponseVisibility

    survey = full_survey(
        results_env.org,
        results_env.creator,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    submit(results_env.make_user(), survey, short="Fine")
    item = TextModerationItem.objects.first()
    for action, body in (
        ("approve/", {"public_text": "Fine", "confirm_deidentified": True}),
        ("reject/", {"reason": "OTHER"}),
    ):
        response = client(results_env.creator).post(
            f"/api/v1/admin/text-moderation/{item.pk}/{action}", body, format="json"
        )
        assert response.status_code == 403
    item.refresh_from_db()
    assert item.status == "PENDING"


# --- D-038: private text safeguards ---------------------------------------------------------------


def private_url(survey, question):
    return f"/api/v1/creator/surveys/{survey.pk}/text-responses/?question={question.pk}"


def test_identifiers_in_private_text_are_redacted(results_env):
    survey = results_env.survey
    texts = [
        "Email me at juan@cmu.edu.ph",
        "My name is Maria and I agree",
        "Call 09171234567",
        "Prof. Santos is great",
        "Plain opinion",
    ]
    for text in texts:
        submit(results_env.make_user(), survey, long=text)
    body = client(results_env.creator).get(private_url(survey, questions(survey)["long"])).json()
    shown = {r["text"]: r["redacted"] for r in body["results"]}
    joined = json.dumps(shown)
    for secret in ("juan@cmu.edu.ph", "Maria", "09171234567", "Santos"):
        assert secret not in joined
    assert shown["Plain opinion"] == []
    assert "[removed: email]" in joined and "[removed: name]" in joined


def test_private_text_question_threshold_and_live_count(results_env):
    survey = results_env.survey
    people = []
    for i in range(6):
        person = results_env.make_user()
        submit(person, survey, long="note" if i < 4 else None)
        people.append(person)
    long_url = private_url(survey, questions(survey)["long"])
    assert client(results_env.creator).get(long_url).status_code == 403  # 4 texts < 5
    short_url = private_url(survey, questions(survey)["short"])
    assert client(results_env.creator).get(short_url).json()["count"] == 6
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    response_services.withdraw(user=people[5], survey_id=survey.pk)
    response_services.withdraw(user=people[4], survey_id=survey.pk)
    # The snapshot still counts 6 short answers, but only 4 texts remain: withheld.
    assert client(results_env.creator).get(short_url).status_code == 403


def test_former_unrelated_and_admin_viewers_get_no_private_text(results_env, make_user):
    survey = results_env.survey
    results_env.crowd(5, long="opinion")
    url = private_url(survey, questions(survey)["long"])
    assert client(results_env.creator).get(url).status_code == 200
    stranger = make_user()
    assign_creator(make_org(), stranger, results_env.admin)
    assert client(stranger).get(url).status_code == 404
    assert client(results_env.admin).get(url).status_code == 403
    assert APIClient().get(url).status_code == 401
    end_assignment(
        results_env.creator.representative_roles.get(), actor=results_env.admin, reason="term over"
    )
    assert client(results_env.creator).get(url).status_code == 403


def test_private_text_is_gone_after_raw_text_retention(results_env):
    survey = results_env.survey
    results_env.crowd(5, long="opinion")
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    age_closure(survey, 31)
    cleanup("--task", "raw-text-responses")
    assert not TextAnswer.objects.exists()
    url = private_url(survey, questions(survey)["long"])
    assert client(results_env.creator).get(url).status_code == 403


# --- D-039 (Policy D): withdrawal confirmation ----------------------------------------------------


@pytest.mark.parametrize("confirm", [None, "", "withdraw", "WITHDRAW ", "yes"])
def test_withdrawal_needs_the_exact_word(results_env, confirm):
    member = results_env.make_user()
    submit(member, results_env.survey)
    body = {} if confirm is None else {"confirm": confirm}
    response = client(member).post(
        f"/api/v1/surveys/{results_env.survey.pk}/response/withdraw/", body, format="json"
    )
    assert response.status_code == 400
    if confirm is not None and confirm != "":
        assert "permanent" in response.json()["error"]["details"]["confirm"][0]
    assert Submission.objects.get().status == "SUBMITTED"


# --- D-034 under scheduled maintenance -----------------------------------------------------------


def test_scheduled_maintenance_never_deletes_revocation_cancelled_drafts(results_env):
    upcoming = scheduled(results_env.org, results_env.creator)
    revoke_accreditation(
        actor=results_env.admin, organization_id=results_env.org.pk, reason="lapsed"
    )
    ordinary = make_draft(results_env.org, results_env.creator, title="ordinary")
    Survey.objects.filter(pk__in=[upcoming.pk, ordinary.pk]).update(
        updated_at=timezone.now() - timedelta(days=4000)
    )
    for _ in range(2):
        call_command("run_maintenance", "--task", "retention", "--force", stdout=io.StringIO())
    upcoming.refresh_from_db()
    assert upcoming.revocation_cancelled_at is not None
    assert upcoming.revocation_cancellations and upcoming.status == "DRAFT"
    assert not Survey.objects.filter(pk=ordinary.pk).exists()


# --- Real-time and caching privacy ---------------------------------------------------------------


def test_results_responses_are_never_cached(results_env):
    results_env.crowd(5)
    survey = results_env.survey
    for user, prefix in (
        (None, ""),
        (results_env.creator, "creator/"),
        (results_env.admin, "admin/"),
    ):
        response = (client(user) if user else APIClient()).get(
            f"/api/v1/{prefix}surveys/{survey.pk}/results/"
        )
        assert response["Cache-Control"] == "no-store, private"
        assert "Cookie" in response["Vary"]
    denied = full_survey(
        results_env.org,
        results_env.creator,
        title="closing",
        results_timing=ResultsTiming.AFTER_CLOSING,
    )
    response = APIClient().get(f"/api/v1/surveys/{denied.pk}/results/")
    assert response.status_code == 403 and response["Cache-Control"] == "no-store, private"


def test_five_to_four_transition_is_announced_without_a_count(results_env):
    from apps.realtime import notify

    survey = results_env.survey
    people = results_env.crowd(5)
    first = notify.current_version(survey)
    response_services.withdraw(user=people[0], survey_id=survey.pk)
    second = notify.current_version(survey)
    assert first != second  # subscribers are told to refetch
    body = APIClient().get(f"/api/v1/surveys/{survey.pk}/results/").json()
    assert body["suppressed"] is True and body["respondents"]["count"] is None
    submit(results_env.make_user(), survey)
    assert notify.current_version(survey) != second  # released again: a new version


# --- D-036 activation (approved 2026-11-24): archive-bound expiry -------------------------------


def test_approved_default_is_active_and_bound_to_the_archive(results_env, after_participation):
    from django.conf import settings as live

    assert live.UNIVOX_RESULTS["ENTITLEMENT_RETENTION_DAYS"] == 1461  # no override here
    survey, people = after_participation
    close_and_expire_records(results_env, survey)
    survey.refresh_from_db()
    expiries = set(
        ResultsEntitlement.objects.filter(survey=survey).values_list("expires_at", flat=True)
    )
    assert expiries == {survey.archive_until}
    assert survey.archive_until == survey.closed_at.replace(year=survey.closed_at.year + 4)
    assert results(people[0], survey).status_code == 200  # access after the 30-day cleanup


@pytest.mark.parametrize(
    "closed,archive_end",
    [
        ("2028-02-29T10:00:00+00:00", "2032-02-29T10:00:00+00:00"),  # leap day to leap day
        ("2096-02-29T10:00:00+00:00", "2100-02-28T10:00:00+00:00"),  # 2100 has no 29 Feb
        ("2027-03-01T00:00:00+00:00", "2031-03-01T00:00:00+00:00"),  # span with a leap day
        ("2029-12-31T23:59:59+00:00", "2033-12-31T23:59:59+00:00"),
        ("2028-02-28T08:00:00+00:00", "2032-02-28T08:00:00+00:00"),
    ],
)
def test_expiry_never_outlives_the_archive_across_leap_years(results_env, closed, archive_end):
    from datetime import datetime

    from apps.responses.retention import participation_records

    closed_at = datetime.fromisoformat(closed)
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title=f"Leap {closed}",
        results_timing=ResultsTiming.AFTER_PARTICIPATION,
    )
    for _ in range(5):
        submit(results_env.make_user(), survey)
    Survey.objects.filter(pk=survey.pk).update(
        status="CLOSED",
        close_kind="MANUAL",
        published_at=closed_at - timedelta(days=3),
        starts_at=closed_at - timedelta(days=3),
        activated_at=closed_at - timedelta(days=3),
        closed_at=closed_at,
    )
    # Records are deleted 31 days after closure, or much later: the expiry never moves.
    for delay in (31, 400):
        participation_records(closed_at + timedelta(days=delay), dry_run=False)
    expiries = set(
        ResultsEntitlement.objects.filter(survey=survey).values_list("expires_at", flat=True)
    )
    assert expiries == {datetime.fromisoformat(archive_end)}
    assert all(e <= closed_at + timedelta(days=1461) for e in expiries)


def test_late_cleanup_does_not_extend_or_create_expired_entitlements(results_env):
    """Expiry is measured from closure, not from the day the records are deleted."""
    from apps.responses.retention import participation_records

    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="Very late cleanup",
        results_timing=ResultsTiming.AFTER_PARTICIPATION,
    )
    for _ in range(5):
        submit(results_env.make_user(), survey)
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    survey.refresh_from_db()
    participation_records(survey.archive_until + timedelta(days=1), dry_run=False)
    assert not ResultsEntitlement.objects.filter(survey=survey).exists()  # already past end
    assert not Submission.objects.filter(survey=survey, respondent_key__isnull=False).exists()


def test_historical_surveys_already_cleaned_get_no_entitlements(results_env, settings):
    """Participation records deleted before activation are gone: nothing is restored."""
    enable(settings, 0)
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="Cleaned before D-036",
        results_timing=ResultsTiming.AFTER_PARTICIPATION,
    )
    people = [results_env.make_user() for _ in range(5)]
    for person in people:
        submit(person, survey)
    close_and_expire_records(results_env, survey)
    enable(settings, 1461)  # activation afterwards
    cleanup("--task", "participation-records")
    assert not ResultsEntitlement.objects.filter(survey=survey).exists()
    assert results(people[0], survey).status_code == 403
