#!/bin/sh
# Production entrypoint (Render free plan: no pre-deploy command, so migrate here).
# Migrations are additive and idempotent; a failure stops the container instead of serving
# a mismatched schema. Set UNIVOX_SKIP_MIGRATE=1 to skip (e.g. a second instance).
set -eu
if [ "${UNIVOX_SKIP_MIGRATE:-0}" != "1" ]; then
  python manage.py migrate --noinput
fi
exec daphne --bind 0.0.0.0 --port "${PORT:-8000}" --access-log - config.asgi:application
