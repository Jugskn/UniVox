"""M3.3/M3.4: answer validation, submission, eligibility, lifecycle, duplicates, idempotency."""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.memberships.models import MembershipStatus, MemberType
from apps.responses.models import (
    Answer,
    AnswerSelection,
    ParticipationGuard,
    Submission,
    TextAnswer,
    TextModerationItem,
)
from apps.surveys import services as survey_services
from apps.surveys.models import Discoverability, Survey, TextResponseVisibility
from tests.response_support import (
    answers,
    client,
    end_passed,
    full_survey,
    option_ids,
    questions,
    submit,
)
from tests.survey_support import scheduled

pytestmark = pytest.mark.django_db


def url(survey, suffix="response/"):
    return f"/api/v1/surveys/{survey.pk}/{suffix}"


def post(user, survey, payload, **headers):
    return client(user).post(url(survey), payload, format="json", headers=headers)


def counts():
    return (
        Submission.objects.count(),
        Answer.objects.count(),
        AnswerSelection.objects.count(),
        TextAnswer.objects.count(),
        ParticipationGuard.objects.count(),
    )


def errors_for(response, question):
    return [e["code"] for e in response.json()["error"]["details"]["answers"][str(question.pk)]]


# --- Happy paths for every question type --------------------------------------------------


def test_submit_every_question_type(results_env):
    member = results_env.make_user()
    survey = results_env.survey
    response = post(member, survey, answers(survey, multi=(0, 2), rating=5, long="Thanks"))
    assert response.status_code == 201, response.content
    body = response.json()
    assert body["status"] == "SUBMITTED" and body["can_submit"] is False
    assert body["can_withdraw"] is True
    submission = Submission.objects.get()
    q = questions(survey)
    by_question = {a.question_id: a for a in submission.answers.all()}
    assert set(by_question) == {q[k].pk for k in ("single", "multi", "rating", "short", "long")}
    assert by_question[q["rating"].pk].rating == 5
    assert sorted(str(s.option_id) for s in by_question[q["multi"].pk].selections.all()) == sorted(
        [option_ids(q["multi"])[0], option_ids(q["multi"])[2]]
    )
    assert by_question[q["short"].pk].text.body == "Fine"
    assert by_question[q["long"].pk].text.body == "Thanks"


def test_optional_question_may_be_skipped_in_every_way(results_env):
    survey = results_env.survey
    q = questions(survey)
    for long_value in (None, "", "   "):
        member = results_env.make_user()
        payload = answers(survey)
        if long_value is not None:
            payload["answers"].append({"question": str(q["long"].pk), "text": long_value})
        assert post(member, survey, payload).status_code == 201
    assert not Answer.objects.filter(question=q["long"]).exists()


def test_text_is_normalized(results_env):
    member = results_env.make_user()
    survey = results_env.survey
    payload = answers(survey, short="  two\nlines ", long="para one\r\n\r\npara two")
    assert post(member, survey, payload).status_code == 201
    q = questions(survey)
    assert TextAnswer.objects.get(answer__question=q["short"]).body == "two lines"
    assert TextAnswer.objects.get(answer__question=q["long"]).body == "para one\n\npara two"


# --- Validation: nothing is stored on any error ---------------------------------------------


def _mutate(survey, fn):
    payload = answers(survey)
    fn(payload["answers"], questions(survey))
    return payload


INVALID = {
    "missing_required": (
        lambda items, q: items.pop(0),
        "single",
        "required",
    ),
    "empty_required_choice": (
        lambda items, q: items[0].update(selected_options=[]),
        "single",
        "required",
    ),
    "blank_required_text": (lambda items, q: items[3].update(text="   "), "short", "required"),
    "two_options_single": (
        lambda items, q: items[0].update(selected_options=option_ids(q["single"])[:2]),
        "single",
        "selection_count",
    ),
    "too_many_multi": (
        lambda items, q: items[1].update(selected_options=option_ids(q["multi"])),
        "multi",
        "selection_count",
    ),
    "duplicate_selection": (
        lambda items, q: items[1].update(selected_options=[option_ids(q["multi"])[0]] * 2),
        "multi",
        "duplicate_selection",
    ),
    "foreign_option": (
        lambda items, q: items[0].update(selected_options=[option_ids(q["multi"])[0]]),
        "single",
        "unknown_option",
    ),
    "garbage_option": (
        lambda items, q: items[0].update(selected_options=["nope"]),
        "single",
        "unknown_option",
    ),
    "options_not_list": (
        lambda items, q: items[0].update(selected_options="x"),
        "single",
        "invalid_type",
    ),
    "rating_low": (lambda items, q: items[2].update(rating=0), "rating", "out_of_range"),
    "rating_high": (lambda items, q: items[2].update(rating=6), "rating", "out_of_range"),
    "rating_float": (lambda items, q: items[2].update(rating=4.5), "rating", "invalid_type"),
    "rating_bool": (lambda items, q: items[2].update(rating=True), "rating", "invalid_type"),
    "rating_string": (lambda items, q: items[2].update(rating="4"), "rating", "invalid_type"),
    "text_too_long": (lambda items, q: items[3].update(text="x" * 21), "short", "too_long"),
    "text_not_string": (lambda items, q: items[3].update(text=5), "short", "invalid_type"),
    "text_control_chars": (
        lambda items, q: items[3].update(text="bad\x00byte"),
        "short",
        "invalid_characters",
    ),
    "wrong_field_for_type": (
        lambda items, q: items[2].update(text="five"),
        "rating",
        "wrong_answer_field",
    ),
    "unknown_field": (lambda items, q: items[2].update(weight=2), "rating", "unknown_field"),
    "duplicate_question": (
        lambda items, q: items.append(dict(items[2])),
        "rating",
        "duplicate_answer",
    ),
}


