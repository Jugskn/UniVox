"""Deploy-time check: without Redis, the channel layer and the throttle cache are per
process (D-022). Production runs behind a proxy with restarts, so this is a Warning; the
CI deploy check (``--fail-level WARNING``) therefore fails when it is missing."""

from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def shared_redis_configured(app_configs=None, **kwargs):
    layer = settings.CHANNEL_LAYERS.get("default", {}).get("BACKEND", "")
    if not settings.REDIS_URL or layer.endswith("InMemoryChannelLayer"):
        return [
            Warning(
                "Redis is not configured: WebSocket notifications and throttle counters are "
                "per process.",
                hint="Set REDIS_URL (redis:// on a private network, rediss:// otherwise).",
                id="univox.W002",
            )
        ]
    return []
