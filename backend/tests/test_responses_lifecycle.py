"""M3.4-M3.6 and M3.2: concurrency, revision, withdrawal (active and closed), account
withdrawal and re-registration, keyed identifiers."""

from __future__ import annotations

import threading

import pytest
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.privacy.withdrawal import withdraw_account
from apps.responses import keys
from apps.responses import services as response_services
from apps.responses.aggregation import internal_aggregates
from apps.responses.models import (
    AggregateSnapshot,
    Answer,
    ParticipationGuard,
    Submission,
    SubmissionRevision,
    TextAnswer,
    TextModerationItem,
)
from apps.surveys import services as survey_services
from apps.surveys.models import Survey, TextResponseVisibility
from tests.conftest import PASSWORD
from tests.response_support import answers, client, end_passed, full_survey, questions, submit

pytestmark = pytest.mark.django_db


def resp_url(survey, suffix=""):
    return f"/api/v1/surveys/{survey.pk}/response/{suffix}"


def withdraw(user, survey):
    return client(user).post(resp_url(survey, "withdraw/"), {"confirm": "WITHDRAW"}, format="json")


# --- Real concurrency ---------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_concurrent_double_submit_creates_exactly_one(survey_env):
    survey = full_survey(survey_env.org, survey_env.creator)
    member = survey_env.make_user()
    payload = answers(survey)
    barrier = threading.Barrier(4)
    outcomes = []

    def attempt():
        try:
            barrier.wait()
            response_services.submit(
                user=User.objects.get(pk=member.pk), survey_id=survey.pk, payload=payload
            )
            outcomes.append("ok")
        except response_services.AlreadySubmitted:
            outcomes.append("duplicate")
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["duplicate", "duplicate", "duplicate", "ok"]
    assert Submission.objects.filter(survey=survey).count() == 1
    assert ParticipationGuard.objects.filter(survey=survey).count() == 1
    assert Answer.objects.filter(submission__survey=survey).count() == 4


@pytest.mark.django_db(transaction=True)
def test_submission_racing_closure_is_never_accepted_after_close(survey_env):
    survey = full_survey(survey_env.org, survey_env.creator)
    members = [survey_env.make_user() for _ in range(3)]
    barrier = threading.Barrier(4)
    results = []

    def member_submit(user):
        try:
            barrier.wait()
            response_services.submit(user=user, survey_id=survey.pk, payload=answers(survey))
            results.append("ok")
        except response_services.SurveyNotAccepting:
            results.append("closed")
        finally:
            connection.close()

    def closer():
        try:
            barrier.wait()
            survey_services.close(actor=survey_env.creator, survey_id=survey.pk)
        finally:
            connection.close()

    threads = [threading.Thread(target=member_submit, args=(m,)) for m in members]
    threads.append(threading.Thread(target=closer))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    survey.refresh_from_db()
    accepted = Submission.objects.filter(survey=survey).count()
    assert accepted == results.count("ok")
    snapshot = AggregateSnapshot.objects.get(survey=survey)
    assert snapshot.respondent_count == accepted  # the snapshot saw every accepted answer


def test_database_rejects_a_second_guard_and_respondent_key(results_env):
    from django.db import IntegrityError, transaction

    member = results_env.make_user()
    submit(member, results_env.survey)
    guard = ParticipationGuard.objects.get()
    with pytest.raises(IntegrityError), transaction.atomic():
        ParticipationGuard.objects.create(survey=results_env.survey, guard=guard.guard)
    key = Submission.objects.get().respondent_key
    with pytest.raises(IntegrityError), transaction.atomic():
        Submission.objects.create(survey=results_env.survey, respondent_key=key)


# --- Keyed identifiers (M3.2) ---------------------------------------------------------------


