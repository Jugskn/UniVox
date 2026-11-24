"""M3.11: WebSocket authentication, origin, authorization, safe payloads, coalescing,
re-authorization, and Redis failure handling."""

from __future__ import annotations

import json
from unittest import mock

import pytest
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.test import Client

from apps.realtime import notify
from apps.responses import services as response_services
from apps.responses.validation import AnswersInvalid
from apps.surveys import services as survey_services
from apps.surveys.models import Discoverability, ResultsAudience, ResultsTiming, Survey
from config.asgi import application
from tests.response_support import answers, full_survey, submit

# Channels closes non-autocommit connections around database_sync_to_async, so consumer
# tests run against committed data.
pytestmark = pytest.mark.django_db(transaction=True)
ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def _origins(settings):
    settings.UNIVOX_WEBSOCKET_ALLOWED_ORIGINS = [ORIGIN]


def session_cookie(user) -> str:
    c = Client()
    c.force_login(user)
    return c.cookies[settings.SESSION_COOKIE_NAME].value


def headers(user=None, origin=ORIGIN):
    out = []
    if origin is not None:
        out.append((b"origin", origin.encode()))
    if user is not None:
        out.append((b"cookie", f"{settings.SESSION_COOKIE_NAME}={session_cookie(user)}".encode()))
    return out


def communicator(survey_id, hdrs):
    return WebsocketCommunicator(application, f"/ws/v1/surveys/{survey_id}/results/", headers=hdrs)


def run(coro_fn):
    return async_to_sync(coro_fn)()


async def receive(comm, timeout=1):
    return json.loads(await comm.receive_from(timeout=timeout))


# --- Handshake: origin, authentication, visibility -----------------------------------------


def test_anonymous_can_subscribe_to_a_public_survey(results_env):
    survey = results_env.survey

    async def scenario():
        comm = communicator(survey.pk, headers())
        connected, _ = await comm.connect()
        assert connected
        hello = await receive(comm)
        assert hello["type"] == "subscribed" and hello["survey"] == str(survey.pk)
        assert hello["results_available"] is True and hello["status"] == "ACTIVE"
        assert set(hello) == {
            "type",
            "survey",
            "status",
            "results_available",
            "version",
            "suppressed",
        }
        assert hello["suppressed"] is True  # no respondents yet
        await comm.send_to(text_data=json.dumps({"type": "ping"}))
        assert (await receive(comm))["type"] == "pong"
        await comm.disconnect()

    run(scenario)


@pytest.mark.parametrize("origin", [None, "https://evil.example", "http://localhost:5174", "null"])
def test_foreign_or_missing_origin_is_refused(results_env, origin):
    async def scenario():
        comm = communicator(results_env.survey.pk, headers(origin=origin))
        connected, _ = await comm.connect()
        assert not connected

    run(scenario)


def test_hidden_missing_and_draft_surveys_are_refused(results_env, survey_env):
    import uuid

    from tests.survey_support import ready_draft

    hidden = full_survey(
        results_env.org,
        results_env.creator,
        title="Hidden",
        discoverability=Discoverability.ELIGIBLE_ONLY,
        open_to_students=False,
    )
    draft = ready_draft(results_env.org, results_env.creator)
    member = headers(results_env.make_user())
    cases = [(hidden.pk, member), (uuid.uuid4(), member), (draft.pk, member), (draft.pk, headers())]

    async def scenario():
        for target, hdrs in cases:
            comm = communicator(target, hdrs)
            connected, _ = await comm.connect()
            assert not connected, target

    run(scenario)


def test_creator_may_subscribe_to_own_draft_and_admin_to_anything(results_env):
    from tests.survey_support import ready_draft

    draft = ready_draft(results_env.org, results_env.creator)
    viewers = [headers(results_env.creator), headers(results_env.admin)]

    async def scenario():
        for hdrs in viewers:
            comm = communicator(draft.pk, hdrs)
            connected, _ = await comm.connect()
            assert connected
            hello = await receive(comm)
            assert hello["results_available"] is False and hello["version"] is None
            await comm.disconnect()

    run(scenario)


