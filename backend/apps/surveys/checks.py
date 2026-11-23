"""Deploy-time reminder: local cover storage is not production storage (CLAUDE.md, D-023).

Render's filesystem is ephemeral, so production must point STORAGES["covers"] at an object
store before launch (Phase 7). This is reported as Info, not a Warning, because the CI deploy
check fails on warnings and no provider has been chosen yet; Phase 7 raises it to an Error.
"""

from django.conf import settings
from django.core.checks import Info, Tags, register

LOCAL_BACKENDS = {"django.core.files.storage.FileSystemStorage"}


@register(Tags.security, deploy=True)
def cover_storage_is_not_local(app_configs=None, **kwargs):
    backend = settings.STORAGES.get("covers", {}).get("BACKEND", "")
    if backend in LOCAL_BACKENDS:
        return [
            Info(
                "Survey cover images use local file storage.",
                hint="Configure an object-storage backend for STORAGES['covers'] before "
                "production; Render's filesystem is ephemeral (D-023, Phase 7).",
                id="univox.I001",
            )
        ]
    return []
