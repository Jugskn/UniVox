"""Shared settings. Every environment-specific value is read from the environment.

Secure by default: DEBUG is off, hosts and origins are explicit allow-lists, and the API
refuses access unless a view grants it.
"""

from __future__ import annotations

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(f"Environment variable {name} is required.")
    return value or ""


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    # Daphne first: `runserver` then serves ASGI (HTTP and WebSockets, D-022).
    "daphne",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "corsheaders",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "channels",
    "apps.common",
    "apps.audit",
    "apps.memberships",
    "apps.accounts",
    "apps.organizations",
    "apps.privacy",
    "apps.surveys",
    "apps.responses",
    "apps.realtime",
    "apps.maintenance",
]

MIDDLEWARE = [
    "apps.common.middleware.RequestIdMiddleware",
    "apps.common.middleware.RequestSizeLimitMiddleware",
    "apps.common.middleware.TrustedProxyClientIPMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.common.middleware.LivenessProbeMiddleware",  # after CORS, before any host validation
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL", required=True),
        conn_max_age=env_int("DJANGO_DB_CONN_MAX_AGE", 60),
        conn_health_checks=True,
    )
}
# Bound a stalled connection attempt (libpq waits for the OS TCP limit otherwise, ~2 min on
# Linux). A timeout becomes a 503 `database_unavailable` that clients retry (D-053).
if DATABASES["default"].get("ENGINE", "").endswith("postgresql"):
    DATABASES["default"].setdefault("OPTIONS", {}).setdefault(
        "connect_timeout", env_int("DJANGO_DB_CONNECT_TIMEOUT", 15)
    )
# Set only when the database sits on a private network that terminates TLS elsewhere.
UNIVOX_DB_PRIVATE_NETWORK = env_bool("UNIVOX_DB_PRIVATE_NETWORK", False)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("email", "display_name")},
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- Media (D-023). Never served as a static directory: covers go through an
# access-checked API view. Development mounts docker-data/media at /app/var/media. ---
MEDIA_ROOT = Path(env("UNIVOX_MEDIA_ROOT", str(BASE_DIR / "var" / "media")))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    # The cover-image adapter. A cloud object store replaces this entry (backend + options)
    # without code changes; see docs/API.md "Cover images".
    "covers": {
        "BACKEND": env(
            "UNIVOX_COVER_STORAGE_BACKEND", "django.core.files.storage.FileSystemStorage"
        ),
        "OPTIONS": {
            "location": str(MEDIA_ROOT / "covers"),
            "base_url": None,
            "file_permissions_mode": 0o640,
            "directory_permissions_mode": 0o750,
        },
    },
}

# --- Redis (D-022): shared cache for throttling and the Channels layer. ---
# Without REDIS_URL (tests, a bare checkout) both fall back to per-process memory, which is
# correct only for a single process. Production must set REDIS_URL (rediss:// with a
# password when Redis is not on a private network); `check --deploy` reports univox.I002.
REDIS_URL = env("REDIS_URL")
_REDIS_SOCKET_TIMEOUT = float(env("UNIVOX_REDIS_SOCKET_TIMEOUT_SECONDS", "1.0"))
# After a Redis failure, skip Redis for this long (circuit breaker; see resilient_cache).
UNIVOX_REDIS_RETRY_SECONDS = env_int("UNIVOX_REDIS_RETRY_SECONDS", 30)
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            "KEY_PREFIX": "univox",
            "OPTIONS": {
                "socket_connect_timeout": _REDIS_SOCKET_TIMEOUT,
                "socket_timeout": _REDIS_SOCKET_TIMEOUT,
            },
        }
    }
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                # A short connect timeout drops notifications quickly when Redis is down.
                # The read timeout must stay above channels_redis's 5 s blocking pop
                # (BZPOPMIN), or idle subscribers are cut off.
                "hosts": [
                    {
                        "address": REDIS_URL,
                        "socket_connect_timeout": _REDIS_SOCKET_TIMEOUT,
                        "socket_timeout": 15,
                    }
                ],
                "prefix": "univox:asgi",
                "capacity": env_int("UNIVOX_CHANNEL_CAPACITY", 100),
                "expiry": 60,
            },
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

# --- Sessions and CSRF (D-021: session cookie + CSRF) ---
SESSION_COOKIE_NAME = "univox_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = env_int("UNIVOX_SESSION_AGE_SECONDS", 60 * 60 * 8)
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
CSRF_COOKIE_NAME = "csrftoken"
CSRF_COOKIE_HTTPONLY = False  # the SPA must read it to send X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# --- CORS: explicit allow-list only ---
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r"^/api/.*$"