def test_invalid_session_cookie_is_treated_as_anonymous(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="Members",
        discoverability=Discoverability.ELIGIBLE_ONLY,
    )

    async def scenario():
        hdrs = [(b"origin", ORIGIN.encode()), (b"cookie", b"univox_session=forged")]
        comm = communicator(survey.pk, hdrs)
        connected, _ = await comm.connect()
        assert not connected  # ELIGIBLE_ONLY is not visible to anonymous viewers

    run(scenario)


# --- Notifications -------------------------------------------------------------------------------


def test_results_change_is_pushed_without_data(results_env):
    survey = results_env.survey
    results_env.crowd(4)
    viewer = headers(results_env.make_user())
    fifth = results_env.make_user()

    async def scenario():
        comm = communicator(survey.pk, viewer)
        await comm.connect()
        hello = await receive(comm)
        # Fifth respondent: results become available; the commit hook notifies once.
        await database_sync_to_async(submit)(fifth, survey)
        event = await receive(comm)
        assert event == {
            "type": "results.changed",
            "survey": str(survey.pk),
            "version": event["version"],
            "suppressed": False,
        }
        assert event["version"] != hello["version"]
        # No change in the released document: no second notification.
        assert await database_sync_to_async(notify.results_may_have_changed)(survey.pk) is False
        assert await comm.receive_nothing(timeout=0.2)
        await comm.disconnect()

    run(scenario)


def test_no_notifications_while_results_are_suppressed(results_env):
    survey = results_env.survey
    results_env.crowd(1)
    notify.results_may_have_changed(survey.pk)  # the version subscribers already know
    later = [results_env.make_user() for _ in range(3)]

    async def scenario():
        comm = communicator(survey.pk, headers())
        await comm.connect()
        hello = await receive(comm)
        versions = {hello["version"]}
        for user in later:  # respondents 2, 3, 4: the released document does not change
            await database_sync_to_async(submit)(user, survey)
            await database_sync_to_async(notify.results_may_have_changed)(survey.pk)
            versions.add(await database_sync_to_async(notify.current_version)(survey))
        assert len(versions) == 1
        assert await comm.receive_nothing(timeout=0.2)
        await comm.disconnect()

    run(scenario)


def test_viewers_without_results_access_get_no_results_events(results_env):
    survey = full_survey(
        results_env.org,
        results_env.creator,
        title="After close",
        results_timing=ResultsTiming.AFTER_CLOSING,
        results_audience=ResultsAudience.EVERYONE,
    )
    for _ in range(5):
        submit(results_env.make_user(), survey)

    creator = headers(results_env.creator)

    async def scenario():
        public = communicator(survey.pk, headers())
        oversight = communicator(survey.pk, creator)
        await public.connect()
        await oversight.connect()
        assert (await receive(public))["results_available"] is False
        assert (await receive(oversight))["results_available"] is True
        layer = get_channel_layer()
        await layer.group_send(
            notify.group_name(survey.pk), {"type": "results.changed", "version": "x"}
        )
        assert (await receive(oversight))["type"] == "results.changed"
        assert await public.receive_nothing(timeout=0.2)
        # Closing opens results to everyone: a survey.changed event says so.
        await database_sync_to_async(survey_services.close)(
            actor=results_env.creator, survey_id=survey.pk
        )
        await layer.group_send(notify.group_name(survey.pk), {"type": "survey.changed"})
        changed = await receive(public)
        assert changed["type"] == "survey.changed" and changed["status"] == "CLOSED"
        assert changed["results_available"] is True
        await public.disconnect()
        await oversight.disconnect()

    run(scenario)


def test_access_is_rechecked_and_lost_access_disconnects(results_env):
    survey = results_env.survey
    member = headers(results_env.make_user())

    async def scenario():
        comm = communicator(survey.pk, member)
        await comm.connect()
        await receive(comm)
        await database_sync_to_async(Survey.objects.filter(pk=survey.pk).update)(
            discoverability=Discoverability.ELIGIBLE_ONLY, open_to_students=False
        )
        await get_channel_layer().group_send(
            notify.group_name(survey.pk), {"type": "survey.changed"}
        )
        closed = await comm.receive_output(timeout=1)
        assert closed == {"type": "websocket.close", "code": 4403}

    run(scenario)


