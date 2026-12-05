"""D-057: Gemini and Groq behind one interface, with bounded automatic failover.

Both providers are always mocked here; no test reaches a real AI service.
"""

from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message

import pytest

from apps.audit.models import AuditEvent
from apps.surveys import genes
from apps.surveys.genes import availability, groq
from apps.surveys.genes.service import PROVIDERS, provider_order
from apps.surveys.models import Survey

from .test_genes import GENES, SECRET, URL, FakeResponse, body, good_draft, provider_body, q

pytestmark = pytest.mark.django_db

GROQ_SECRET = "gsk_test-groq-secret-key-0000"
BOTH = {**GENES, "GROQ_API_KEY": GROQ_SECRET, "PROVIDER_ORDER": "gemini,groq"}
GROQ_FIRST = {**BOTH, "PROVIDER_ORDER": "groq,gemini"}
LOCATION = "User location is not supported for the API use."


@pytest.fixture(autouse=True)
def _configured(settings):
    settings.UNIVOX_GENES = dict(BOTH)


def groq_body(draft=None, finish="stop", **message):
    draft = good_draft(declined=False) if draft is None else draft
    text = draft if isinstance(draft, str) else json.dumps(draft)
    return json.dumps(
        {
            "choices": [
                {
                    "finish_reason": finish,
                    "message": {"role": "assistant", "content": text, **message},
                }
            ]
        }
    ).encode()


def ok_groq():
    return FakeResponse(groq_body())


def ok_gemini():
    return FakeResponse(provider_body(good_draft()))


def groq_error(code, kind="invalid_request_error", reason="", retry="", message="zebra detail"):
    headers = Message()
    if retry:
        headers["retry-after"] = retry
    payload = {"error": {"type": kind, "code": reason, "message": message}}
    return urllib.error.HTTPError(
        groq.API_URL, code, "x", headers, io.BytesIO(json.dumps(payload).encode())
    )


def gemini_error(code, status_name, message="zebra detail"):
    payload = {"error": {"status": status_name, "message": message}}
    return urllib.error.HTTPError(
        "https://gemini.invalid", code, "x", {}, io.BytesIO(json.dumps(payload).encode())
    )


@pytest.fixture
def providers(monkeypatch):
    """Separate queues per provider; the last item of a queue repeats."""

    class Fake:
        def __init__(self):
            self.gemini = [ok_gemini]
            self.groq = [ok_groq]
            self.calls: list[str] = []
            self.requests = []
            self.timeouts = []

        def __call__(self, request, timeout=None):
            name = "groq" if "groq.com" in request.full_url else "gemini"
            self.calls.append(name)
            self.requests.append(request)
            self.timeouts.append(timeout)
            queue = getattr(self, name)
            item = queue.pop(0) if len(queue) > 1 else queue[0]
            item = item() if callable(item) else item
            if isinstance(item, BaseException):
                raise item
            return item

    fake = Fake()
    monkeypatch.setattr("apps.surveys.genes.base.urllib.request.urlopen", fake)
    return fake


@pytest.fixture
def clock(monkeypatch):
    now = [2_000_000.0]
    monkeypatch.setattr("apps.surveys.genes.availability.time.time", lambda: now[0])
    return now


def post(env, **over):
    return env.client("creator").post(URL, body(env, **over), format="json")


def audit_payload():
    return AuditEvent.objects.get(action="survey.genes_generated").payload


# --- Success without failover ----------------------------------------------------------------


def test_first_provider_success_does_not_call_the_other(survey_env, providers):
    assert post(survey_env).status_code == 200
    assert providers.calls == ["gemini"]
    assert audit_payload() == {
        "question_count": 5,
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
    }


def test_groq_success_with_a_strict_minimal_request(survey_env, providers, settings):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    before = Survey.objects.count()
    response = post(survey_env, language="ceb", audience="Faculty")
    assert response.status_code == 200, response.content
    assert response.json()["language"] == "ceb"
    assert len(response.json()["questions"]) == 5
    assert Survey.objects.count() == before
    assert providers.calls == ["groq"]
    request = providers.requests[0]
    assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert request.get_header("Authorization") == f"Bearer {GROQ_SECRET}"
    assert request.get_header("User-agent") == "UniVox-GENES/1.0"
    sent = request.data.decode()
    for private in (GROQ_SECRET, SECRET, survey_env.creator.email, survey_env.org.name):
        assert str(private) not in sent
    payload = json.loads(sent)
    assert payload["model"] == "openai/gpt-oss-20b"
    assert payload["reasoning_effort"] == "low" and payload["include_reasoning"] is False
    assert payload["max_completion_tokens"] == 1800 + 220 * 5
    assert "Cebuano" in payload["messages"][1]["content"]
    assert audit_payload()["provider"] == "groq"