# --- Security headers ---
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# --- Uploads ---
UNIVOX_MAX_REQUEST_BYTES = env_int("UNIVOX_MAX_REQUEST_BYTES", 2 * 1024 * 1024 + 64 * 1024)
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024

# --- Email (file-based mock in development; Mailjet HTTPS API in production, D-046) ---
# Render Free blocks outbound SMTP: production uses apps.common.mailjet_email.MailjetEmailBackend.
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.filebased.EmailBackend")
MAILJET_API_KEY = env("MAILJET_API_KEY")
MAILJET_SECRET_KEY = env("MAILJET_SECRET_KEY")
MAILJET_API_URL = env("MAILJET_API_URL", "https://api.mailjet.com/v3.1/send")
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 10)
EMAIL_FILE_PATH = env("EMAIL_FILE_PATH", str(BASE_DIR / "var" / "mail"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "UniVox <no-reply@univox.invalid>")

# --- Django REST Framework ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.common.authentication.CsrfEnforcedSessionAuthentication",
    ],
    # Deny by default: every view must state who may use it.
    "DEFAULT_PERMISSION_CLASSES": ["apps.common.permissions.DenyAll"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "auth_ip": env("UNIVOX_THROTTLE_AUTH_IP", "30/hour"),
        "login_ip": env("UNIVOX_THROTTLE_LOGIN_IP", "20/hour"),
        "login_email": env("UNIVOX_THROTTLE_LOGIN_EMAIL", "10/hour"),
        "otp_verify_ip": env("UNIVOX_THROTTLE_OTP_VERIFY_IP", "30/hour"),
        "admin_import": env("UNIVOX_THROTTLE_ADMIN_IMPORT", "30/hour"),
        # Phase 3: submissions, revisions and withdrawals per account and per IP.
        "responses_user": env("UNIVOX_THROTTLE_RESPONSES_USER", "60/hour"),
        "responses_ip": env("UNIVOX_THROTTLE_RESPONSES_IP", "300/hour"),
        "maintenance_trigger": env("UNIVOX_THROTTLE_MAINTENANCE_TRIGGER", "60/hour"),
        # GENES: every request by a creator account, including invalid ones (abuse bound).
        # Successful drafts and failed provider calls have their own limits (D-054).
        "genes_user": env("UNIVOX_THROTTLE_GENES_USER", "40/hour"),
        # D-050: accreditation request submissions (rolling hour).
        "accreditation_user": env("UNIVOX_THROTTLE_ACCREDITATION_USER", "5/hour"),
        "accreditation_ip": env("UNIVOX_THROTTLE_ACCREDITATION_IP", "30/hour"),
    },
    "NUM_PROXIES": env_int("UNIVOX_NUM_PROXIES", 0) or None,
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "UniVox API",
    "DESCRIPTION": (
        "UniVox: A Web-Based Campus Survey and Polling Platform. Phase 1 covers health, "
        "authentication, membership records, roles, audit, organizations and privacy. "
        "Phase 2 adds survey authoring, publication, lifecycle, discovery and eligibility. "
        "Phase 3 adds anonymous participation, privacy-preserving results (withheld below five "
        "respondents), text moderation and maintenance oversight. GENES drafts surveys through "
        "Google Gemini or Groq with automatic failover; a draft is never saved automatically. "
        "Live notifications use the WebSocket /ws/v1/surveys/{id}/results/ (see docs/API.md); "
        "it is not part of this schema."
    ),
    "VERSION": "1.0.0-phase3",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "MemberTypeEnum": "apps.memberships.models.MemberType",
        "MembershipStatusEnum": "apps.memberships.models.MembershipStatus",
        "AccreditationRequestStatusEnum": "apps.organizations.models.AccreditationRequestStatus",
        "OrganizationStatusEnum": "apps.organizations.models.OrganizationStatus",
        "RepresentativeRoleEnum": "apps.organizations.models.RepresentativeRole",
        "SurveyStatusEnum": "apps.surveys.models.SurveyStatus",
        "SurveyLanguageEnum": "apps.surveys.models.SurveyLanguage",
        "DiscoverabilityEnum": "apps.surveys.models.Discoverability",
        "ResultsTimingEnum": "apps.surveys.models.ResultsTiming",
        "ResultsAudienceEnum": "apps.surveys.models.ResultsAudience",
        "TextResponseVisibilityEnum": "apps.surveys.models.TextResponseVisibility",
        "QuestionTypeEnum": "apps.surveys.models.QuestionType",
        "RemovalCategoryEnum": "apps.surveys.models.RemovalCategory",
        "CloseKindEnum": "apps.surveys.models.CloseKind",
        "EligibilityStatusEnum": "apps.surveys.eligibility.EligibilityStatus",
        "ModerationStatusEnum": "apps.responses.models.ModerationStatus",
        "ParticipationStatusEnum": "apps.responses.models.ParticipationStatus",
        "RejectionReasonEnum": "apps.responses.models.RejectionReason",
        "MaintenanceTaskEnum": "apps.maintenance.models.MaintenanceTask",
        "MaintenanceRunStatusEnum": "apps.maintenance.models.RunStatus",
    },
}

