"""Production. HTTPS-only cookies, HSTS and explicit hosts. All secrets come from the host."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import (
    ALLOWED_HOSTS,
    SECRET_KEY,
    UNIVOX_OTP_HASH_KEY,
    UNIVOX_PARTICIPATION_GUARD_KEY,
    UNIVOX_RESPONDENT_KEY_SECRET,
    env,
    env_bool,
    env_int,
)

DEBUG = False

# Render provides its public host name; allowing it keeps the platform health probe working.
_render_host = env("RENDER_EXTERNAL_HOSTNAME")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be an explicit list in production.")


def _require_strong(name: str, value: str, min_length: int) -> None:
    weak_markers = ("insecure", "change-me", "ci-only", "dev-")
    if len(value) < min_length or any(marker in value for marker in weak_markers):
        raise ImproperlyConfigured(f"{name} must be a strong, unique production secret.")
    keys = [SECRET_KEY, UNIVOX_OTP_HASH_KEY, UNIVOX_PARTICIPATION_GUARD_KEY]
    keys.append(UNIVOX_RESPONDENT_KEY_SECRET)
    if len(set(keys)) != len(keys):
        raise ImproperlyConfigured("Production keys must all be different from each other.")


_require_strong("DJANGO_SECRET_KEY", SECRET_KEY, 50)
_require_strong("UNIVOX_OTP_HASH_KEY", UNIVOX_OTP_HASH_KEY, 32)
_require_strong("UNIVOX_PARTICIPATION_GUARD_KEY", UNIVOX_PARTICIPATION_GUARD_KEY, 32)
_require_strong("UNIVOX_RESPONDENT_KEY_SECRET", UNIVOX_RESPONDENT_KEY_SECRET, 32)

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/"]
SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Preload is effectively irreversible and the production domain is not final (Phase 7).
# Revisit before submitting the domain to the HSTS preload list.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