@pytest.mark.parametrize("case", INVALID, ids=list(INVALID))
def test_invalid_answers_are_rejected_and_nothing_is_stored(results_env, case):
    mutate, key, code = INVALID[case]
    survey = results_env.survey
    before = counts()
    response = post(results_env.make_user(), survey, _mutate(survey, mutate))
    assert response.status_code == 400, response.content
    assert response.json()["error"]["code"] == "validation_error"
    assert code in errors_for(response, questions(survey)[key])
    assert counts() == before


def test_unknown_and_cross_survey_questions(results_env):
    survey = results_env.survey
    other = full_survey(results_env.org, results_env.creator, title="Other")
    payload = answers(survey)
    foreign = questions(other)["rating"]
    payload["answers"].append({"question": str(foreign.pk), "rating": 3})
    payload["answers"].append({"question": str(uuid.uuid4()), "rating": 3})
    response = post(results_env.make_user(), survey, payload)
    assert response.status_code == 400
    details = response.json()["error"]["details"]["answers"]
    assert details[str(foreign.pk)][0]["code"] == "unknown_question"
    assert len(details) == 2
    assert Submission.objects.count() == 0


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"answers": "x"},
        {"answers": [1]},
        {"answers": [{"rating": 3}]},
        {"answers": [], "extra": 1},
        {"answers": [{}] * 201},
    ],
)
def test_malformed_payloads(results_env, payload):
    response = post(results_env.make_user(), results_env.survey, payload)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert Submission.objects.count() == 0


def test_all_errors_are_reported_together(results_env):
    survey = results_env.survey
    response = post(results_env.make_user(), survey, {"answers": []})
    details = response.json()["error"]["details"]["answers"]
    assert len(details) == 4  # every required question, the optional one is fine


# --- Authentication, membership, eligibility, lifecycle -----------------------------------


def test_visitor_cannot_submit(results_env):
    response = APIClient().post(url(results_env.survey), answers(results_env.survey), format="json")
    assert response.status_code == 401


def test_csrf_is_enforced_on_submit(results_env):
    member = results_env.make_user()
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(member)
    response = c.post(url(results_env.survey), answers(results_env.survey), format="json")
    assert response.status_code == 403
    assert Submission.objects.count() == 0


def test_member_without_active_record_cannot_submit(results_env, make_user):
    member = make_user()
    member.membership.status = MembershipStatus.INACTIVE
    member.membership.save()
    response = post(member, results_env.survey, answers(results_env.survey))
    assert response.status_code == 403
    no_record = make_user(membership=False)
    assert post(no_record, results_env.survey, answers(results_env.survey)).status_code == 403
    assert Submission.objects.count() == 0


def test_ineligible_member_is_refused_with_reasons(results_env, make_user, make_membership):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(open_to_faculty=False)
    faculty = make_user(membership=False)
    faculty.membership = make_membership(email=faculty.email, member_type=MemberType.FACULTY)
    faculty.save()
    response = post(faculty, survey, answers(survey))
    assert response.status_code == 403
    body = response.json()["error"]
    assert body["code"] == "not_eligible"
    assert body["details"]["reasons"][0]["code"] == "member_type"
    assert Submission.objects.count() == 0 and ParticipationGuard.objects.count() == 0


def test_eligible_only_survey_is_hidden_from_ineligible_members(results_env, make_user):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(
        discoverability=Discoverability.ELIGIBLE_ONLY, open_to_students=False
    )
    assert post(make_user(), survey, answers(survey)).status_code == 404


def test_self_declared_profile_data_is_ignored(results_env, make_user):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(open_to_students=False)
    student = make_user()
    student.display_name = "FACULTY"
    student.save()
    assert post(student, survey, answers(survey)).status_code == 403


def test_scheduled_closed_and_removed_surveys_refuse(results_env):
    survey_env_creator = results_env.creator
    upcoming = scheduled(results_env.org, survey_env_creator)
    member = results_env.make_user()
    response = post(member, upcoming, {"answers": []})
    assert response.status_code == 409
    assert response.json()["error"]["details"]["state_reason"]["code"] == "not_open_yet"

    survey_services.close(actor=results_env.creator, survey_id=results_env.survey.pk)
    response = post(member, results_env.survey, answers(results_env.survey))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "survey_not_accepting"

    live = full_survey(results_env.org, results_env.creator, title="Removed one")
    survey_services.remove(
        actor=results_env.admin, survey_id=live.pk, reason_category="SPAM", note="x"
    )
    assert post(member, live, answers(live)).status_code == 404
    assert Submission.objects.count() == 0


