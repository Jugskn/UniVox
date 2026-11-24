"""M3.10: privacy screening, moderation workflow, public and private text release."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.responses import screening
from apps.responses.models import TextModerationItem
from apps.surveys import services as survey_services
from apps.surveys.models import ResultsAudience, ResultsTiming, TextResponseVisibility
from tests.response_support import client, full_survey, questions, submit

pytestmark = pytest.mark.django_db
PUBLIC_TEXT = TextResponseVisibility.PUBLIC_AFTER_MODERATION


# --- Screening ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,code",
    [
        ("mail me at juan.dc@cmu.edu.ph", "EMAIL"),
        ("text 0917 123 4567 please", "PHONE"),
        ("call +639171234567", "PHONE"),
        ("my id is 2021-04512", "ID_NUMBER"),
        ("ID no: 88123", "ID_NUMBER"),
        ("see https://example.com/x", "URL"),
        ("follow @juan_dc", "SOCIAL_HANDLE"),
        ("number 123456789", "LONG_NUMBER"),
        ("My name is Juan", "SELF_IDENTIFICATION"),
        ("ako si Maria", "SELF_IDENTIFICATION"),
        ("Ang akong ngalan kay Pedro", "SELF_IDENTIFICATION"),
        ("Prof. Santos is unfair", "NAMED_PERSON"),
        ("I'm the only nursing student in section B", "CONTEXTUAL_DETAIL"),
        ("as class president I think", "CONTEXTUAL_DETAIL"),
    ],
)
def test_screening_finds_identifiers(text, code):
    assert code in {f.code for f in screening.screen(text)}


@pytest.mark.parametrize(
    "text",
    ["The library should open longer.", "Mas maayo kung taas ang oras.", "Rate: good, 5 stars"],
)
def test_screening_passes_plain_opinions(text):
    assert screening.screen(text) == []


def test_findings_hold_no_matched_text():
    finding = screening.screen("email a@b.ph")[0].as_dict()
    assert set(finding) == {"code", "severity", "start", "end"}


# --- Moderation workflow ------------------------------------------------------------------------


@pytest.fixture
def public_survey(results_env):
    return full_survey(results_env.org, results_env.creator, text_response_visibility=PUBLIC_TEXT)


def moderation_url(item, action=""):
    return f"/api/v1/admin/text-moderation/{item.pk}/{action}"


def test_queue_shows_raw_text_and_findings_to_admins(results_env, public_survey):
    submit(results_env.make_user(), public_survey, short="Email x@y.ph")
    body = client(results_env.admin).get("/api/v1/admin/text-moderation/?status=PENDING").json()
    short_item = next(
        i for i in body["results"] if i["question"] == str(questions(public_survey)["short"].pk)
    )
    assert short_item["text"] == "Email x@y.ph"
    assert short_item["flags"] == ["EMAIL", "URL"] or "EMAIL" in short_item["flags"]
    assert any(f["code"] == "EMAIL" for f in short_item["findings"])
    assert "respondent" not in str(body) and "submission" not in str(body)


def test_approval_publishes_the_edited_version_and_is_audited(results_env, public_survey):
    submit(results_env.make_user(), public_survey, short="Bus is late")
    item = TextModerationItem.objects.get(question=questions(public_survey)["short"])
    response = client(results_env.admin).post(
        moderation_url(item, "approve/"),
        {"public_text": "The bus is late", "confirm_deidentified": True, "note": "ok"},
        format="json",
    )
    assert response.status_code == 200, response.content
    item.refresh_from_db()
    assert item.status == "APPROVED" and item.public_text == "The bus is late"
    assert response.json()["text"] is None  # raw text not shown after a decision
    event = AuditEvent.objects.get(action="text_moderation.approved")
    assert event.actor == results_env.admin and "Bus is late" not in str(event.payload)
    assert event.payload["edited"] is True


@pytest.mark.parametrize(
    "body,code",
    [
        ({"public_text": "ok"}, "validation_error"),  # no confirmation
        ({"public_text": "ok", "confirm_deidentified": False}, "validation_error"),
        ({"public_text": "", "confirm_deidentified": True}, "validation_error"),
        ({"public_text": "reach me at a@b.ph", "confirm_deidentified": True}, "identifier_remains"),
        (
            {"public_text": "Prof. Cruz rocks", "confirm_deidentified": True},
            "findings_not_acknowledged",
        ),
    ],
)
def test_approval_refusals(results_env, public_survey, body, code):
    submit(results_env.make_user(), public_survey, short="whatever")
    item = TextModerationItem.objects.get(question=questions(public_survey)["short"])
    response = client(results_env.admin).post(moderation_url(item, "approve/"), body, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code
    item.refresh_from_db()
    assert item.status == "PENDING" and item.public_text == ""


def test_acknowledged_findings_can_be_approved(results_env, public_survey):
    submit(results_env.make_user(), public_survey, short="Prof. Cruz rocks")
    item = TextModerationItem.objects.get(question=questions(public_survey)["short"])
    response = client(results_env.admin).post(
        moderation_url(item, "approve/"),
        {"public_text": "A professor rocks", "confirm_deidentified": True},
        format="json",
    )
    assert response.status_code == 200
    assert (
        client(results_env.admin)
        .post(
            moderation_url(item, "approve/"),
            {"public_text": "A professor rocks", "confirm_deidentified": True},
            format="json",
        )
        .status_code
        == 409
    )  # decided items cannot be decided again


def test_rejection(results_env, public_survey):
    submit(results_env.make_user(), public_survey, short="spam spam")
    item = TextModerationItem.objects.get(question=questions(public_survey)["short"])
    response = client(results_env.admin).post(
        moderation_url(item, "reject/"), {"reason": "OFF_TOPIC"}, format="json"
    )
    assert response.status_code == 200 and response.json()["status"] == "REJECTED"
    assert (
        client(results_env.admin)
        .post(moderation_url(item, "reject/"), {"reason": "OFF_TOPIC"}, format="json")
        .status_code
        == 409
    )


def test_creators_cannot_moderate(results_env, public_survey):
    submit(results_env.make_user(), public_survey)
    item = TextModerationItem.objects.first()
    for user in (results_env.creator, results_env.make_user()):
        assert client(user).get("/api/v1/admin/text-moderation/").status_code == 403
        assert (
            client(user)
            .post(
                moderation_url(item, "approve/"),
                {"public_text": "x", "confirm_deidentified": True},
                format="json",
            )
            .status_code
            == 403
        )


def test_removed_survey_text_cannot_be_approved(results_env, public_survey):
    submit(results_env.make_user(), public_survey)
    item = TextModerationItem.objects.first()
    survey_services.remove(
        actor=results_env.admin, survey_id=public_survey.pk, reason_category="SPAM", note="x"
    )
    response = client(results_env.admin).post(
        moderation_url(item, "approve/"),
        {"public_text": "Fine", "confirm_deidentified": True},
        format="json",
    )
    assert response.status_code == 409


# --- Release of text ----------------------------------------------------------------------------


def text_url(survey, question, prefix=""):
    return f"/api/v1/{prefix}surveys/{survey.pk}/text-responses/?question={question.pk}"


def approve_all(admin, survey, question):
    from apps.responses import moderation

    for item in TextModerationItem.objects.filter(question=question, status="PENDING"):
        moderation.approve(
            actor=admin,
            item_id=item.pk,
            public_text=f"Edited {item.pk.hex[:4]}",
            acknowledge_findings=True,
        )


def test_public_text_needs_approval_and_threshold(results_env, public_survey):
    short = questions(public_survey)["short"]
    for i in range(4):
        submit(results_env.make_user(), public_survey, short=f"Answer {i}")
    approve_all(results_env.admin, public_survey, short)
    below = APIClient().get(text_url(public_survey, short))
    assert below.status_code == 403 and below.json()["error"]["details"]["reason"] == "suppressed"
    submit(results_env.make_user(), public_survey, short="Fifth, unmoderated")
    body = APIClient().get(text_url(public_survey, short)).json()
    assert body["count"] == 4  # the pending fifth answer is not shown
    assert all(r["text"].startswith("Edited") for r in body["results"])
    assert "Fifth" not in str(body)
    results = APIClient().get(f"/api/v1/surveys/{public_survey.pk}/results/").json()
    short_result = next(q for q in results["questions"] if q["id"] == str(short.pk))
    assert short_result["text"] == {"answer_count": 5, "public_excerpts": 4}


def test_private_text_is_never_public(results_env):
    survey = results_env.survey  # PRIVATE text
    results_env.crowd(5, short="secret")
    response = APIClient().get(text_url(survey, questions(survey)["short"]))
    assert response.status_code == 403
    assert response.json()["error"]["details"]["reason"] == "text_not_public"
    assert "secret" not in response.content.decode()


def test_text_follows_result_timing(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        text_response_visibility=PUBLIC_TEXT,
        results_timing=ResultsTiming.AFTER_CLOSING,
        results_audience=ResultsAudience.EVERYONE,
    )
    short = questions(survey)["short"]
    for _ in range(5):
        submit(results_env.make_user(), survey)
    approve_all(results_env.admin, survey, short)
    assert APIClient().get(text_url(survey, short)).status_code == 403
    survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    assert APIClient().get(text_url(survey, short)).json()["count"] == 5


def test_creators_read_private_text_past_threshold_only(results_env):
    survey = results_env.survey
    short = questions(survey)["short"]
    results_env.crowd(4, short="hidden")
    url = text_url(survey, short, "creator/")
    assert client(results_env.creator).get(url).status_code == 403
    results_env.crowd(1, short="fifth")
    body = client(results_env.creator).get(url).json()
    assert body["count"] == 5
    assert set(body["results"][0]) == {"text", "redacted"}  # no ids, no times
    assert client(results_env.admin).get(url).status_code == 403  # D-033: not administrators
    assert client(results_env.make_user()).get(url).status_code == 403


def test_creators_see_only_moderated_text_of_public_surveys(results_env, public_survey):
    short = questions(public_survey)["short"]
    for i in range(5):
        submit(results_env.make_user(), public_survey, short=f"raw {i}")
    url = text_url(public_survey, short, "creator/")
    assert client(results_env.creator).get(url).json()["count"] == 0  # nothing approved yet
    approve_all(results_env.admin, public_survey, short)
    body = client(results_env.creator).get(url).json()
    assert body["count"] == 5 and "raw" not in str(body)


def test_text_question_parameter_is_validated(results_env):
    survey = results_env.survey
    for bad in ("", "?question=nope", f"?question={questions(survey)['rating'].pk}"):
        response = APIClient().get(f"/api/v1/surveys/{survey.pk}/text-responses/{bad}")
        assert response.status_code == 400
