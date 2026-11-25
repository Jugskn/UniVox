# Phase 7 evidence - deployment preparation (2026-11-25)

**Status: prepared and verified locally. Not deployed.** No remote repository, push, cloud resource,
paid service or live Gemini request was used. Deferred acceptance tests are listed in
`docs/DEPLOYMENT.md` section 10 and none is claimed as passed.

## 1. Commits (local only)

| Commit | Milestone |
|---|---|
| `ff0fc08` | M7.1 production backend: DB cover storage, maintenance trigger, SMTP (superseded by M7.5), deploy checks, migrate-on-start |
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
   hourly (corrected in section 7), and keep-alive pings are not used.
4. Object stores with free tiers need a card or a new dependency; covers live in Neon (1 GB shared) (D-044).
5. Render Key Value free is volatile (25 MB, no persistence), acceptable for throttle counters and notifications only.

## 6. Remaining blockers and owner actions

Blockers: no GitHub remote; no Neon, Render or Cloudflare accounts; no email provider chosen (D-046); the
`D-043`/`D-044`/`D-045` proposals await owner approval; WebSocket pass-through through Pages is unproven until
deployed. Exact steps: `docs/DEPLOYMENT.md` section 4.

## 7. Compatibility correction (2026-11-25, commit M7.5)

Independent verification found two blockers; both fixed, plus related items.

| Finding | Fix |
|---|---|
| Render Free blocks SMTP 25/465/587 | `apps.common.mailjet_email.MailjetEmailBackend` (Mailjet Send API v3.1, stdlib, Basic auth, 10 s timeout, https-only, no redirects, credentials from env only, HTTP and per-message status validated, no secrets/addresses/content logged, neutral responses kept). Dev mock and mocked tests retained. Deploy checks `W004/W005`. |
| GitHub Free private: no environment reviewers | `deploy.yml` is `workflow_dispatch` with a full SHA: verifies checkout equals the SHA, SHA is on `main`, and a successful CI `push` run exists for exactly that SHA; deploys that SHA to Render (`&ref=`) and Pages; waits for `/health/live` `release` to equal it. No auto-deploy anywhere. Branch protection, also unavailable, is no longer relied on. |
| Neon budget | Recomputed with stated assumptions (DEPLOYMENT.md section 7): hourly ~17 CU-h; the earlier 30 min figure was overstated (~75, correct ~33); always-on would be 180 > 100. |
| IP spoofing via the Render host | `TrustedProxyClientIPMiddleware` + `PROXY_SECRET`; direct callers are keyed on the last (Render-appended) `X-Forwarded-For` entry; `UNIVOX_NUM_PROXIES=1`; deploy check `W006`. Assumption about Render's last entry flagged for deployed verification. |
| Admin bootstrap | Command now also passes the production `UNIVOX_OTP_HASH_KEY` (audit fingerprints match production); `--no-deps` keeps local services out. |
| Backups with Windows PowerShell | `>` redirection corrupts custom-format dumps in PowerShell 5.1; replaced by `pg_dump --file` inside the container on a mounted folder, plus `pg_restore --list` verification and a throw-away restore test. |
| Cloud migrations | Documented: run at container start against Neon direct URL; additive-only rule; cold-start note. |
| Render health probe host | `RENDER_EXTERNAL_HOSTNAME` is added to allowed hosts; probe path stays `/health/live`. Unconfirmed until first deploy. |

Targeted tests (no full backend or Playwright run, no live Mailjet or Gemini call):
`test_phase7_corrections` (14 new: request shape and timeout, 401/network/timeout/5xx failures carry no data, https-only and key
required, OTP endpoint stays 202 and leaks nothing when delivery fails, proxy-IP middleware accept/forge/invalid cases, rotating forged
headers keep one identity, deploy checks, release marker), `test_phase7_production`, `test_foundation`, `test_auth`, `test_security`:
91 passed. Ruff clean, deploy check clean, OpenAPI valid. Frontend proxy tests: 7 passed. YAML of all workflows valid.

Unresolved owner prerequisites: Mailjet application-integrated delivery (standalone delivery succeeded, landed in spam; accepted limitation), account availability,
GitHub repo and provider accounts, and the deployed checks that are marked unproven (WebSocket through Pages, Render client-IP behaviour, health probe host).

## 8. Pre-deployment readiness audit (2026-11-25)

| Finding | Action |
|---|---|
| Render's platform probe can send a `localhost:<port>` Host that `ALLOWED_HOSTS` rejects (community reports; not in official docs), which would fail every deploy | `LivenessProbeMiddleware` answers GET/HEAD `/api/v1/health/live` (static body, no DB) for any Host, after CORS; all other paths and methods keep host checks. Test added. |
| `deploy.yml` waited for the backend release marker through the Pages origin, which has no proxy on a first release | Waits on `vars.BACKEND_URL` (Render origin) directly; validated as an https origin. |
| `.gitignore` lacked dump/backup patterns | Added `*.dump`, `*.pgdump`, `*.sql.gz`, `backups/`. |
| Render deploy hook `ref` | Confirmed in Render's Deploy Hooks docs; a `ref` hook disables auto-deploy; 404 if the SHA is not in the linked repository (the repo must be connected to the service). |
| Brevo free-mail sender | Superseded by Mailjet (section 9). |
| Admin bootstrap | No circular dependency: registration needs institutional domain + OTP only; role granted by `grant_administrator`. |
| Git hygiene | No credential patterns in tracked files or history; `.env` untracked. |

Targeted tests: 45 passed (corrections, production, foundation, security); ruff clean.

## 9. Mailjet replaces Brevo (2026-11-25, D-046)

Owner-verified: Mailjet Free account, verified dedicated Gmail sender, Send API v3.1 authenticated, real test email received at a CMU mailbox
**in spam**, dashboard 200/day and 6,000/month. Standalone live delivery succeeded; **application-integrated delivery is unverified until
deployment**. Gmail-sender spam placement is an accepted prototype limitation, not guaranteed inbox delivery. No domain or paid plan authorized.

Changes: `mailjet_email.py` replaces `brevo_email.py`; settings `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`, `MAILJET_API_URL`; checks `W004/W005`
updated; env templates, `render.yaml`, `deploy_check.sh`, docs updated; spam/junk reminder added to the shared OTP screen (registration and
recovery). No live call was made and no credential was read.
