# Phase 7 evidence - deployment preparation (2026-11-25)

**Status: prepared and verified locally. Not deployed.** No remote repository, push, cloud resource,
paid service or live Gemini request was used. Deferred acceptance tests are listed in
`docs/DEPLOYMENT.md` section 10 and none is claimed as passed.

## 1. Commits (local only)

| Commit | Milestone |
|---|---|
| `ff0fc08` | M7.1 production backend: DB cover storage, maintenance trigger, SMTP, deploy checks, migrate-on-start |
| `d81a8e2` | M7.2 Cloudflare Pages same-origin proxy (API and WebSocket), SPA routing, security headers |
| `6120a7a` | M7.3 Render blueprint, gated deploy and maintenance workflows, env templates, deployment guide, D-042 to D-046 |
| (next) | M7.4 this evidence file, README and CI notes |

## 2. Production configuration changes

- `backend/scripts/start.sh` + Dockerfile `prod` CMD: migrate, then Daphne (Render free has no pre-deploy hook).
- Settings: `EMAIL_HOST/PORT/HOST_USER/HOST_PASSWORD/USE_TLS/TIMEOUT`, `UNIVOX_MAINTENANCE_TOKEN`,
  `UNIVOX_DB_PRIVATE_NETWORK`, throttle `maintenance_trigger`.
- New model `surveys.StoredFile` (migration `0005_stored_file`, additive) and `apps.surveys.db_storage.DatabaseStorage`.
- New endpoint `POST /api/v1/maintenance/run/` (bearer token; 404 on every failure; disabled when unset).
- `mailer` no longer raises on provider failure (prevents a 500 that would reveal account existence).
- Deploy checks promoted to Warnings (CI fails): `univox.W001` local covers, `W002` no Redis, `W003` DB without TLS.
  `deploy_check.sh` supplies production-shaped placeholders.
- Frontend: `functions/api`, `functions/ws`, `functions/lib/proxy.js`, `public/_redirects`, `public/_headers`.
- Delivery: `render.yaml`, `deploy/*.env.example`, `.github/workflows/deploy.yml`, `maintenance.yml`.

## 3. Targeted verification run

| Check | Result |
|---|---|
| `ruff check` / `ruff format --check` (backend) | clean (164 files) |
| `makemigrations --check` | no changes pending |
| OpenAPI `spectacular --validate --fail-on-warn` | no warnings |
| `check --deploy --fail-level WARNING` with production settings (`deploy_check.sh`) | no issues |
| Targeted pytest: `test_phase7_production` (new, 6), covers, realtime, auth, security, retention | 153 passed |
| `pip-audit --strict` | no known vulnerabilities |
| Frontend lint, prettier, typecheck, production build, `npm audit --omit=dev` | pass, 0 vulnerabilities |
| Frontend unit tests (incl. 6 new proxy tests) | pass (exit 0) |
| YAML parse of `render.yaml`, `deploy.yml`, `maintenance.yml` | valid |
| **Production image smoke** (`--target prod`, throwaway Postgres 17 + Redis 8, strong keys, prod settings, DB cover storage) | migrations applied on start; `/health/ready` = `{"status":"ok","database":"up","redis":"up"}` over forwarded HTTPS; plain HTTP to API = 301; wrong Host = 400; maintenance without token = 404 |

The full backend regression (96 % coverage at Phase 6) and the whole Playwright suite were **not** repeated,
as instructed; they belong to the release-commit acceptance (checklist item I). The smoke stack was removed
afterwards; the owner's databases and volumes were not touched. (Note: the dev `migrate` service applied the
additive `0005` migration to the owner's local dev database when the dev stack was used for tests.)

## 4. Housekeeping

- Gemini key inheritance: only `univox-e2e-p6-migrate-1` (stopped, one-shot) carried a key by accident; that
  container was removed without `-v`. `univox-api-1`/`univox-migrate-1` (the owner's live dev stack) keep it on purpose.
  Automated environments force `GEMINI_API_KEY` empty (`docker-compose.e2e.yml`).
- Nothing was printed or committed that is secret; `.env` stays untracked (the repo hygiene script flags it locally by design).

## 5. Free-tier findings that change the plan

1. Cross-site cookies between `pages.dev` and `onrender.com` are unreliable, hence the proxy (D-043).
2. Render free has no cron, shell or pre-deploy command, hence start-time migrations, a token endpoint and a
   GitHub schedule (D-045), and admin bootstrap from the owner's PC.
3. Neon free compute (100 CU-h/month) can be exhausted by frequent wakeups; health probes use `/live`, maintenance runs
   every 30 min, and keep-alive pings are not used.
4. Object stores with free tiers need a card or a new dependency; covers live in Neon (1 GB shared) (D-044).
5. Render Key Value free is volatile (25 MB, no persistence), acceptable for throttle counters and notifications only.

## 6. Remaining blockers and owner actions

Blockers: no GitHub remote; no Neon, Render or Cloudflare accounts; no email provider chosen (D-046); the
`D-043`/`D-044`/`D-045` proposals await owner approval; WebSocket pass-through through Pages is unproven until
deployed. Exact steps: `docs/DEPLOYMENT.md` section 4.
