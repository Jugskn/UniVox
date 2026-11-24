# syntax=docker/dockerfile:1
# UniVox backend image. Targets: dev (tests, lint, audit tools) and prod (runtime only).
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN groupadd --system app && useradd --system --gid app --home /app app \
    && mkdir -p /app/var/mail /app/var/media && chown -R app:app /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --require-hashes -r /tmp/requirements.txt

FROM base AS dev
COPY requirements-dev.txt /tmp/requirements-dev.txt
RUN pip install --require-hashes -r /tmp/requirements-dev.txt
COPY --chown=app:app . /app
USER app
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

FROM base AS prod
ENV DJANGO_SETTINGS_MODULE=config.settings.prod
COPY --chown=app:app . /app
USER app
EXPOSE 8000
# Daphne serves HTTP and WebSockets (D-022). Scale with more instances behind the proxy;
# they share state through Redis (REDIS_URL).
# scripts/start.sh applies migrations first (Render's free plan has no pre-deploy command).
CMD ["sh", "scripts/start.sh"]
