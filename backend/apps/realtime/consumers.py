"""WebSocket endpoint for live results notifications (M3.11, D-022).

    ws(s)://<host>/ws/v1/surveys/<survey id>/results/

Protocol (JSON text frames, server to client):

- ``{"type": "subscribed", "survey", "status", "results_available", "version"}`` right
  after the handshake, and again in reply to ``{"type": "sync"}``. Clients compare
  ``version`` with the one they last fetched and refetch over REST if it differs, which is
  how they resynchronize after a reconnect.
- ``{"type": "results.changed", "survey", "version", "suppressed"}`` when the released
  results changed. Sent only to viewers who may see results at that moment. When
  ``suppressed`` is true (fewer than five respondents, e.g. after a withdrawal), clients
  must discard any figures they show; the message never says how many responded.
- ``{"type": "survey.changed", "survey", "status", "results_available", "version"}`` after
  a lifecycle change. Sent immediately, never coalesced away.
- ``{"type": "pong"}`` in reply to ``{"type": "ping"}``.

Security:

- The handshake must come from an allowed Origin (``UNIVOX_WEBSOCKET_ALLOWED_ORIGINS``;
  see ``apps.realtime.security``). The session cookie authenticates (D-021).
- A viewer may subscribe only to a survey they could open over REST: discoverable to
  them, or one their organization runs, or any survey for administrators. Otherwise the
  handshake is refused, the same for "missing" and "hidden", so ids cannot be probed.
- Authorization is re-checked against the database for every event: the session must
  still be valid (logout, password change and expiry end it), and membership, creator
  assignments, accreditation and survey visibility are read fresh. A viewer who lost
  access is disconnected (close code 4403); results events are dropped for viewers who may
  see the survey but not its results yet.
- Payloads never contain counts, answers or identities. Client frames are limited to
  512 bytes; anything else closes the socket (4400). ``results.changed`` notices are
  coalesced per connection (``NOTIFY_COALESCE_SECONDS``).

Close codes: 4400 bad client frame, 4401 session ended, 4403 access lost, 1011 the channel
layer (Redis) is unavailable; clients should reconnect with backoff and refetch.
"""

from __future__ import annotations

import asyncio
import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from .notify import group_name

logger = logging.getLogger("univox.realtime")
MAX_CLIENT_FRAME = 512


def _session_user(user_id, session_key):
    """The account behind a still-valid session, or an anonymous user."""
    from importlib import import_module

    from django.contrib.auth import HASH_SESSION_KEY, SESSION_KEY, get_user_model
    from django.contrib.auth.models import AnonymousUser
    from django.utils.crypto import constant_time_compare

    if not user_id or not session_key:
        return AnonymousUser()
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key)
    data = store.load()
    if str(data.get(SESSION_KEY, "")) != str(user_id):
        return AnonymousUser()
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    if user is None or not constant_time_compare(
        data.get(HASH_SESSION_KEY, ""), user.get_session_auth_hash()
    ):
        return AnonymousUser()
    return user


def _state(user_id, session_key, survey_id) -> dict | None:
    """What this viewer may know about the survey right now; None when nothing."""
    from apps.responses.results import results_for
    from apps.responses.services import can_oversee
    from apps.surveys.access import can_discover
    from apps.surveys.models import PUBLISHED_STATUSES, Survey

    from .notify import current_version

    user = _session_user(user_id, session_key)
    survey = Survey.objects.filter(pk=survey_id).first()
    if survey is None:
        return None
    visible = can_oversee(user, survey) or (
        survey.status in PUBLISHED_STATUSES and can_discover(user, survey)
    )
    if not visible:
        return None
    view = results_for(user, survey)
    return {
        "authenticated": bool(user.is_authenticated),
        "status": survey.effective_status(),
        "results_available": view.decision.visible,
        "version": current_version(survey) if view.decision.visible else None,
        # True below the threshold: clients must clear figures they display. No count.
        "suppressed": view.document["suppressed"] if view.decision.visible else None,
    }


class SurveyResultsConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.survey_id = str(self.scope["url_route"]["kwargs"]["survey_id"])
        user = self.scope.get("user")
        session = self.scope.get("session")
        self.user_id = str(user.pk) if user is not None and user.is_authenticated else None
        self.session_key = getattr(session, "session_key", None) if self.user_id else None
        self.group = group_name(self.survey_id)
        self._pending = None
        self._flush_task = None
        self._joined = False

        state = await self._current_state()
        if state is None:
            await self.close()  # before accept: the handshake is refused (HTTP 403)
            return
        try:
            await self.channel_layer.group_add(self.group, self.channel_name)
        except Exception as exc:
            logger.warning("WebSocket subscription failed (%s).", type(exc).__name__)
            await self.close(code=1011)
            return
        self._joined = True
        await self.accept()
        await self._send({"type": "subscribed", **self._public(state)})

    async def disconnect(self, code):
        if self._flush_task is not None:
            self._flush_task.cancel()
        if self._joined:
            try:
                await self.channel_layer.group_discard(self.group, self.channel_name)
            except Exception as exc:  # Redis down: the group entry expires on its own
                logger.info("WebSocket unsubscribe skipped (%s).", type(exc).__name__)

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data is not None or text_data is None or len(text_data) > MAX_CLIENT_FRAME:
            await self.close(code=4400)
            return
        try:
            message = json.loads(text_data)
        except ValueError:
            await self.close(code=4400)
            return
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ping":
            await self._send({"type": "pong"})
        elif kind == "sync":
            state = await self._authorized_state()
            if state is not None:
                await self._send({"type": "subscribed", **self._public(state)})
        else:
            await self.close(code=4400)

    # --- group events -------------------------------------------------------------------

    async def results_changed(self, event):
        state = await self._authorized_state()
        if state is not None and state["results_available"]:
            await self._deliver(
                {
                    "type": "results.changed",
                    "survey": self.survey_id,
                    "version": state["version"],
                    "suppressed": state["suppressed"],
                }
            )

    async def survey_changed(self, event):
        state = await self._authorized_state()
        if state is not None:
            # Lifecycle events are rare and carry the current version: send at once, and
            # drop a pending results notice they supersede (never the other way round).
            self._pending = None
            await self._send({"type": "survey.changed", **self._public(state)})

    # --- helpers --------------------------------------------------------------------------

    async def _current_state(self):
        return await database_sync_to_async(_state)(self.user_id, self.session_key, self.survey_id)

    async def _authorized_state(self):
        """Re-check access; disconnect a viewer whose session or access ended."""
        state = await self._current_state()
        if state is None:
            await self.close(code=4403)
            return None
        if self.user_id and not state["authenticated"]:
            await self.close(code=4401)
            return None
        return state

    def _public(self, state: dict) -> dict:
        return {
            "survey": self.survey_id,
            "status": state["status"],
            "results_available": state["results_available"],
            "version": state["version"],
            "suppressed": state["suppressed"],
        }

    async def _send(self, message: dict):
        await self.send(text_data=json.dumps(message, separators=(",", ":")))

    async def _deliver(self, message: dict):
        window = float(settings.UNIVOX_RESULTS.get("NOTIFY_COALESCE_SECONDS", 0))
        if window <= 0:
            await self._send(message)
            return
        self._pending = message  # the newest message wins
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.ensure_future(self._flush(window))

    async def _flush(self, window: float):
        await asyncio.sleep(window)
        message, self._pending = self._pending, None
        if message is not None:
            await self._send(message)
