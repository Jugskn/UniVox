# UniVox CI — self-hosted runner

The workflow is `.github/workflows/ci.yml`. It runs the backend checks and (since Phase 4)
the frontend checks in Docker on a
**self-hosted** GitHub Actions runner (an ITSD 85 requirement) and has **no deployment
steps**. A green `push` run on `main` triggers the separate Deploy workflow (D-004, D-052).

> **Status:** active. The private repository exists, the Windows x64 self-hosted runner is
> registered (`runs-on: [self-hosted, Windows, X64]`) and the job-level `COMPOSE_FILE` uses the
> Windows `;` separator. Deployment has not been performed.

## What it checks

| Step | Command (run inside the `api` container) |
|---|---|
| Repository hygiene | `python scripts/ci/check_repo_hygiene.py`: no `.env`, key files or key material |
| Lint | `ruff check .` |
| Format | `ruff format --check .` |
| Migrations up to date | `python manage.py makemigrations --check --dry-run` |
| Migrations apply to an empty DB | `python manage.py migrate --noinput` (fresh per-run volume) |
| Tests + coverage | `pytest --cov --cov-fail-under=90` |
| OpenAPI | `python manage.py spectacular --validate --fail-on-warn` |
| Deploy checks | `sh scripts/deploy_check.sh` (`check --deploy` against `config.settings.prod`) |
| Dependency audit | `pip-audit --strict` against the hash-pinned lock files |

Each run uses its own Compose project (`univox-ci-<run id>`), image tag and database
volume, with no host ports (`docker-compose.ci.yml`). Since Phase 3 the `api` service also
starts a throwaway Redis container (no host port, no persistence); the tests themselves use
in-memory stand-ins and simulate Redis failures. So it cannot collide with a running
developer stack or with the native PostgreSQL on port 5432. Everything is removed at the end.

## Run the same steps locally (PowerShell)

```powershell
cd D:\Development\UniVox
$env:COMPOSE_PROJECT_NAME = "univox-ci-local"
$env:COMPOSE_FILE = "docker-compose.yml;docker-compose.ci.yml"
$env:UNIVOX_IMAGE_TAG = "ci-local"
docker run --rm -v "${PWD}:/repo:ro" -w /repo python:3.13-slim python scripts/ci/check_repo_hygiene.py
docker compose build migrate
docker compose run --rm --no-deps -T api ruff check .
docker compose run --rm --no-deps -T api ruff format --check .
docker compose run --rm -T api python manage.py makemigrations --check --dry-run
docker compose run --rm -T api python manage.py migrate --noinput
docker compose run --rm -T -e DJANGO_SETTINGS_MODULE=config.settings.test api pytest -p no:cacheprovider --cov --cov-report=term --cov-fail-under=90
docker compose run --rm --no-deps -T api python manage.py spectacular --validate --fail-on-warn --file /tmp/openapi.yml
docker compose run --rm --no-deps -T -e DJANGO_SETTINGS_MODULE=config.settings.prod -e DJANGO_ALLOWED_HOSTS=api.example.invalid api sh scripts/deploy_check.sh
docker compose run --rm --no-deps -T api pip-audit --cache-dir /tmp/pip-audit --strict
docker compose down -v --remove-orphans
docker image rm -f univox-api:ci-local
Remove-Item Env:COMPOSE_PROJECT_NAME, Env:COMPOSE_FILE, Env:UNIVOX_IMAGE_TAG
```

`COMPOSE_FILE` uses `;` on Windows and `:` on Linux; the workflow picks the right one.

## Setting up the runner (after owner approval)

1. Create the repository as **private**. GitHub warns against self-hosted runners on public
   repositories: a fork's pull request could run arbitrary code on your machine.
2. Repository → Settings → Actions → Runners → *New self-hosted runner*. Follow the
   Windows (x64) instructions in a normal (not administrator) PowerShell, in a folder such
   as `D:\actions-runner`, outside the project.
3. Run the runner as your user (`run.cmd`) while testing. Install it as a service only if
   you need it to start without you; the service account must be able to use Docker Desktop.
4. Settings → Actions → General: require approval for workflows from outside collaborators,
   and keep `GITHUB_TOKEN` read-only (the workflow already requests `contents: read`).
5. The runner must have Docker Desktop running. The workflow needs no other tools: Python,
   Node and the database all run in containers.

### Safety notes

- The runner executes workflow code with your user's rights, so treat workflow changes
  like code changes and review them.
- CI uses throwaway placeholder secrets only. Never put production secrets in this
  workflow; Phase 7 adds deploy secrets to the CI secret store, behind protected
  environments.
- **The runner is not always online.** Jobs queue until it is back; GitHub fails a job that
  waits too long for a runner (currently about 24 hours). Do not merge without a green run, even when the runner is offline.
- `actions/checkout` is pinned to the full commit SHA `11d5960a326750d5838078e36cf38b85af677262`
  (tag `v4.4.0`, verified against github.com/actions/checkout). Bump it deliberately.

## Frontend job (Phase 4)

One step in a `node:24-slim` container (the runner needs only Docker): `npm ci`, `npm run
lint`, `npm run format:check`, `npm run typecheck`, `npm test`, `npm run build`, `npm audit
--audit-level=high --omit=dev`. Verified locally in that container on 2026-11-24. The
Playwright browser tests need the isolated Compose stack and are run locally
(`npm run e2e`); wiring them into CI is planned with deployment (Phase 7).

```powershell
docker run --rm -v "${PWD}rontend:/app" -v /app/node_modules -w /app node:24-slim sh -c "npm ci && npm run lint && npm run format:check && npm run typecheck && npm test && npm run build && npm audit --audit-level=high --omit=dev"
```

## Deployment gate (Phase 7, corrected)

GitHub Free private repositories have no required reviewers or branch protection, so the gate is inside
`.github/workflows/deploy.yml`. Since D-052 it starts **automatically** when a CI run completes (`workflow_run`),
and proceeds only when that run concluded `success`, was a `push`, is on `main` and belongs to this repository;
the SHA is `workflow_run.head_sha`, the exact commit CI tested. Failed, cancelled and pull-request runs never
deploy, and pull-request code never runs with deploy secrets (`workflow_run` uses the workflow file from the
default branch and checks out only a commit already on `main`). CI on `main` cancels an older in-progress run when
a newer push arrives, so CI successes on `main` arrive in push order; the Deploy concurrency group runs one deploy
at a time (runs that will be skipped use a separate group, so they cannot cancel a queued deploy); and an
automatic run is skipped when the live backend already reports a newer commit. Manual
`workflow_dispatch` (input: the full 40-character SHA) remains for recovery and deliberate rollback. It checks out exactly that SHA, requires it to be an ancestor of `origin/main`, and requires a
successful `ci.yml` `push` run on `main` for that same SHA (GitHub API), otherwise it stops before any deploy. It then
deploys that SHA to Render (deploy hook `ref`) and to Cloudflare Pages (built from the checkout), and waits until
`/api/v1/health/live` reports the same commit (`release`, from Render's `RENDER_GIT_COMMIT`). Render auto-deploy is
off and Pages has no Git integration. `.github/workflows/maintenance.yml` is a separate hourly GitHub-hosted schedule
(the self-hosted runner may be offline). Both stay inert until the repository, secrets and variables exist
(`docs/DEPLOYMENT.md` 4.1 and 4.5). The deploy check step fails on missing Redis, local cover storage, a non-TLS
database URL, a non-Mailjet email backend or unlocked client-IP trust.