def test_logout_ends_the_subscription(results_env):
    member = results_env.make_user()
    c = Client()
    c.force_login(member)
    cookie = c.cookies[settings.SESSION_COOKIE_NAME].value
    hdrs = [
        (b"origin", ORIGIN.encode()),
        (b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie}".encode()),
    ]

    async def scenario():
        comm = communicator(results_env.survey.pk, hdrs)
        await comm.connect()
        await receive(comm)
        from django.contrib.sessions.models import Session

        await database_sync_to_async(Session.objects.filter(session_key=cookie).delete)()
        await comm.send_to(text_data=json.dumps({"type": "sync"}))
        assert await comm.receive_output(timeout=1) == {"type": "websocket.close", "code": 4401}

    run(scenario)


def test_removal_disconnects_public_viewers(results_env):
    survey = results_env.survey

    async def scenario():
        comm = communicator(survey.pk, headers())
        await comm.connect()
        await receive(comm)
        await database_sync_to_async(survey_services.remove)(
            actor=results_env.admin, survey_id=survey.pk, reason_category="SPAM", note="x"
        )
        await get_channel_layer().group_send(
            notify.group_name(survey.pk), {"type": "survey.changed"}
        )
        assert (await comm.receive_output(timeout=1))["code"] == 4403

    run(scenario)


@pytest.mark.parametrize(
    "frame", ["x" * 600, "not json", json.dumps({"type": "subscribe"}), json.dumps([1])]
)
def test_bad_client_frames_close_the_socket(results_env, frame):
    async def scenario():
        comm = communicator(results_env.survey.pk, headers())
        await comm.connect()
        await receive(comm)
        await comm.send_to(text_data=frame)
        assert (await comm.receive_output(timeout=1))["code"] == 4400

    run(scenario)


def test_sync_returns_current_state(results_env):
    async def scenario():
        comm = communicator(results_env.survey.pk, headers())
        await comm.connect()
        hello = await receive(comm)
        await comm.send_to(text_data=json.dumps({"type": "sync"}))
        assert await receive(comm) == hello
        await comm.disconnect()

    run(scenario)


def test_notifications_are_coalesced(results_env, settings):
    settings.UNIVOX_RESULTS = {"MIN_RESPONDENTS": 5, "NOTIFY_COALESCE_SECONDS": 1.5}

    async def scenario():
        comm = communicator(results_env.survey.pk, headers())
        await comm.connect()
        await receive(comm)
        layer = get_channel_layer()
        for _ in range(5):
            await layer.group_send(
                notify.group_name(results_env.survey.pk),
                {"type": "results.changed", "version": "v"},
            )
        assert (await receive(comm, timeout=6))["type"] == "results.changed"
        assert await comm.receive_nothing(timeout=1.8)
        await comm.disconnect()

    run(scenario)


def test_group_names_are_safe():
    import uuid

    name = notify.group_name(uuid.UUID("12345678-1234-5678-1234-567812345678"))
    assert name == "univox.survey.12345678123456781234567812345678" and len(name) < 100


# --- Wiring: writes schedule notifications after commit -------------------------------------


