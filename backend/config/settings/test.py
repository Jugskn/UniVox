"""Automated tests. Fast password hashing and an in-memory mail outbox."""

from .base import *  # noqa: F403
from .base import REST_FRAMEWORK

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
ALLOWED_HOSTS = ["testserver", "localhost"]
# Generous limits so ordinary tests are not throttled; throttle tests override them.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {
        key: "10000/hour" for key in REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    },
}
