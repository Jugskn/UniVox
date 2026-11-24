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
exec python manage.py check --deploy --fail-level WARNING
