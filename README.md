# UniVox

**A Web-Based Campus Survey and Polling Platform with Real-Time Results and Accredited
Organization Management.** *Your Campus. Your Voice.*

An ITSD 85 project for a single university. The work goes backend first, then frontend.

| Phase | Scope | Status |
|---|---|---|
| 0 | Requirements, architecture and decisions | Done (`docs/DECISIONS.md`) |
| **1** | **Backend foundation: accounts/OTP, memberships, roles, audit, organizations, privacy** | **Implemented; awaiting owner sign-off** (`docs/CHECKLIST.md`) |
| 2–7 | Surveys, responses/results, AI analysis, frontend, integration, deployment | Not started |

Stack: Python 3.13, Django 5.2 LTS, Django REST Framework, PostgreSQL 17, Docker Compose.
Frontend (Phase 5): React + TypeScript + Tailwind CSS.

## Repository layout

```
backend/            Django project (config/ settings, apps/ domain apps, tests/)
  apps/common       health checks, error contract, auth class, deny-by-default permissions
  apps/accounts     user model, OTP registration/recovery, login, profile, admin users
  apps/memberships  colleges, membership records, CSV import, demo data
  apps/audit        append-only audit log
  apps/organizations accreditation requests, organizations, creator assignments
  apps/privacy      retention policy and cleanup, account withdrawal, participation guard
design-references/  univox-interface.png (the only visual reference, for Phase 5)
docs/               DECISIONS.md, CHECKLIST.md, API.md, CI.md, PHASE1_EVIDENCE.md
scripts/ci/         repository hygiene check
.github/workflows/  ci.yml (self-hosted runner; not active until a repo exists)
```

## Run the backend locally (Windows PowerShell)

Prerequisites: Docker Desktop with the WSL2 engine, running. Nothing else is installed on
the host; Python and PostgreSQL run in containers.

```powershell
cd D:\Development\UniVox

# 1. Optional: local overrides. The defaults in docker-compose.yml are dev-only placeholders.
Copy-Item .env.example .env      # then edit .env; never commit it

# 2. Build and start PostgreSQL 17, run migrations once, start the API
docker compose up -d --build --wait

# 3. Check it is healthy
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready

# 4. Fictional demo data, with demo accounts (choose your own password)
docker compose exec api python manage.py seed_demo_data --with-accounts --password "Choose-A-Demo-Passw0rd"
```

Open the API docs at <http://127.0.0.1:8000/api/v1/schema/docs/>.

The demo accounts are `demo.admin@cmu.edu.ph` (Administrator), `demo.creator@cmu.edu.ph`
(creator for "UniVox Demo Society") and `demo.participant@cmu.edu.ph`. All demo names are
fictional.

### Bootstrap a real administrator instead

Register through the API (the OTP email is mocked; see below), then:

```powershell
docker compose exec api python manage.py grant_administrator someone@cmu.edu.ph --reason "Initial administrator"
```

### Reading mocked email (OTP codes)

Development never sends email. Each message is written as a file to `docker-data\mail\`:

```powershell
Get-ChildItem docker-data\mail | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content
```

### Try the auth flow from PowerShell

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $s).csrf_token
$h = @{ "X-CSRFToken" = $csrf }
$body = @{ email = "demo.participant@cmu.edu.ph"; password = "Choose-A-Demo-Passw0rd" } | ConvertTo-Json
Invoke-RestMethod "$base/auth/login" -Method Post -Body $body -ContentType "application/json" -Headers $h -WebSession $s
Invoke-RestMethod "$base/auth/me" -WebSession $s
```

Login rotates the CSRF token: call `/auth/csrf` again before the next POST.

### Tests, lint and checks

```powershell
docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test api pytest --cov
docker compose run --rm --no-deps api ruff check .
docker compose run --rm --no-deps api ruff format --check .
docker compose run --rm api python manage.py makemigrations --check --dry-run
```

To run every CI step locally, see `docs/CI.md`.

### Everyday commands

```powershell
docker compose logs -f api                               # follow API logs
docker compose exec api python manage.py retention_cleanup --dry-run
docker compose stop                                      # stop; data is kept
docker compose up -d --wait                              # start again
```

Ports: API on `127.0.0.1:8000`. PostgreSQL on `127.0.0.1:55432`, because the native
PostgreSQL 17 Windows service already holds 5432. Both bind to localhost only. Change them
with `UNIVOX_API_HOST_PORT` and `UNIVOX_DB_HOST_PORT` in `.env`.

> `docker compose down -v` **deletes the local database volume**. Use `stop`/`down`
> without `-v` to keep your data.

### Regenerating the dependency lock files

Requirements are hash-pinned. After editing `backend/requirements*.in`, run this (uv is
on the host; nothing is installed system-wide):

```powershell
cd backend
uv pip compile requirements.in --generate-hashes --python-version 3.13 --python-platform linux -o requirements.txt
uv pip compile requirements-dev.in --generate-hashes --python-version 3.13 --python-platform linux -o requirements-dev.txt
```

## Configuration

Everything comes from environment variables (see `.env.example`). Settings modules:
`config.settings.dev` (default in Compose), `config.settings.test`, and
`config.settings.prod` (HTTPS-only cookies, HSTS, SSL redirect). It refuses to start with
weak, placeholder or reused keys, or with an empty or wildcard `DJANGO_ALLOWED_HOSTS`.

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django signing key. Required. |
| `UNIVOX_OTP_HASH_KEY` | HMAC key for stored OTP codes. Required. |
| `UNIVOX_PARTICIPATION_GUARD_KEY` | HMAC key for the participation guard (D-012). Required and long-lived: rotating it breaks matching of earlier guards. |
| `DATABASE_URL` | PostgreSQL URL (Compose builds it from `POSTGRES_*`). |
| `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Explicit comma-separated allow-lists. |
| `UNIVOX_RETENTION_*`, `UNIVOX_OTP_*`, `UNIVOX_THROTTLE_*`, `UNIVOX_CSV_IMPORT_*` | Policy knobs. Defaults follow D-013 and `docs/API.md`. |
| `UNIVOX_NUM_PROXIES` | Trusted reverse proxies in front of the API (for client IPs). |
| `UNIVOX_MAX_REQUEST_BYTES` | Request body cap, enforced before parsing (default about 2 MiB). |

## Known limitations (Phase 1)

- **Throttle counters live in per-process memory.** That is correct for the single dev
  process. With several production workers or instances, each keeps its own count, so the
  effective limits multiply. A shared cache is needed before production. A free option
  (a PostgreSQL cache table, or Redis) is chosen together with the push transport (D-022).
  OTP attempt and send limits are stored in the database, so they are **not** affected.
- Real OTP email delivery is not implemented: development uses file-based mock email.
  The production provider is pending (D-020).
- The CI workflow exists but has never run on GitHub: there is no repository or runner yet.
- Login rate limiting counts all attempts, successful ones included, per email address.
- The `health/*` and `auth/*` routes have no trailing slash; router resources do.
- Free-tier hosting limits (Render sleep, and so on) apply from Phase 7; see `CLAUDE.md`.