def test_submission_revision_withdrawal_and_lifecycle_schedule_notifications(
    results_env, django_capture_on_commit_callbacks
):
    survey = results_env.survey
    Survey.objects.filter(pk=survey.pk).update(allow_response_revision=True)
    member = results_env.make_user()
    with (
        mock.patch("apps.realtime.notify.results_may_have_changed") as changed,
        django_capture_on_commit_callbacks(execute=True),
    ):
        submit(member, survey)
        response_services.revise(user=member, survey_id=survey.pk, payload=answers(survey))
        response_services.withdraw(user=member, survey_id=survey.pk)
    assert changed.call_count == 3
    with (
        mock.patch("apps.realtime.receivers.survey_changed") as lifecycle,
        mock.patch("apps.realtime.receivers.results_may_have_changed"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        survey_services.close(actor=results_env.creator, survey_id=survey.pk)
    lifecycle.assert_called_once_with(survey.pk)


def test_nothing_is_sent_when_the_transaction_rolls_back(
    results_env, django_capture_on_commit_callbacks
):
    with (
        mock.patch("apps.realtime.notify.results_may_have_changed") as changed,
        django_capture_on_commit_callbacks(execute=True),
        pytest.raises(AnswersInvalid),
    ):
        submit(results_env.make_user(), results_env.survey, payload={"answers": []})
    changed.assert_not_called()


# --- Redis failures --------------------------------------------------------------------------


def test_channel_layer_outage_never_breaks_the_caller(results_env, caplog):
    class Broken:
        async def group_send(self, *args, **kwargs):
            raise ConnectionError("redis down")

    with mock.patch("apps.realtime.notify.get_channel_layer", return_value=Broken()):
        assert notify.survey_changed(results_env.survey.pk) is False
        assert notify.results_may_have_changed(results_env.survey.pk) is False
    assert "not delivered (ConnectionError)" in caplog.text
    assert "redis down" not in caplog.text


def test_subscription_fails_cleanly_when_the_layer_is_down(results_env):
    async def scenario():
        comm = communicator(results_env.survey.pk, headers())
        with mock.patch(
            "channels.layers.InMemoryChannelLayer.group_add", side_effect=ConnectionError("down")
        ):
            connected, code = await comm.connect()
        assert not connected and code == 1011

    run(scenario)


def test_throttle_cache_falls_back_to_process_memory(caplog):
    from apps.common.resilient_cache import ResilientCache

    class Down:
        def __getattr__(self, name):
            def fail(*a, **k):
                raise ConnectionError("down")

            return fail

    cache = ResilientCache()
    with mock.patch("apps.common.resilient_cache.caches", {"default": Down()}):
        assert cache.add("k", 1, 60) is True
        assert cache.get("k") == 1
        cache.set("k", 2, 60)
        assert cache.get("k") == 2
        cache.delete("k")
        assert cache.get("k") is None
    assert "falls back to per-process memory" in caplog.text


def test_login_throttle_still_works_without_redis(api_client, make_user, monkeypatch):
    from apps.accounts.throttles import LoginEmailThrottle

    rates = {**LoginEmailThrottle.THROTTLE_RATES, "login_email": "2/hour"}
    monkeypatch.setattr(LoginEmailThrottle, "THROTTLE_RATES", rates)

    class Down:
        def __getattr__(self, name):
            def fail(*a, **k):
                raise ConnectionError("down")

            return fail

    user = make_user()
    with mock.patch("apps.common.resilient_cache.caches", {"default": Down()}):
        codes = [
            api_client.post(
                "/api/v1/auth/login", {"email": user.email, "password": "wrong"}, format="json"
            ).status_code
            for _ in range(3)
        ]
    assert codes == [401, 401, 429]


def test_readiness_reports_redis_without_failing(api_client, settings):
    settings.REDIS_URL = ""
    assert api_client.get("/api/v1/health/ready").json()["redis"] == "not_configured"
    settings.REDIS_URL = "redis://redis:6379/0"
    with mock.patch("django.core.cache.cache.set", side_effect=ConnectionError):
        response = api_client.get("/api/v1/health/ready")
    assert response.status_code == 200 and response.json()["redis"] == "down"
    from apps.common.resilient_cache import redis_breaker

    redis_breaker.reset()  # the retry time passed
    assert api_client.get("/api/v1/health/ready").json()["redis"] == "up"  # locmem in tests


def test_deploy_check_reports_missing_redis(settings):
    from apps.realtime.checks import shared_redis_configured

    settings.REDIS_URL = ""
    assert [m.id for m in shared_redis_configured()] == ["univox.I002"]
    settings.REDIS_URL = "redis://x"
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels_redis.core.RedisChannelLayer"}}
    assert shared_redis_configured() == []


def test_channel_layer_read_timeout_outlasts_the_blocking_pop():
    """Regression (found in the live walkthrough): a read timeout below channels_redis's
    blocking pop disconnects idle subscribers."""
    import importlib
    import os

    from channels_redis.core import RedisChannelLayer

    original = os.environ.get("REDIS_URL")
    os.environ["REDIS_URL"] = "redis://redis:6379/0"
    try:
        import config.settings.base as base

        reloaded = importlib.reload(base)
        host = reloaded.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"][0]
        assert host["socket_timeout"] > RedisChannelLayer.brpop_timeout
        assert host["socket_connect_timeout"] <= 2
    finally:
        if original is None:
            os.environ.pop("REDIS_URL", None)
        else:
            os.environ["REDIS_URL"] = original
        importlib.reload(base)


def test_lifecycle_events_are_never_coalesced_away(results_env, settings):
    """Regression (live walkthrough): a closure sends survey.changed then results.changed;
    the lifecycle event must reach the client even inside a coalescing window."""
    settings.UNIVOX_RESULTS = {"MIN_RESPONDENTS": 5, "NOTIFY_COALESCE_SECONDS": 0.5}

    async def scenario():
        comm = communicator(results_env.survey.pk, headers())
        await comm.connect()
        await receive(comm)
        layer = get_channel_layer()
        group = notify.group_name(results_env.survey.pk)
        await layer.group_send(group, {"type": "results.changed", "version": "a"})
        await layer.group_send(group, {"type": "survey.changed"})
        await layer.group_send(group, {"type": "results.changed", "version": "b"})
        first = await receive(comm, timeout=2)
        assert first["type"] == "survey.changed"
        second = await receive(comm, timeout=2)
        assert second["type"] == "results.changed"
        assert await comm.receive_nothing(timeout=0.7)
        await comm.disconnect()

    run(scenario)


def test_open_breaker_skips_redis_until_the_retry_time(caplog, settings):
    """Regression (live walkthrough): without a breaker every request waited on Redis
    connection and DNS timeouts during an outage."""
    from apps.common.resilient_cache import ResilientCache, redis_breaker

    calls = []

    class Down:
        def __getattr__(self, name):
            def fail(*a, **k):
                calls.append(name)
                raise ConnectionError("down")

            return fail

    cache = ResilientCache()
    with mock.patch("apps.common.resilient_cache.caches", {"default": Down()}):
        for _ in range(5):
            cache.get("k")
        assert calls == ["get"]  # one attempt, then the breaker is open
        assert redis_breaker.is_open()
        assert notify.survey_changed("12345678-1234-5678-1234-567812345678") is False
        redis_breaker._open_until = 0.0  # the retry time passed
        cache.get("k")
        assert calls == ["get", "get"]  # retried once the breaker closed
    assert caplog.text.count("falls back to per-process memory") == 1  # rate-limited log


def test_readiness_answers_at_once_while_the_breaker_is_open(api_client, settings):
    from apps.common.resilient_cache import redis_breaker

    settings.REDIS_URL = "redis://redis:6379/0"
    redis_breaker.trip(ConnectionError(), "test")
    with mock.patch("django.core.cache.cache.set") as cache_set:
        assert api_client.get("/api/v1/health/ready").json()["redis"] == "down"
    cache_set.assert_not_called()


def test_five_to_four_sends_a_suppressed_invalidation_without_counts(results_env):
    survey = results_env.survey
    people = results_env.crowd(5)
    notify.results_may_have_changed(survey.pk)  # the version subscribers already know
    viewer = headers(results_env.make_user())

    async def scenario():
        comm = communicator(survey.pk, viewer)
        await comm.connect()
        hello = await receive(comm)
        assert hello["suppressed"] is False
        await database_sync_to_async(response_services.withdraw)(
            user=people[0], survey_id=survey.pk
        )
        event = await receive(comm)
        assert event["type"] == "results.changed" and event["suppressed"] is True
        assert set(event) == {"type", "survey", "version", "suppressed"}
        assert not any(isinstance(v, int) and not isinstance(v, bool) for v in event.values())
        await comm.disconnect()

    run(scenario)