def _objects(schema):
    if schema.get("type") == "object":
        yield schema
        for child in schema["properties"].values():
            yield from _objects(child)
    if "items" in schema:
        yield from _objects(schema["items"])


def test_groq_schema_meets_strict_mode_rules_and_both_share_instructions():
    req = genes.GenerationRequest("A survey about the library", 25, "fil", "")
    payload = PROVIDERS["groq"].build_request(req)[2]
    spec = payload["response_format"]["json_schema"]
    assert spec["strict"] is True
    found = list(_objects(spec["schema"]))
    assert len(found) == 2
    for obj in found:
        assert obj["additionalProperties"] is False
        assert obj["required"] == list(obj["properties"])
    assert payload["max_completion_tokens"] == 6000  # never above the configured ceiling
    gemini = PROVIDERS["gemini"].build_request(req)[2]
    assert gemini["systemInstruction"]["parts"][0]["text"] == payload["messages"][0]["content"]
    assert gemini["contents"][0]["parts"][0]["text"] == payload["messages"][1]["content"]


def test_other_groq_models_get_no_gpt_oss_parameters(settings):
    settings.UNIVOX_GENES = {**BOTH, "GROQ_MODEL": "vendor/other-model"}
    req = genes.GenerationRequest("A survey about the library", 3, "en", "")
    payload = PROVIDERS["groq"].build_request(req)[2]
    assert "reasoning_effort" not in payload and "include_reasoning" not in payload
    assert payload["response_format"]["json_schema"]["strict"] is False


# --- Failover and independent cooldowns ------------------------------------------------------


def test_gemini_location_rejection_fails_over_to_groq_and_only_pauses_gemini(
    survey_env, providers, clock, caplog
):
    caplog.set_level("INFO")
    providers.gemini = [lambda: gemini_error(400, "FAILED_PRECONDITION", LOCATION)]
    first = post(survey_env)
    assert first.status_code == 200, first.content
    assert providers.calls == ["gemini", "groq"]
    assert "GENES failover from=gemini to=groq reason=genes_unavailable" in caplog.text
    assert "GENES cooldown started provider=gemini" in caplog.text
    assert "GENES draft generated provider=groq" in caplog.text
    assert LOCATION in caplog.text and "no provider" not in caplog.text
    assert post(survey_env).status_code == 200
    assert providers.calls == ["gemini", "groq", "groq"]  # Gemini skipped while cooling down
    clock[0] += 301
    providers.gemini = [ok_gemini]
    assert post(survey_env).status_code == 200
    assert providers.calls[-1] == "gemini"  # recovered automatically
    assert "GENES provider recovered provider=gemini" in caplog.text


def test_groq_quota_fails_over_to_gemini_and_honours_retry_after(
    survey_env, providers, settings, clock
):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(429, "tokens", "rate_limit_exceeded", retry="42.5")]
    assert post(survey_env).status_code == 200
    assert providers.calls == ["groq", "gemini"]
    assert availability.remaining(PROVIDERS["groq"]) == 43
    assert availability.remaining(PROVIDERS["gemini"]) == 0
    clock[0] += 20
    post(survey_env)
    assert providers.calls[2:] == ["gemini"]
    clock[0] += 24
    providers.groq = [ok_groq]
    post(survey_env)
    assert providers.calls[3:] == ["groq"]


@pytest.mark.parametrize(
    ("retry", "expected"), [("", 60), ("2", 10), ("99999", 3600), ("soon", 60)]
)
def test_groq_quota_cooldown_is_bounded(survey_env, providers, settings, clock, retry, expected):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(429, retry=retry)]
    post(survey_env)
    assert availability.remaining(PROVIDERS["groq"]) == expected


