"""Deploy-time reminder: without Redis, the channel layer and the throttle cache are per
process (D-022). Info, like univox.I001, because no production Redis is provisioned yet;
Phase 7 raises it to an Error."""

from django.conf import settings
from django.core.checks import Info, Tags, register


@register(Tags.security, deploy=True)
def shared_redis_configured(app_configs=None, **kwargs):
    layer = settings.CHANNEL_LAYERS.get("default", {}).get("BACKEND", "")
    if not settings.REDIS_URL or layer.endswith("InMemoryChannelLayer"):
        return [
            Info(
                "Redis is not configured: WebSocket notifications and throttle counters are "
                "per process.",
                hint="Set REDIS_URL (rediss:// with a password unless Redis is on a private "
                "network) before running more than one process (D-022, Phase 7).",
                id="univox.I002",
            )
        ]
    return []