# --- UniVox domain settings ---
UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN = env("UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN", "cmu.edu.ph")
UNIVOX_OTP_HASH_KEY = env("UNIVOX_OTP_HASH_KEY", required=True)
UNIVOX_PARTICIPATION_GUARD_KEY = env("UNIVOX_PARTICIPATION_GUARD_KEY", required=True)
# Phase 3 (D-012): a separate secret for the survey-specific respondent keys. The
# *_PREVIOUS values are read only during a key rotation (docs/DECISIONS.md).
UNIVOX_RESPONDENT_KEY_SECRET = env("UNIVOX_RESPONDENT_KEY_SECRET", required=True)
UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS = env("UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS")
UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS = env("UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS")
UNIVOX_OTP = {
    "LENGTH": 6,
    "TTL_SECONDS": env_int("UNIVOX_OTP_TTL_SECONDS", 10 * 60),
    "MAX_ATTEMPTS": env_int("UNIVOX_OTP_MAX_ATTEMPTS", 5),
    "RESEND_COOLDOWN_SECONDS": env_int("UNIVOX_OTP_RESEND_COOLDOWN_SECONDS", 60),
    "MAX_SENDS_PER_HOUR": env_int("UNIVOX_OTP_MAX_SENDS_PER_HOUR", 5),
    "TICKET_TTL_SECONDS": env_int("UNIVOX_OTP_TICKET_TTL_SECONDS", 15 * 60),
}
# D-013 retention defaults (provisional academic MVP policy, not official CMU policy).
UNIVOX_RETENTION = {
    "AUDIT_EVENTS_DAYS": env_int("UNIVOX_RETENTION_AUDIT_EVENTS_DAYS", 365),
    "UNVERIFIED_ACCOUNTS_DAYS": env_int("UNIVOX_RETENTION_UNVERIFIED_ACCOUNTS_DAYS", 7),
    "EXPIRED_OTP_HOURS": env_int("UNIVOX_RETENTION_EXPIRED_OTP_HOURS", 24),
    # Survey-dependent rules; enforced from Phase 2/3 onward.
    "PARTICIPATION_RECORDS_DAYS_AFTER_CLOSE": 30,
    "RAW_TEXT_RESPONSES_DAYS_AFTER_CLOSE": 30,
    "REPORTER_IDENTITY_DAYS_AFTER_RESOLUTION": 90,
    "INACTIVE_DRAFTS_DAYS": 365,
    "CLOSED_SURVEY_ARCHIVE_YEARS": 4,
}
# Survey authoring limits and cover-image rules (Phase 2 defaults, docs/DECISIONS.md).
UNIVOX_SURVEY = {
    "MAX_QUESTIONS": env_int("UNIVOX_SURVEY_MAX_QUESTIONS", 50),
    "MIN_OPTIONS": 2,
    "MAX_OPTIONS": env_int("UNIVOX_SURVEY_MAX_OPTIONS", 20),
}
# Phase 5 GENES: free tiers only (Google Gemini and GroqCloud, D-040/D-057). Keys are read
# from the backend environment and are never serialised, logged or returned (see
# apps/surveys/genes/).
UNIVOX_GENES = {
    # Priority for automatic failover; a provider without a key is skipped.
    "PROVIDER_ORDER": env("UNIVOX_GENES_PROVIDER_ORDER", "") or "gemini,groq",
    "GEMINI_API_KEY": env("GEMINI_API_KEY", ""),
    "GEMINI_MODEL": env("GEMINI_MODEL", "") or "gemini-3.5-flash-lite",
    "GROQ_API_KEY": env("GROQ_API_KEY", ""),
    "GROQ_MODEL": env("GROQ_MODEL", "") or "openai/gpt-oss-20b",
    "MAX_PROMPT_CHARS": env_int("UNIVOX_GENES_MAX_PROMPT_CHARS", 1500),
    "MAX_QUESTIONS": env_int("UNIVOX_GENES_MAX_QUESTIONS", 25),
    "MAX_OUTPUT_TOKENS": env_int("UNIVOX_GENES_MAX_OUTPUT_TOKENS", 6000),
    # Total for one generation, and the most one provider may take while another waits.
    "TIMEOUT_SECONDS": env_int("UNIVOX_GENES_TIMEOUT_SECONDS", 60),
    "PROVIDER_TIMEOUT_SECONDS": env_int("UNIVOX_GENES_PROVIDER_TIMEOUT_SECONDS", 35),
    # This many outage-like failures in a row pause that provider for the cooldown.
    "OUTAGE_THRESHOLD": env_int("UNIVOX_GENES_OUTAGE_THRESHOLD", 3),
    "OUTAGE_COOLDOWN_SECONDS": env_int("UNIVOX_GENES_OUTAGE_COOLDOWN_SECONDS", 60),
    # "" = model default (minimal on gemini-3.5-flash-lite). Else minimal/low/medium/high.
    "THINKING_LEVEL": env("UNIVOX_GENES_THINKING_LEVEL", ""),
    "MAX_RETRIES": env_int("UNIVOX_GENES_MAX_RETRIES", 1),
    # D-054, per creator account: usable drafts per hour, and provider calls that cost
    # quota without producing a draft (invalid output, timeout, provider fault).
    "SUCCESS_PER_HOUR": env_int("UNIVOX_GENES_SUCCESS_PER_HOUR", 10),
    "FAILURES_PER_WINDOW": env_int("UNIVOX_GENES_FAILURES_PER_WINDOW", 5),
    "FAILURE_WINDOW_SECONDS": env_int("UNIVOX_GENES_FAILURE_WINDOW_SECONDS", 600),
}
UNIVOX_COVER = {
    # Must stay below UNIVOX_MAX_REQUEST_BYTES (multipart overhead included).
    "MAX_BYTES": env_int("UNIVOX_COVER_MAX_BYTES", 1536 * 1024),
    "MIN_WIDTH": 320,
    "MIN_HEIGHT": 180,
    "MAX_WIDTH": 4096,
    "MAX_HEIGHT": 4096,
}
# Results and push updates (Phase 3).
UNIVOX_RESULTS = {
    # D-029: at least five distinct valid respondents. Settings may raise it, never lower it.
    "MIN_RESPONDENTS": max(5, env_int("UNIVOX_RESULTS_MIN_RESPONDENTS", 5)),
    # Each WebSocket connection sends at most one notification per window (trailing edge).
    "NOTIFY_COALESCE_SECONDS": float(env("UNIVOX_RESULTS_NOTIFY_COALESCE_SECONDS", "2.0")),
    # D-036 (approved 2026-11-24): AFTER_PARTICIPATION results entitlements are kept until
    # the end of the four-year closed-survey archive, measured from closure. 1461 days is
    # never shorter than four calendar years, and every expiry is capped at the survey's
    # archive end, so the effective expiry is exactly closure + 4 years. 0 = disabled.
    "ENTITLEMENT_RETENTION_DAYS": env_int("UNIVOX_RESULTS_ENTITLEMENT_RETENTION_DAYS", 1461),
}
# Browser origins allowed to open WebSockets. Defaults to the CSRF trusted origins. There
# is no wildcard: a missing or unlisted Origin is refused.
UNIVOX_WEBSOCKET_ALLOWED_ORIGINS = env_list(
    "UNIVOX_WEBSOCKET_ALLOWED_ORIGINS", ",".join(CSRF_TRUSTED_ORIGINS)
)
# D-030 scheduled maintenance: lifecycle on every run, retention at most this often.
UNIVOX_MAINTENANCE = {
    "RETENTION_INTERVAL_SECONDS": env_int("UNIVOX_MAINTENANCE_RETENTION_INTERVAL_SECONDS", 86400),
}
# Phase 7: bearer token for POST /api/v1/maintenance/run/ (empty = endpoint disabled).
UNIVOX_MAINTENANCE_TOKEN = env("UNIVOX_MAINTENANCE_TOKEN")
# Shared with the Pages proxy; lets it (only) name the client IP. Empty = middleware inactive.
UNIVOX_PROXY_SECRET = env("UNIVOX_PROXY_SECRET")
UNIVOX_CSV_IMPORT = {
    "MAX_BYTES": env_int("UNIVOX_CSV_IMPORT_MAX_BYTES", 1024 * 1024),
    "MAX_ROWS": env_int("UNIVOX_CSV_IMPORT_MAX_ROWS", 5000),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", "INFO")},
}
