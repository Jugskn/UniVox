#!/bin/sh
# Production entrypoint (Render free plan: no pre-deploy command, so migrations run here).
#
# Render Free starts a fresh container from the same image on every wake from sleep, so this
# runs on every cold start, not only after a deploy (D-053). `migrate --check` reads the
# migration table (one query, no post_migrate signals) and exits non-zero when something is
# unapplied. Only then, or when the check itself cannot run, the full `migrate` runs, exactly
# as before. A deploy that adds migrations therefore still applies them before serving.
#
# Neon may itself be waking (scale to zero): a failed attempt is retried a few times with a
# short pause instead of exiting at once. If migrations still fail, the container stops
# instead of serving a mismatched schema (Render keeps the previous release on a deploy).
# Set UNIVOX_SKIP_MIGRATE=1 to skip (e.g. a second instance).
set -eu
if [ "${UNIVOX_SKIP_MIGRATE:-0}" != "1" ]; then
  attempt=1
  until python manage.py migrate --check --noinput >/dev/null 2>&1 \
      || python manage.py migrate --noinput; do
    if [ "$attempt" -ge 4 ]; then
      echo "start.sh: migrations failed after $attempt attempts; not starting" >&2
      exit 1
    fi
    echo "start.sh: database not ready (attempt $attempt); retrying in $((attempt * 5)) s" >&2
    sleep $((attempt * 5))
    attempt=$((attempt + 1))
  done
fi
exec daphne --bind 0.0.0.0 --port "${PORT:-8000}" --access-log - config.asgi:application
