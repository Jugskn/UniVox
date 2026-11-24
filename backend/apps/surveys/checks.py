"""Deploy-time checks (Phase 7): production must not keep covers, or reach the database,
in an unsafe way. Warnings, so the CI deploy check (``--fail-level WARNING``) fails."""

from django.conf import settings
from django.core.checks import Tags, Warning, register

LOCAL_BACKENDS = {"django.core.files.storage.FileSystemStorage"}


@register(Tags.security, deploy=True)
def cover_storage_is_not_local(app_configs=None, **kwargs):
    backend = settings.STORAGES.get("covers", {}).get("BACKEND", "")
    if backend in LOCAL_BACKENDS:
        return [
            Warning(
                "Survey cover images use local file storage.",
                hint="Set UNIVOX_COVER_STORAGE_BACKEND=apps.surveys.db_storage.DatabaseStorage "
                "(or an object store); Render's filesystem is ephemeral (D-023, D-042).",
                id="univox.W001",
            )
        ]
    return []


@register(Tags.security, deploy=True)
def database_uses_tls(app_configs=None, **kwargs):
    db = settings.DATABASES["default"]
    host = db.get("HOST", "")
    sslmode = db.get("OPTIONS", {}).get("sslmode", "prefer")
    private = host in ("", "localhost", "127.0.0.1", "db") or settings.UNIVOX_DB_PRIVATE_NETWORK
    if not private and sslmode not in ("require", "verify-ca", "verify-full"):
        return [
            Warning(
                "The database connection is not forced to use TLS.",
                hint="Add ?sslmode=require to DATABASE_URL (Neon requires it).",
                id="univox.W003",
            )
        ]
    return []
