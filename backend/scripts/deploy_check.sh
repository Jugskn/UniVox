#!/bin/sh
# Django deploy checks against production settings with throwaway random keys.
# Used by CI; run it inside the api container (see docs/CI.md).
set -eu
gen() { python -c 'import secrets; print(secrets.token_urlsafe(64))'; }
DJANGO_SECRET_KEY="$(gen)"
UNIVOX_OTP_HASH_KEY="$(gen)"
UNIVOX_PARTICIPATION_GUARD_KEY="$(gen)"
UNIVOX_RESPONDENT_KEY_SECRET="$(gen)"
export DJANGO_SECRET_KEY UNIVOX_OTP_HASH_KEY UNIVOX_PARTICIPATION_GUARD_KEY UNIVOX_RESPONDENT_KEY_SECRET
# Production-shaped placeholders (the check never connects): TLS database, Redis, durable covers.
DATABASE_URL="postgres://u:p@db.example.invalid:5432/univox?sslmode=require"
REDIS_URL="rediss://:p@redis.example.invalid:6379/0"
UNIVOX_COVER_STORAGE_BACKEND="apps.surveys.db_storage.DatabaseStorage"
EMAIL_BACKEND="apps.common.mailjet_email.MailjetEmailBackend"
MAILJET_API_KEY="ci-placeholder-never-sent"
MAILJET_SECRET_KEY="ci-placeholder-never-sent"
UNIVOX_PROXY_SECRET="$(gen)"
UNIVOX_NUM_PROXIES=1
export DATABASE_URL REDIS_URL UNIVOX_COVER_STORAGE_BACKEND EMAIL_BACKEND MAILJET_API_KEY MAILJET_SECRET_KEY UNIVOX_PROXY_SECRET UNIVOX_NUM_PROXIES
exec python manage.py check --deploy --fail-level WARNING
