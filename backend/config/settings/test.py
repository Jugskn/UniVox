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
# Tests never need a real Redis: memory cache and channel layer. Redis failures are
# simulated in tests/test_realtime.py.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
UNIVOX_RESULTS = {
    "MIN_RESPONDENTS": 5,
    "NOTIFY_COALESCE_SECONDS": 0.0,
    "ENTITLEMENT_RETENTION_DAYS": 1461,  # the approved default (D-036)
}
# Tests must never reach an AI provider, even when the developer's .env holds real keys.
UNIVOX_GENES = {**UNIVOX_GENES, "GEMINI_API_KEY": "", "GROQ_API_KEY": ""}
