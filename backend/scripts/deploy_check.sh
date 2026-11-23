#!/bin/sh
# Django deploy checks against production settings with a throwaway random secret key.
# Used by CI; run it inside the api container (see docs/CI.md).
set -eu
DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export DJANGO_SECRET_KEY
exec python manage.py check --deploy --fail-level WARNING