@pytest.mark.parametrize(
    "failure",
    [
        lambda: groq_error(401, reason="invalid_api_key"),
        lambda: groq_error(403, "permissions_error"),
        lambda: groq_error(404, reason="model_not_found"),
        lambda: groq_error(400),
        lambda: groq_error(400, reason="json_validate_failed"),
        lambda: groq_error(413, "tokens"),
        lambda: groq_error(498),
        lambda: groq_error(503),
        lambda: TimeoutError(),
        lambda: urllib.error.URLError(ConnectionRefusedError("boom")),
        lambda: ConnectionResetError("dropped"),
        lambda: FakeResponse(b"not json"),
        lambda: FakeResponse(b"[]"),
        lambda: FakeResponse(b'{"choices": []}'),
        lambda: FakeResponse(groq_body(finish="length")),
        lambda: FakeResponse(groq_body("")),
        lambda: FakeResponse(groq_body({"title": "T", "description": "", "questions": []})),
        lambda: FakeResponse(
            groq_body(
                {"title": "T", "description": "", "questions": [q(question_type="SINGLE_CHOICE")]}
            )
        ),
    ],
)
def test_eligible_failures_try_the_other_provider_once(survey_env, providers, settings, failure):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [failure]
    response = post(survey_env)
    assert response.status_code == 200, response.content
    assert providers.calls == ["groq", "gemini"]


def test_too_large_request_does_not_pause_the_provider(survey_env, providers, settings):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(413, "tokens")]
    post(survey_env)
    post(survey_env)
    assert providers.calls == ["groq", "gemini", "groq", "gemini"]


def test_repeated_outages_pause_a_provider_and_a_success_resets_the_streak(
    survey_env, providers, settings, clock
):
    settings.UNIVOX_GENES = {**GROQ_FIRST, "OUTAGE_THRESHOLD": 2}
    providers.groq = [lambda: groq_error(503), ok_groq, lambda: groq_error(503)]
    post(survey_env)  # fault 1
    post(survey_env)  # success clears it
    post(survey_env)  # fault 1 again
    assert availability.remaining(PROVIDERS["groq"]) == 0
    post(survey_env)  # fault 2: pause
    assert availability.remaining(PROVIDERS["groq"]) == 60
    providers.calls.clear()
    post(survey_env)
    assert providers.calls == ["gemini"]
    clock[0] += 61
    providers.calls.clear()
    post(survey_env)  # the probe fails: straight back into cooldown
    assert providers.calls == ["groq", "gemini"]
    assert availability.remaining(PROVIDERS["groq"]) == 60


def test_only_one_request_probes_a_recovering_provider(survey_env, providers, settings, clock):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(429, retry="30"), ok_groq]
    post(survey_env)
    clock[0] += 31
    assert availability.acquire(PROVIDERS["groq"]) is True  # another request is probing
    providers.calls.clear()
    assert post(survey_env).status_code == 200
    assert providers.calls == ["gemini"]
    availability.release(PROVIDERS["groq"], True)
    post(survey_env)
    assert providers.calls == ["gemini", "groq"]


def test_probe_is_released_after_an_unexpected_error(survey_env, providers, settings, clock):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(429, retry="30"), lambda: RuntimeError("bug"), ok_groq]
    post(survey_env)
    clock[0] += 31
    assert post(survey_env).status_code == 500
    providers.calls.clear()
    assert post(survey_env).status_code == 200
    assert providers.calls == ["groq"]


# --- Credentials and configuration -----------------------------------------------------------


@pytest.mark.parametrize(
    ("missing", "used"), [("GROQ_API_KEY", "gemini"), ("GEMINI_API_KEY", "groq")]
)
def test_a_deployment_with_one_provider_works(survey_env, providers, settings, missing, used):
    settings.UNIVOX_GENES = {**BOTH, missing: ""}
    assert post(survey_env).status_code == 200
    assert providers.calls == [used]


def test_no_credentials_at_all(survey_env, providers, settings):
    settings.UNIVOX_GENES = {**BOTH, "GROQ_API_KEY": "", "GEMINI_API_KEY": ""}
    response = post(survey_env)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "genes_unavailable"
    assert "not configured on this server" in response.json()["error"]["message"]
    assert providers.calls == []


