"""WebSocket handshake origin check (D-022).

Browsers send the page's Origin with every WebSocket handshake, and cookies (SameSite=Lax)
can still accompany it, so a foreign site could open a socket with the visitor's session
(cross-site WebSocket hijacking). Only the explicitly listed origins are accepted
(``UNIVOX_WEBSOCKET_ALLOWED_ORIGINS``, by default the CSRF trusted origins). A missing
Origin is refused too, and there is no wildcard.
"""

from channels.security.websocket import OriginValidator
from django.conf import settings


def allowed_origins() -> list[str]:
    return [o for o in settings.UNIVOX_WEBSOCKET_ALLOWED_ORIGINS if o and o != "*"]


class SettingsOriginValidator(OriginValidator):
    """Channels' validator, reading the allow-list from settings at every handshake."""

    def __init__(self, application):
        super().__init__(application, [])

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            self.allowed_origins = allowed_origins()
        return await super().__call__(scope, receive, send)


def origin_checked(application):
    return SettingsOriginValidator(application)