def test_identifiers_are_keyed_per_survey_and_independent(results_env, make_user):
    member = results_env.make_user()
    other = full_survey(results_env.org, results_env.creator, title="Second")
    submit(member, results_env.survey)
    submit(member, other)
    g1, g2 = ParticipationGuard.objects.order_by("survey_id").values_list("guard", flat=True)
    assert g1 != g2  # guards of two surveys cannot be joined
    k1, k2 = Submission.objects.values_list("respondent_key", flat=True)
    assert k1 != k2 and {k1, k2}.isdisjoint({g1, g2})
    with override_settings(UNIVOX_PARTICIPATION_GUARD_KEY="another-guard-key"):
        assert keys.survey_guards(results_env.survey.pk, member.email)[0] not in (g1, g2)
    member.refresh_from_db()
    before = keys.respondent_keys(results_env.survey.pk, member)
    with override_settings(UNIVOX_RESPONDENT_KEY_SECRET="another-respondent-secret"):
        assert keys.respondent_keys(results_env.survey.pk, member)[0] != before[0]


def test_guard_survives_case_and_spacing_of_the_email(results_env):
    member = results_env.make_user()
    submit(member, results_env.survey)
    guards = keys.survey_guards(results_env.survey.pk, "  " + member.email.upper())
    assert ParticipationGuard.objects.filter(guard=guards[0]).exists()


def test_previous_keys_still_match_during_rotation(results_env, settings):
    survey = results_env.survey
    member = results_env.make_user()
    submit(member, survey)
    old_guard = settings.UNIVOX_PARTICIPATION_GUARD_KEY
    old_secret = settings.UNIVOX_RESPONDENT_KEY_SECRET
    settings.UNIVOX_PARTICIPATION_GUARD_KEY = "rotated-guard-key"
    settings.UNIVOX_RESPONDENT_KEY_SECRET = "rotated-respondent-secret"
    settings.UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS = old_guard
    settings.UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS = old_secret
    fresh = User.objects.get(pk=member.pk)
    with pytest.raises(response_services.AlreadySubmitted):
        submit(fresh, survey)
    assert response_services.own_submission(survey, fresh) is not None
    # Without the previous values, the old rows no longer match (why rotation needs them).
    settings.UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS = ""
    settings.UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS = ""
    assert response_services.own_submission(survey, fresh) is None
    assert response_services.participation_state(fresh, survey) == "NOT_PARTICIPATED"


def test_salt_is_created_once(results_env):
    member = results_env.make_user()
    assert member.respondent_salt == ""
    first = keys.ensure_respondent_salt(member)
    member.respondent_salt = ""  # a stale copy
    assert keys.ensure_respondent_salt(member) == first


# --- Revision (M3.5) --------------------------------------------------------------------------


def test_revision_replaces_answers_and_counts_once(results_env):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    member = results_env.make_user()
    submit(member, survey, single=0, rating=2)
    response = client(member).put(
        resp_url(survey), answers(survey, single=1, rating=5), format="json"
    )
    assert response.status_code == 200, response.content
    assert response.json()["revision_count"] == 1
    data, _ = internal_aggregates(survey)
    q = questions(survey)
    assert data["respondents"] == 1
    assert data["questions"][str(q["rating"].pk)]["ratings"] == {"5": 1}
    assert Submission.objects.count() == 1 and ParticipationGuard.objects.count() == 1
    revision = SubmissionRevision.objects.get()
    assert revision.number == 1 and revision.revised_on == timezone.localdate()
    mine = client(member).get(resp_url(survey)).json()
    assert {a["question"]: a for a in mine["answers"]}[str(q["rating"].pk)]["rating"] == 5


def test_revision_validates_the_whole_questionnaire(results_env):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    member = results_env.make_user()
    submit(member, survey)
    response = client(member).put(resp_url(survey), {"answers": []}, format="json")
    assert response.status_code == 400
    assert Answer.objects.count() == 4  # the original answers are untouched


def test_revision_refused_when_disabled_closed_or_missing(results_env):
    survey = results_env.survey
    member = results_env.make_user()
    submit(member, survey)
    disabled = client(member).put(resp_url(survey), answers(survey), format="json")
    assert (disabled.status_code, disabled.json()["error"]["code"]) == (409, "revision_not_allowed")

    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    stranger = results_env.make_user()
    missing = client(stranger).put(resp_url(survey), answers(survey), format="json")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "no_submission")

    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    closed = client(member).put(resp_url(survey), answers(survey), format="json")
    assert closed.status_code == 409