def test_an_unusable_provider_setting_does_not_block_the_other(
    survey_env, providers, settings, caplog
):
    settings.UNIVOX_GENES = {**GROQ_FIRST, "GROQ_API_KEY": "<paste here>"}
    assert post(survey_env).status_code == 200
    assert providers.calls == ["gemini"]
    assert "GROQ_API_KEY is a placeholder" in caplog.text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("groq,gemini", ["groq", "gemini"]),
        (' "Groq" , gemini, groq ', ["groq", "gemini"]),
        ("groq", ["groq"]),
        ("", ["gemini", "groq"]),
        ("openai", ["gemini", "groq"]),
    ],
)
def test_provider_order_setting(settings, value, expected):
    settings.UNIVOX_GENES = {**BOTH, "PROVIDER_ORDER": value}
    assert [p.name for p in provider_order()] == expected


# --- No provider succeeds --------------------------------------------------------------------


def test_both_unavailable_then_skipped_without_calls(survey_env, providers, settings, clock):
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    providers.groq = [lambda: groq_error(429, retry="40")]
    providers.gemini = [lambda: gemini_error(400, "FAILED_PRECONDITION", LOCATION)]
    first = post(survey_env)
    assert first.status_code == 503
    assert first.json()["error"]["code"] == "genes_quota_exhausted"
    assert first["Retry-After"] == "40"  # the provider that returns soonest
    assert "location" not in first.content.decode()
    again = post(survey_env)
    assert again.json()["error"]["code"] == "genes_quota_exhausted"
    assert providers.calls == ["groq", "gemini"]
    clock[0] += 41
    providers.groq = [ok_groq]
    assert post(survey_env).status_code == 200


def test_no_wait_is_announced_while_a_provider_can_be_retried(survey_env, providers):
    providers.gemini = [lambda: gemini_error(400, "FAILED_PRECONDITION", LOCATION)]
    providers.groq = [lambda: groq_error(503)]
    response = post(survey_env)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "genes_provider_error"
    assert "Retry-After" not in response


def test_attempts_are_bounded(survey_env, providers):
    providers.gemini = [lambda: gemini_error(503, "UNAVAILABLE")]
    providers.groq = [lambda: groq_error(503)]
    assert post(survey_env).status_code == 502
    assert providers.calls == ["gemini", "groq", "groq"]  # providers + MAX_RETRIES


def test_the_first_provider_leaves_time_for_the_second(survey_env, providers, monkeypatch):
    now = [0.0]
    monkeypatch.setattr("apps.surveys.genes.service.time.monotonic", lambda: now[0])

    def slow():
        now[0] += 35
        return TimeoutError()

    providers.gemini = [slow]
    assert post(survey_env).status_code == 200
    assert providers.timeouts == [35, 25]


def test_no_second_provider_once_the_deadline_is_spent(survey_env, providers, monkeypatch):
    now = [0.0]
    monkeypatch.setattr("apps.surveys.genes.service.time.monotonic", lambda: now[0])

    def hang():
        now[0] += 58
        return TimeoutError()

    providers.gemini = [hang]
    response = post(survey_env)
    assert response.status_code == 504
    assert providers.calls == ["gemini"]


# --- Safety refusals -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("order", "refusal"),
    [
        ("groq,gemini", lambda: FakeResponse(groq_body(good_draft(declined=True, questions=[])))),
        ("groq,gemini", lambda: FakeResponse(groq_body(finish="content_filter"))),
        ("groq,gemini", lambda: FakeResponse(groq_body("", refusal="I can't help with that."))),
        ("gemini,groq", lambda: FakeResponse(provider_body(good_draft(), finish="SAFETY"))),
        ("gemini,groq", lambda: FakeResponse(b'{"promptFeedback": {"blockReason": "SAFETY"}}')),
        ("gemini,groq", lambda: FakeResponse(provider_body(good_draft(declined=True)))),
    ],
)
def test_a_safety_refusal_is_final(survey_env, providers, settings, order, refusal):
    settings.UNIVOX_GENES = {**BOTH, "PROVIDER_ORDER": order, "FAILURES_PER_WINDOW": 1}
    first = order.split(",")[0]
    setattr(providers, first, [refusal])
    response = post(survey_env)
    assert response.status_code == 422, response.content
    assert response.json()["error"]["code"] == "genes_refused"
    assert providers.calls == [first]
    assert availability.remaining(PROVIDERS[first]) == 0  # nothing wrong with the provider
    assert post(survey_env).json()["error"]["code"] == "genes_cooldown"  # it counted once