def test_survey_whose_end_passed_refuses(results_env):
    survey = results_env.survey
    end_passed(survey)
    response = post(results_env.make_user(), survey, answers(survey))
    assert response.status_code == 409
    assert Submission.objects.count() == 0


def test_draft_is_not_found(survey_env):
    from tests.survey_support import ready_draft

    draft = ready_draft(survey_env.org, survey_env.creator)
    assert post(survey_env.participant, draft, {"answers": []}).status_code == 404
    assert post(survey_env.creator, draft, {"answers": []}).status_code == 404


# --- Duplicates and idempotency -----------------------------------------------------------


def test_second_submission_is_rejected(results_env):
    member = results_env.make_user()
    survey = results_env.survey
    assert post(member, survey, answers(survey)).status_code == 201
    second = post(member, survey, answers(survey, single=1))
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_submitted"
    assert Submission.objects.count() == 1 and ParticipationGuard.objects.count() == 1


def test_idempotent_retry_returns_the_original_result(results_env):
    member = results_env.make_user()
    survey = results_env.survey
    first = post(member, survey, answers(survey), **{"Idempotency-Key": "retry-key-0001"})
    retry = post(member, survey, answers(survey), **{"Idempotency-Key": "retry-key-0001"})
    other_key = post(member, survey, answers(survey), **{"Idempotency-Key": "another-key-02"})
    assert (first.status_code, retry.status_code, other_key.status_code) == (201, 200, 409)
    assert retry.json()["status"] == "SUBMITTED"
    assert Submission.objects.count() == 1


def test_invalid_idempotency_key(results_env):
    response = post(
        results_env.make_user(),
        results_env.survey,
        answers(results_env.survey),
        **{"Idempotency-Key": "bad key!"},
    )
    assert response.status_code == 400


def test_rejections_are_logged_without_identity(results_env):
    member = results_env.make_user()
    survey = results_env.survey
    post(member, survey, answers(survey))
    post(member, survey, answers(survey))
    event = AuditEvent.objects.get(action="response.rejected")
    assert event.actor_id is None and event.ip_address is None and event.user_agent == ""
    assert event.payload["reason"] == "already_submitted"
    assert set(event.payload) == {"reason", "source"}
    assert event.target_id == str(survey.pk)
    # Accepted submissions are never audited per person.
    assert not AuditEvent.objects.filter(actor=member).exists()


def test_multiple_devices_share_one_submission(results_env):
    member = results_env.make_user()
    phone, laptop = client(member), client(member)
    survey = results_env.survey
    assert phone.post(url(survey), answers(survey), format="json").status_code == 201
    assert laptop.post(url(survey), answers(survey), format="json").status_code == 409


# --- Storage privacy ------------------------------------------------------------------------


def test_answer_rows_hold_no_identity(results_env):
    member = results_env.make_user()
    submit(member, results_env.survey)
    submission = Submission.objects.get()
    columns = {f.name for f in Submission._meta.get_fields()}
    assert not columns & {"user", "account", "email", "membership", "ip_address"}
    assert member.email not in str(Submission.objects.values().get())
    assert str(member.pk) not in submission.respondent_key
    guard = ParticipationGuard.objects.get()
    assert guard.guard != submission.respondent_key
    assert {f.name for f in ParticipationGuard._meta.get_fields()} == {
        "id",
        "survey",
        "guard",
        "recorded_on",
    }


def test_public_text_survey_queues_text_for_moderation(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        text_response_visibility=TextResponseVisibility.PUBLIC_AFTER_MODERATION,
    )
    submit(results_env.make_user(), survey, short="Call 09171234567", long="ok")
    items = TextModerationItem.objects.filter(survey=survey)
    assert items.count() == 2
    flagged = items.get(question=questions(survey)["short"])
    assert "PHONE" in flagged.flags and flagged.status == "PENDING"
    assert "0917" not in str(flagged.flags)


def test_private_text_survey_queues_nothing(results_env):
    submit(results_env.make_user(), results_env.survey, long="hello")
    assert TextModerationItem.objects.count() == 0


def test_discovery_cards_show_the_viewers_own_participation(results_env):
    survey = results_env.survey
    other = full_survey(results_env.org, results_env.creator, title="Untouched")
    member = results_env.make_user()
    submit(member, survey)
    cards = {c["id"]: c for c in client(member).get("/api/v1/surveys/").json()["results"]}
    assert cards[str(survey.pk)]["viewer_participation"] == "SUBMITTED"
    assert cards[str(other.pk)]["viewer_participation"] == "NOT_PARTICIPATED"
    detail = client(member).get(f"/api/v1/surveys/{survey.pk}/").json()
    assert detail["viewer_participation"] == "SUBMITTED"
    visitor = APIClient().get("/api/v1/surveys/").json()["results"][0]
    assert visitor["viewer_participation"] is None
    # Someone else's participation never shows.
    stranger = client(results_env.make_user()).get(f"/api/v1/surveys/{survey.pk}/").json()
    assert stranger["viewer_participation"] == "NOT_PARTICIPATED"