def test_revision_withdraws_old_moderation_items(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        allow_response_revision=True,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    member = results_env.make_user()
    submit(member, survey, short="First")
    old = TextModerationItem.objects.get()
    response_services.revise(
        user=member, survey_id=survey.pk, payload=answers(survey, short="Next")
    )
    old.refresh_from_db()
    assert old.status == "WITHDRAWN" and old.text_answer is None
    assert TextModerationItem.objects.filter(status="PENDING").count() == 1


# --- Withdrawal (M3.6) ------------------------------------------------------------------------


def test_withdrawal_while_active_excludes_answers_and_keeps_the_guard(results_env):
    survey = results_env.survey
    member = results_env.make_user()
    submit(member, survey, long="gone")
    response = withdraw(member, survey)
    assert response.json() == {"survey": str(survey.pk), "status": "WITHDRAWN"}
    submission = Submission.objects.get()
    assert submission.status == "WITHDRAWN" and submission.answers.count() == 0
    assert TextAnswer.objects.count() == 0
    assert internal_aggregates(survey)[0]["respondents"] == 0
    assert ParticipationGuard.objects.count() == 1
    again = client(member).post(resp_url(survey), answers(survey), format="json")
    assert again.status_code == 409  # the guard blocks a new submission
    assert withdraw(member, survey).json()["status"] == "WITHDRAWN"  # idempotent
    status = client(member).get(f"/api/v1/surveys/{survey.pk}/participation/").json()
    assert status["status"] == "WITHDRAWN" and status["can_submit"] is False


def test_withdrawal_requires_confirmation(results_env):
    member = results_env.make_user()
    submit(member, results_env.survey)
    response = client(member).post(resp_url(results_env.survey, "withdraw/"), {}, format="json")
    assert response.status_code == 400
    assert Submission.objects.get().status == "SUBMITTED"


def test_withdrawal_without_participation_is_404(results_env):
    assert withdraw(results_env.make_user(), results_env.survey).status_code == 404


def test_withdrawal_after_closure_keeps_the_snapshot(results_env):
    survey = results_env.survey
    people = results_env.crowd(6, rating=3)
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    snapshot = AggregateSnapshot.objects.get(survey=survey)
    frozen = dict(snapshot.data)
    response = withdraw(people[0], survey)
    assert response.json()["status"] == "RECORDED"
    snapshot.refresh_from_db()
    assert snapshot.data == frozen and snapshot.respondent_count == 6
    assert internal_aggregates(survey)[0]["respondents"] == 6  # released results unchanged
    severed = Submission.objects.get(status="WITHDRAWN")
    assert severed.respondent_key is None and severed.severed_at is not None
    assert severed.answers.count() == 0
    assert withdraw(people[0], survey).json()["status"] == "RECORDED"  # idempotent
    assert ParticipationGuard.objects.filter(survey=survey).count() == 6


def test_withdrawal_after_scheduled_end_freezes_snapshot_first(results_env):
    survey = results_env.survey
    people = results_env.crowd(5)
    end_passed(survey)
    withdraw(people[0], survey)
    survey.refresh_from_db()
    assert survey.status == "CLOSED"
    assert AggregateSnapshot.objects.get(survey=survey).respondent_count == 5


def test_withdrawal_affects_only_that_survey(results_env):
    member = results_env.make_user()
    other = full_survey(results_env.org, results_env.creator, title="Other")
    submit(member, results_env.survey)
    submit(member, other)
    withdraw(member, results_env.survey)
    assert Submission.objects.get(survey=other).status == "SUBMITTED"


def test_own_response_is_visible_only_to_its_author(results_env):
    member = results_env.make_user()
    submit(member, results_env.survey)
    assert client(member).get(resp_url(results_env.survey)).status_code == 200
    assert client(results_env.make_user()).get(resp_url(results_env.survey)).status_code == 404
    assert client(results_env.creator).get(resp_url(results_env.survey)).status_code == 404


def test_member_who_became_ineligible_can_still_withdraw(results_env):
    survey = results_env.survey
    member = results_env.make_user()
    submit(member, survey)
    from apps.surveys.models import Discoverability

    Survey.objects.filter(pk=survey.pk).update(
        discoverability=Discoverability.ELIGIBLE_ONLY, open_to_students=False
    )
    assert withdraw(member, survey).json()["status"] == "WITHDRAWN"


# --- Account withdrawal and re-registration (D-012, D-027) -----------------------------------


def test_account_withdrawal_excludes_active_and_severs_closed(results_env, make_user):
    active = results_env.survey
    closed_survey = full_survey(results_env.org, results_env.creator, title="Closed")
    member = make_user()
    email = member.email
    submit(member, active)
    submit(member, closed_survey, long="kept until retention")
    for _ in range(4):
        submit(make_user(), closed_survey)
    survey_services.close(actor=results_env.creator, survey_id=closed_survey.pk)

    withdraw_account(User.objects.get(pk=member.pk))

    member.refresh_from_db()
    assert member.respondent_salt == ""
    on_active = Submission.objects.get(survey=active)
    assert on_active.status == "WITHDRAWN" and on_active.answers.count() == 0
    assert on_active.respondent_key is None
    closed_rows = Submission.objects.filter(survey=closed_survey, respondent_key__isnull=True)
    assert closed_rows.count() == 1
    kept = closed_rows.get()
    assert kept.status == "SUBMITTED" and kept.answers.count() == 5  # D-027: answers stay
    assert AggregateSnapshot.objects.get(survey=closed_survey).respondent_count == 5
    assert TextAnswer.objects.filter(answer__submission=kept).exists()  # 30-day rule applies

    # Re-registration with the same institutional email.
    member.membership = None
    again = User.objects.create_user(
        email, PASSWORD, is_active=True, email_verified_at=timezone.now()
    )
    from apps.memberships.models import MembershipRecord

    again.membership = MembershipRecord.objects.get(institutional_email=email)
    again.save()
    blocked = client(again).post(resp_url(active), answers(active), format="json")
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (409, "already_submitted")
    status = client(again).get(f"/api/v1/surveys/{active.pk}/participation/").json()
    assert status["status"] == "RECORDED"
    assert client(again).get(resp_url(closed_survey)).status_code == 404  # old answers unreachable


def test_account_withdrawal_withdraws_public_text(results_env, make_user):
    from apps.responses import moderation

    survey = full_survey(
        results_env.org,
        results_env.creator,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    member = make_user()
    submit(member, survey, short="Nice")
    item = TextModerationItem.objects.get(question=questions(survey)["short"])
    moderation.approve(
        actor=results_env.admin, item_id=item.pk, public_text="Nice", acknowledge_findings=False
    )
    withdraw_account(User.objects.get(pk=member.pk))
    item.refresh_from_db()
    assert item.status == "WITHDRAWN" and item.public_text == ""


def test_account_without_participation_withdraws_cleanly(make_user):
    member = make_user()
    withdraw_account(member)
    assert User.objects.get(pk=member.pk).withdrawn_at is not None


def test_unique_constraint_backstop_reports_a_duplicate(results_env, monkeypatch):
    """If two requests ever slipped past the row lock, the database still refuses."""
    survey = results_env.survey
    member = results_env.make_user()
    submit(member, survey)
    real_filter = ParticipationGuard.objects.filter

    class Blind:
        def exists(self):
            return False

    monkeypatch.setattr(
        ParticipationGuard.objects,
        "filter",
        lambda *a, **k: Blind() if "guard__in" in k else real_filter(*a, **k),
    )
    with pytest.raises(response_services.AlreadySubmitted):
        submit(User.objects.get(pk=member.pk), survey)
    assert Submission.objects.count() == 1