def test_a_refusal_by_the_second_provider_is_also_final(survey_env, providers):
    providers.gemini = [lambda: gemini_error(503, "UNAVAILABLE")]
    providers.groq = [lambda: FakeResponse(groq_body(finish="content_filter"))]
    assert post(survey_env).json()["error"]["code"] == "genes_refused"
    assert providers.calls == ["gemini", "groq"]


# --- Application limits and accounting -------------------------------------------------------


def test_a_draft_reached_by_failover_counts_as_one_success(survey_env, providers, settings):
    settings.UNIVOX_GENES = {**BOTH, "SUCCESS_PER_HOUR": 2, "FAILURES_PER_WINDOW": 1}
    providers.gemini = [lambda: FakeResponse(provider_body("not json"))]
    assert post(survey_env).status_code == 200
    assert post(survey_env).status_code == 200  # the failed first attempts were not counted
    blocked = post(survey_env)
    assert blocked.json()["error"]["code"] == "genes_limit_reached"
    assert len(providers.calls) == 4  # the limit is checked before any provider
    assert AuditEvent.objects.filter(action="survey.genes_generated").count() == 2


def test_a_generation_failing_on_both_counts_one_failure(survey_env, providers, settings):
    settings.UNIVOX_GENES = {**BOTH, "FAILURES_PER_WINDOW": 2}
    providers.gemini = [lambda: FakeResponse(provider_body("not json"))]
    providers.groq = [lambda: FakeResponse(groq_body("not json"))]
    assert post(survey_env).json()["error"]["code"] == "genes_invalid_output"
    last = post(survey_env)
    assert last.json()["error"]["code"] == "genes_invalid_output"
    assert last["Retry-After"] == "600"
    assert post(survey_env).json()["error"]["code"] == "genes_cooldown"
    assert len(providers.calls) == 4


def test_invalid_input_and_authorization_never_reach_a_provider(survey_env, providers):
    assert post(survey_env, question_count=0).status_code == 400
    assert survey_env.client("participant").post(URL, body(survey_env)).status_code == 403
    assert providers.calls == []


def test_a_second_request_is_refused_during_failover(survey_env, providers):
    seen = []

    def during():
        seen.append(post(survey_env))
        return gemini_error(503, "UNAVAILABLE")

    providers.gemini = [during]
    assert post(survey_env).status_code == 200
    assert seen[0].json()["error"]["code"] == "genes_in_progress"
    assert providers.calls == ["gemini", "groq"]


# --- Logs ------------------------------------------------------------------------------------


def test_logs_carry_provider_metadata_but_no_secrets_or_content(survey_env, providers, caplog):
    caplog.set_level("DEBUG")
    providers.gemini = [lambda: gemini_error(403, "PERMISSION_DENIED", f"no {GROQ_SECRET}")]
    providers.groq = [
        lambda: groq_error(
            403,
            "permissions_error",
            message=f"Blocked for org_01abcdefghijklmnopqrstuvwx using {GROQ_SECRET} {SECRET}",
        ),
    ]
    response = post(survey_env, prompt="Confidential zebra migration topic")
    assert response.status_code == 503
    for private in (SECRET, GROQ_SECRET, "zebra", "org_01abc", "Bearer"):
        assert private not in caplog.text
        assert private not in response.content.decode()
    assert "provider=gemini" in caplog.text and "provider=groq" in caplog.text
    assert "Blocked for [redacted]" in caplog.text
    assert "duration_ms=" in caplog.text
    assert "no provider can produce a draft" in caplog.text


def test_successful_generation_logs_no_content(survey_env, providers, settings, caplog):
    caplog.set_level("DEBUG")
    settings.UNIVOX_GENES = dict(GROQ_FIRST)
    assert post(survey_env, prompt="Confidential zebra migration topic").status_code == 200
    assert "zebra" not in caplog.text and "Library Services" not in caplog.text
    assert GROQ_SECRET not in caplog.text
    assert "model=openai/gpt-oss-20b" in caplog.text
