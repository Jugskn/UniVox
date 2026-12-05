# UniVox deployment guide (Phase 7)

Status: **prepared, not deployed.** Nothing here has been provisioned, pushed or paid for.
Every step marked **OWNER** needs your account, credentials or approval. Free tiers only.
Provider limits below were read from official pages on 2026-11-25; providers change them, so
re-check each dashboard before relying on a number.

## 1. Architecture

```
Browser ──HTTPS/WSS──> Cloudflare Pages  (static React build + Pages Functions proxy)
                          │  /api/v1/*  and  /ws/v1/*  (same origin, first-party cookies)
                          ▼ HTTPS/WSS (BACKEND_ORIGIN)
                       Render free web service  (Docker, Daphne ASGI: REST + WebSockets)
                          ├─> Neon PostgreSQL     (data, sessions, cover images)
                          └─> Render Key Value    (Channels layer, throttle cache)
                          └─> Mailjet HTTPS API   (OTP and recovery email; SMTP is blocked on Render Free)
GitHub Actions: CI (self-hosted)
GitHub Actions: Deploy (automatic after a green CI push run on main, or Run workflow with a SHA; verifies CI for that SHA; Render hook + Pages upload; D-052)
GitHub Actions: Maintenance (GitHub-hosted, hourly) ─> POST /api/v1/maintenance/run/
```

Why a proxy (D-043): `*.pages.dev` and `*.onrender.com` are different sites. Direct
cross-site calls would need `SameSite=None` cookies, which Safari and privacy-hardened
browsers block. Through the proxy the browser only sees the Pages origin, so the session and
CSRF cookies are first-party and the existing `SameSite=Lax` settings, CSRF checks and the
WebSocket Origin check keep working unchanged. The frontend already uses relative URLs.

## 2. Verified free-tier facts and limits

| Service | Free-tier facts used | Consequence for UniVox |
|---|---|---|
| Cloudflare Pages | Unlimited static requests. Pages Functions count against the Workers Free quota: **100,000 requests/day**, 10 ms CPU each. A WebSocket counts as one request at connect; messages are free. | Every API call is a Function request. Fine for a campus pilot; a very busy day could exhaust it (then API calls fail until 00:00 UTC). |
| Render web service (free) | **Outbound SMTP ports 25, 465 and 587 are blocked** ([changelog](https://render.com/changelog/free-web-services-will-no-longer-allow-outbound-traffic-to-smtp-ports)); 750 instance-hours/month per workspace; **spins down after 15 min without inbound traffic**, ~1 min cold start; WebSocket connect or HTTP wakes it. No cron jobs, no pre-deploy command, no shell. | First request after idle is slow; live WebSockets drop at spin-down and the client reconnects. Migrations run at container start (`scripts/start.sh`). Admin bootstrap runs from your PC (section 4.6). |
| Render Key Value (free) | 25 MB, 50 connections, **no persistence**, data lost on restart/suspension. | Acceptable: it only holds throttle counters and in-flight notifications (D-022); never survey data. |
| Neon (free) | 100 CU-hours per project per month, 1 GB storage per project, scale-to-zero after 5 min (fixed), direct connections capped (105 usable), no overage billing: at the cap compute suspends / writes fail. | Keep the DB mostly asleep (health probe `/live` never touches it; maintenance hourly). Covers are stored in this database, so 1 GB is shared by data and images (about 1.5 MiB max each). |
| Mailjet (free) | 200 emails/day, 6,000/month (owner-confirmed in dashboard, 2026-11-25); no card; transactional **HTTPS API** (`POST /v3.1/send`, HTTP Basic). A single verified Gmail sender works, but mail landed in **spam** in the owner's test. | Accepted prototype limitation; see section 6. |
| GitHub Free, private repo | Actions minutes are limited (2,000/month); **environment required reviewers and branch protection are not available** ([docs](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)). | Deploy runs automatically after green CI on `main` (`workflow_run`, D-052) and verifies CI itself; manual `workflow_dispatch` stays for recovery; CI stays on the self-hosted runner (no minutes); Maintenance and Deploy use GitHub-hosted runners (about 720 + a few minutes/month). |

Not promised: uninterrupted real-time updates on the free tier (CLAUDE.md). While Render is
asleep nobody receives live updates; the first returning user wakes it.

## 3. What was prepared in the repository

| Area | Change |
|---|---|
| Startup | `backend/scripts/start.sh`: `migrate --noinput`, then Daphne on `$PORT`. `Dockerfile` prod stage uses it. |
| Settings | `MAILJET_API_KEY/MAILJET_SECRET_KEY/MAILJET_API_URL`, `EMAIL_TIMEOUT`, `UNIVOX_MAINTENANCE_TOKEN`, `UNIVOX_PROXY_SECRET`, `UNIVOX_DB_PRIVATE_NETWORK`; prod already enforces strong distinct secrets, explicit hosts, HTTPS redirect, HSTS, secure cookies. |
| Deploy checks | Now **Warnings** (CI fails on them): local covers (`W001`), no Redis (`W002`), DB without TLS (`W003`), email backend not Mailjet (`W004`/`W005`), client-IP trust not locked (`W006`). |
| Covers | `apps.surveys.db_storage.DatabaseStorage` (table `surveys_storedfile`) set via `UNIVOX_COVER_STORAGE_BACKEND`. Still served only through the access-checked API view. |
| Email | `apps.common.mailjet_email.MailjetEmailBackend` (stdlib HTTPS, 10 s timeout, no redirects, https-only). `mailer` swallows failures and logs only the exception class and status, so an outage returns the same neutral 202. Development keeps the file-based mock; tests use mocks. |
| Client IP | `TrustedProxyClientIPMiddleware` + proxy secret (section 5). |
| Scheduling | `POST /api/v1/maintenance/run/` with `Authorization: Bearer <token>`; 404 for any failure, disabled when the token is unset, throttled. |
| Frontend | `frontend/functions/` proxy (+ unit tests), `public/_redirects` (SPA), `public/_headers` (CSP, HSTS, nosniff, frame denial). |
| CI/CD | `deploy.yml`: automatic on a successful CI `push` run on `main` (D-052), or manual `workflow_dispatch` with a full SHA; verifies the SHA is on `main` and has a successful CI push run, deploys that SHA to both hosts and confirms the backend reports it (`/health/live` `release`). `maintenance.yml`: hourly. |
| Blueprint | `render.yaml` (free web + free Key Value, `autoDeploy: false`), `deploy/*.env.example`. |

## 4. OWNER steps, in order

### 4.1 GitHub (needed for CI/CD)
1. Create an empty **private** repository and add it as `origin`. Tell me when ready, or run
   `git remote add origin <url>; git push -u origin main` yourself (I will not push without your say-so).
2. Register the self-hosted runner (Settings > Actions > Runners) with Docker available, as in `docs/CI.md`.
   CI is the only workflow that uses it.
3. GitHub Free private repositories have **no required reviewers and no branch protection**, so the
   safeguards are in the workflow itself: deployment (automatic after green CI, or manual) refuses any SHA
   that is not on `main` or has no successful CI run. Keep repository write access to yourself. Never enable Render or
   Cloudflare auto-deploy.

### 4.2 Neon (database)
1. Sign up at neon.com (no card). Create a project in **AWS Asia Pacific (Singapore)**, Postgres 17, database `univox`.
2. Connect > turn **Connection pooling OFF** and copy the **direct** URL. It must end with `?sslmode=require`.
   Why direct: the maintenance advisory lock needs session-level connections.
3. Keep that URL for `DATABASE_URL`. Do not paste it in chat; paste it only into Render.

### 4.3 Render (backend)
1. Sign up at render.com with GitHub; **do not add a payment method**. Choose the **Free** plan everywhere.
2. New > Blueprint > pick the repo (reads `render.yaml`). It creates `univox-api` and `univox-redis`.
   If the name `univox-api` is taken, rename it in `render.yaml` and use the real host below.
3. Fill the prompted variables using `deploy/render.env.example`. Generate each secret separately:
   `python -c "import secrets; print(secrets.token_urlsafe(64))"` (six different values: Django secret,
   OTP key, participation key, respondent key, maintenance token, proxy secret). Store them in a password manager.
   `MAILJET_API_KEY`, `MAILJET_SECRET_KEY` and `DEFAULT_FROM_EMAIL` come from section 6. Render must be allowed to read the private repo
   (Render's GitHub app, selected repository only).
4. `DJANGO_ALLOWED_HOSTS` = the `*.onrender.com` host only. `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`,
   `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS` = the Pages origin (you learn it in 4.4; edit and redeploy after).
5. Service Settings > Deploy Hook: copy the URL (secret) for step 4.5. Auto-Deploy stays **Off**. The workflow
   appends `&ref=<sha>`, which deploys exactly that commit ([Render docs](https://render.com/docs/deploy-hooks));
   Render exposes it as `RENDER_GIT_COMMIT`, which `/health/live` reports as `release`.
6. Do the first deploy by clicking **Manual Deploy** only after 4.4 exists (so the origins are right).

### 4.4 Cloudflare Pages (frontend)
1. Sign up at cloudflare.com (free). Workers & Pages > Create > Pages > **Upload assets** (direct upload,
   no Git integration, so Cloudflare can never auto-deploy an untested commit). Name it `univox`.
2. Settings > Variables and Secrets (Production): `BACKEND_ORIGIN=https://<your-render-host>` and the **encrypted**
   secret `PROXY_SECRET` (identical to Render's `UNIVOX_PROXY_SECRET`) (`deploy/pages.env.example`).
3. Create an API token (My Profile > API Tokens > custom: Account > Cloudflare Pages > Edit). Note the Account ID.
4. First upload (from this repo, PowerShell, replacing nothing sensitive in the command line history is
   recommended: use `$env:` variables):
   ```powershell
   cd D:\Development\UniVox\frontend
   npm run build
   $env:CLOUDFLARE_API_TOKEN = "<token>"; $env:CLOUDFLARE_ACCOUNT_ID = "<id>"
   npx wrangler@4 pages deploy dist --project-name univox --branch main
   ```

### 4.5 GitHub secrets and variables
Secrets: `RENDER_DEPLOY_HOOK_URL`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `MAINTENANCE_TOKEN`
(same value as Render's `UNIVOX_MAINTENANCE_TOKEN`). Variables: `PAGES_PROJECT=univox`,
`PUBLIC_URL=https://<project>.pages.dev`, `BACKEND_URL=https://<your-render-host>` (the workflow polls the backend directly, because the Pages proxy may not exist yet).

**Releasing (D-052):** push to `main`. When CI succeeds for that push, the Deploy workflow starts by itself
and releases exactly the tested commit. Failed, cancelled and pull-request CI runs never deploy. An
automatic run is skipped if production already runs a newer commit. **Manual recovery / rollback:** Actions >
Deploy > Run workflow > paste the full 40-character SHA of a commit on `main` whose CI run is green (a manual
run may deploy an older commit on purpose). The workflow stops before deploying if CI was not green.

### 4.6 First administrator
Render's free plan has no shell, so grant the role from your PC against Neon. The container needs the
production `UNIVOX_OTP_HASH_KEY` so that the audit fingerprint matches production. Use PowerShell, keep secrets
in process variables, and clear them afterwards:
1. Register your institutional address on the deployed site (OTP arrives by email, section 6).
2. ```powershell
   cd D:\Development\UniVox
   $env:NEON_URL = Read-Host "Neon direct URL"      # pasted, not saved in history files
   $env:PROD_OTP_KEY = Read-Host "UNIVOX_OTP_HASH_KEY"
   docker compose run --rm --no-deps -e DATABASE_URL=$env:NEON_URL -e UNIVOX_OTP_HASH_KEY=$env:PROD_OTP_KEY api python manage.py grant_administrator you@cmu.edu.ph --reason "Initial administrator"
   Remove-Item Env:NEON_URL, Env:PROD_OTP_KEY
   ```
   `--no-deps` skips the local db, redis and migrate services, so only the Neon database is touched. The
   schema already exists because the Render container migrates on start (first deploy applies all migrations;
   check the Render log for "Applying ... OK" before this step).
3. Import real membership records through the admin UI (CSV import). **Never use real membership
   records for testing**; use synthetic ones until acceptance is done.

### 4.6a Independent administrator (no institutional email)
Same container pattern as 4.6, but no registration is needed: the command prompts for the password (hidden,
twice) and creates a verified administrator directly (D-047). Exact steps and the reset command are in
`docs/OWNER_DEPLOYMENT_CHECKLIST.md` section 9a.

### 4.7 Optional: GENES
GENES uses Google Gemini and/or GroqCloud with automatic failover (D-057). In Render set (keys only: no quotes,
spaces or placeholder):

| Variable | Value |
|---|---|
| `GROQ_API_KEY` | your Groq key (secret) |
| `GROQ_MODEL` | `openai/gpt-oss-20b` |
| `UNIVOX_GENES_PROVIDER_ORDER` | `groq,gemini` |
| `GEMINI_API_KEY` | your Gemini key (secret), or empty |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |

Either key may be left empty. Keep both accounts on their free plans. Free-tier Google may use prompts to improve
products (D-040). Groq states it does not retain inference inputs or outputs by default, but may log them for up to
30 days for reliability or abuse investigation; Zero Data Retention can be enabled in the Groq console's Data
Controls. The UI warns creators not to enter personal data. Groq limits apply to the whole organization (observed
2026-12-05: 1,000 requests per day, 8,000 tokens per minute), so a few simultaneous large drafts can reach them.
Per-creator limits are in D-054; leave `UNIVOX_THROTTLE_GENES_USER` unset unless you mean to override 40/hour.

**Reading the logs:** `GENES draft generated provider=... failover=yes|no` is a success;
`GENES failover from=... to=... reason=...` and `GENES cooldown started provider=...` concern one provider;
`GENES unavailable: no provider can produce a draft` means GENES as a whole failed.

**If GENES answers `genes_unavailable`:** search the Render logs for `GENES configuration invalid` (a setting was
refused before any call) or `GENES provider returned HTTP` (the line names status, reason, model and provider, plus a
sanitised message for permission and precondition failures; it never contains a key or the prompt). For Gemini, `API_KEY_INVALID` or `ACCESS_TOKEN_TYPE_UNSUPPORTED` means the key value is wrong: copy a key
from AI Studio (current "auth key", restricted to the Gemini API) into Render and redeploy or restart the service.
`FAILED_PRECONDITION` or `PERMISSION_DENIED`: read `message=`. `User location is not supported` means Google
rejected the server's network location (Render's outbound addresses are shared per region); a billing or project
sentence points at the Google project. Neither is fixed by changing the model.

## 5. Security configuration summary

- **Cookies/CSRF:** session `HttpOnly`, `Secure`, `SameSite=Lax`; CSRF cookie readable by the SPA, header `X-CSRFToken`;
  `CSRF_TRUSTED_ORIGINS` = Pages origin (the proxy forwards the browser's `Origin`, while `Host` becomes the Render host).
- **CORS:** explicit allow-list (same Pages origin); with the proxy it is defence in depth.
- **WebSocket:** Origin must be in `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS`; authorization is per subscription (Phase 3).
- **Hosts/HTTPS:** `DJANGO_ALLOWED_HOSTS` explicit (prod refuses `*`), SSL redirect (health probes exempt), HSTS 1 year.
- **Secrets:** four distinct strong keys required at startup; prod refuses weak/placeholder values.
- **Client IP for throttles and audit (D-043):** Render appends to, and does not sanitize, `X-Forwarded-For`
  ([community report](https://community.render.com/t/accessing-client-ips-in-a-node-express-app/36282)), so a client
  hitting the onrender.com host directly could previously choose its own IP and dodge every per-IP limit. Now the
  Pages Function sends `X-Univox-Client-IP` (from `CF-Connecting-IP`) **with** the shared `X-Univox-Proxy-Secret`;
  `TrustedProxyClientIPMiddleware` believes the address only with the correct secret and then leaves exactly one
  `X-Forwarded-For` entry (`UNIVOX_NUM_PROXIES=1`). Any other request is keyed on the **last** `X-Forwarded-For`
  entry, the address Render's proxy itself appended, which the client cannot forge. Rotating fake headers therefore
  no longer creates new throttle buckets; per-email and per-account throttles are unchanged. **Assumption to verify
  on the deployed service** (checklist A): Render's last entry is the real peer (it may be a shared edge address, in
  which case direct callers share a bucket, which is stricter, not weaker).
- **TLS to Neon:** `sslmode=require` (deploy check `W003`). Redis is on Render's private network (internal URL).
- **CSP:** `default-src 'self'`, no external scripts/fonts; `wss:` allowed for live results.

## 6. Email (D-020, D-046): Mailjet transactional API

Render Free blocks outbound SMTP on ports 25, 465 and 587, so SMTP providers cannot work from Render. Production uses
Mailjet's HTTPS Send API v3.1 ([reference](https://dev.mailjet.com/email/reference/send-emails/)); development and tests
are unchanged (file-based mock; tests mock the HTTP layer; nothing real is sent from this repository).

Backend behaviour: `EMAIL_BACKEND=apps.common.mailjet_email.MailjetEmailBackend`, credentials only in `MAILJET_API_KEY` and
`MAILJET_SECRET_KEY` (HTTP Basic), 10 s timeout (`EMAIL_TIMEOUT`), https-only endpoint, redirects never followed, HTTP status
and Mailjet's per-message `Status` both validated, no credential, code, recipient or content in any log or exception (only the
exception class and HTTP status are logged), and the OTP/recovery endpoints still return the same neutral 202 on any failure.
A new code can be requested after the 60 s cooldown. Registration and recovery code screens remind users to check spam/junk.

**Status:** the owner verified (2026-11-25) a Mailjet Free account, a verified dedicated Gmail sender, standalone Send API v3.1
authentication and a real delivery to a CMU mailbox (in spam). Application-integrated delivery is **unverified until deployment**.
Gmail-sender spam placement is an accepted prototype limitation, not a guaranteed-inbox solution; no domain purchase is authorized.

**Owner steps:** set `MAILJET_API_KEY`, `MAILJET_SECRET_KEY` and `DEFAULT_FROM_EMAIL` (the verified sender, e.g.
`UniVox <sender@gmail.com>`) in Render; after deploy, register once with your own institutional address and confirm the
code arrives (inbox or spam) before any student uses the system.

## 7. Scheduling, retention and Neon compute budget (D-045)

Read endpoints derive survey state from timestamps, so correctness never depends on the scheduler; it performs
closures, result snapshots, notifications and retention. The Maintenance workflow runs **hourly** (minute 7)
and calls `POST /api/v1/maintenance/run/`; retention runs at most once per day inside the same call. Consequence:
a closure snapshot, activation notice or retention run can lag by up to an hour. GitHub's scheduler may also delay runs.

Neon budget, with stated assumptions (verify in the Neon console, Billing/Usage):
- Free allowance **100 CU-hours/month**; scale-to-zero after **5 minutes** idle; minimum autoscaling size
  **0.25 CU** (assumed from the free-plan default; if yours is larger, scale the numbers).
- One maintenance call keeps compute awake for about 5.5 minutes (5 min idle timer + ~30 s of work), so hourly calls
  cost 5.5/60 x 720 h = about 66 compute-hours awake, i.e. **66 x 0.25 = ~17 CU-hours/month**.
- User traffic adds the same 5.5 min per distinct burst. Example: 4 awake-hours/day of real use = 120 h x 0.25 = **30 CU-hours**.
  Total example: ~47 of 100 CU-hours.
- Ceiling check: Neon awake 24/7 would use 720 x 0.25 = **180 CU-hours**, which exceeds the allowance. So never add
  keep-alive pings or connection pools that hold the compute open; Render's health probe uses `/health/live`, which
  never touches the database; `DJANGO_DB_CONN_MAX_AGE=0`.
- Correction: the earlier draft's 30-minute figure (~75 CU-h) double-counted wake time; the same method gives
  5.5/30 x 720 x 0.25 = ~33 CU-h, which is why hourly leaves ample headroom.
- If the allowance runs out, compute suspends until next month: the site returns errors. Watch the console weekly.

Fallbacks if GitHub Actions is unavailable: cron-job.org (free) calling the same URL with the same header, or run
`docker compose run --rm --no-deps -e DATABASE_URL=<neon> -e UNIVOX_OTP_HASH_KEY=<key> api python manage.py run_maintenance`
from your PC. Actions minutes: ~720/month for Maintenance of the 2,000 free private-repo minutes, plus the occasional deploy.

## 8. Backups, recovery, rollback, logging

- **Backups:** Neon free keeps only a short point-in-time restore window (check the console for its length), so
  take your own dump before acceptance, before each release and weekly. **Do not use `>` redirection in Windows
  PowerShell 5.1: it re-encodes output as text and corrupts a custom-format dump.** Let `pg_dump` write the file inside
  the container onto a mounted folder (binary-safe), using the Neon **direct** host and TLS:
  ```powershell
  $dir = "D:\Backups\univox"; New-Item -ItemType Directory -Force $dir | Out-Null
  $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
  $env:PGPASSWORD = Read-Host "Neon password"
  docker run --rm -e PGPASSWORD -e PGSSLMODE=require -v "${dir}:/backup" postgres:17 pg_dump --host=<neon-direct-host> --port=5432 --username=<user> --dbname=<db> --format=custom --no-owner --file="/backup/univox-$stamp.dump"
  Remove-Item Env:PGPASSWORD
  docker run --rm -v "${dir}:/backup" postgres:17 pg_restore --list "/backup/univox-$stamp.dump" | Select-Object -First 5
  ```
  The `pg_restore --list` line proves the file is a readable archive. Keep dumps outside the repository on an
  encrypted drive or folder: they contain accounts, hashed codes and every cover image.
- **Restore test (never over production first):**
  ```powershell
  docker run -d --name univox-restore-test -e POSTGRES_PASSWORD=restore-test -e POSTGRES_DB=restore postgres:17
  Start-Sleep 8
  docker run --rm --link univox-restore-test:db -e PGPASSWORD=restore-test -v "${dir}:/backup" postgres:17 pg_restore --host=db --username=postgres --dbname=restore --no-owner "/backup/univox-$stamp.dump"
  docker exec univox-restore-test psql -U postgres -d restore -c "select count(*) from accounts_user;"
  docker rm -f univox-restore-test
  ```
- **Migrations in the cloud:** applied automatically at every Render container start by `scripts/start.sh`
  (free plan has no pre-deploy command). They run against Neon's direct endpoint; the first request after
  scale-to-zero can take a few seconds to connect. A failed migration stops the container (the previous
  release keeps serving on a rollback). Migrations must stay additive/backward compatible (rule for future work) because the old
  release may run briefly against the new schema.
- **Rollback:** Render dashboard > Deploys > Rollback; Pages > Deployments > Rollback. Do not re-run Deploy with an
  older SHA unless you accept migrations having already moved on.
- **Recovery from Key Value loss:** nothing to recover; counters reset and WebSocket clients reconnect.
- **Logs:** Render log stream. Request ids, delivery failures as class + status only; no OTP codes, addresses, keys or answers.
- **Monitoring:** Render email alerts for failed deploys, plus failing workflow runs in GitHub Actions. No third-party error tracker.

## 9. Known limitations and risks

1. Cold starts (Render: about 1 min, sometimes longer, plus a Neon wake) and dropped live connections at spin-down. The frontend retries reads for ~100 s with a "Getting UniVox ready…" screen, then keeps one shared readiness probe running every 20 s for 5 more minutes and continues on its own; Try again is always offered (D-048, D-053). No keep-alive pings are used, so availability right after idle is never guaranteed. 2. Pages Functions 100k requests/day.
3. Neon 100 CU-h and 1 GB shared by data and covers. 4. Key Value is volatile by design.
5. Free-tier terms can change; re-check before the defence. 6. Mailjet's 200/day cap and Gmail-sender spam placement (section 6).
7. Client-IP trust depends on Render appending the peer to `X-Forwarded-For` (verify, section 5). 8. The Pages WebSocket pass-through is standard Workers
behaviour but is **unproven for this app until the post-deploy test in section 10 passes**.
If WebSockets through Pages fail, report it: the fallback is `VITE_API_ORIGIN` pointed at Render for the
WebSocket only, which needs `SameSite=None` and is weaker, so I will ask before switching.

## 9a. Cold-start verification (D-053) — owner procedure

Measures recovery from a real Render Free cold start through the public site. Read-only; it changes no data.
Do **not** open the Render URL, `/health/*` or the Render dashboard's service URL beforehand: any request
wakes the service.

1. Deploy the release with these changes and note its SHA.
2. Leave the whole site idle for **at least 20 minutes** (Render spins down after 15 idle minutes; the hourly
   Maintenance job at minute :07 also wakes it, so start the wait just after :07 and visit before the next :07).
   Close every UniVox tab.
3. Confirm it sleeps without waking it: Render dashboard > `univox-api` > Events/Logs should show the service
   spun down (or no requests since the last activity).
4. Open a private browser window, open DevTools > Network (keep "Preserve log" on), and note the clock time.
   Visit `https://univox-cmu.pages.dev/`.
5. Record:
   - T0 = page opened; T1 = "Getting UniVox ready…" first shown (if at all); T2 = carousel (or login page) shown.
   - Whether it continued **without** clicking Try again, and whether "We'll keep checking…" appeared.
   - In Network: the status of each `/api/v1/auth/me` and `/api/v1/health/ready` call (503 `upstream_unavailable`,
     503 `database_unavailable`, 502/504, (failed)), and the number of calls.
6. In the Render logs for the same minutes, record: the "start.sh" lines (whether a full `migrate` ran or only the
   check; any "database not ready (attempt n)" retries), the time Daphne logged "Listening", and the first request.
   Neon console > Monitoring: whether compute was suspended and when it became active.
7. Sign in (if you were signed in before, the session should still be valid), then repeat steps 2–6 once while
   signed in, to confirm the session is kept (no redirect to login) after the wake.
8. Pass criteria: the page reaches the carousel by itself within about 6½ minutes of T0 (100 s of retries
   plus up to 5 min of automatic probing), with no login redirect and no manual retry. Record actual T2 − T0.
   If it needed Try again or never loaded, send me the Network statuses and the Render log lines from step 6.

Do not record this as passed until it has been run; results go in `docs/INFRA_REFINEMENT_PROGRESS.md`.

## 10. Post-deployment acceptance checklist (all deferred, none claimed passed)

Use only **synthetic** membership records and accounts. Tick, date and note each item in `docs/PHASE7_EVIDENCE.md`.

**A. Platform smoke**
- [ ] `https://<pages>/` loads; deep link (e.g. `/login`) refreshes without 404; headers show CSP/HSTS.
- [ ] `/api/v1/health/live` and `/ready` return 200 through the Pages origin; HTTP redirects to HTTPS.
- [ ] Cold start after 20 min idle recovers; note the delay.
- [ ] Deploy workflow refuses a SHA with no green CI run on `main` and a SHA not on `main`; a green SHA deploys and
      `/health/live` `release` equals it; the Pages deployment shows the same commit hash.
- [ ] IP trust: send a login attempt directly to the onrender.com host with a forged `X-Forwarded-For` and
      `X-Univox-Client-IP`; throttling keys on your real address, not the forged one. Via Pages, rotating forged
      headers does not reset the 429.
- [ ] Cookies in the browser: `univox_session` HttpOnly+Secure, host = Pages origin.

**B. Accounts**
- [ ] Register with institutional email; OTP email arrives through Mailjet (may land in spam: accepted; the screen says to check spam/junk); wrong/expired/reused code rejected; resend cooldown.
- [ ] Non-institutional email rejected. Login, logout, session expiry. Password recovery end to end.
- [ ] OTP brute-force and login throttling return 429.

**C. Roles**
- [ ] Visitor: browse public surveys, cannot submit. Participant: carousel, profile, My Responses.
- [ ] Creator (assigned by admin): own organisation only. Administrator: memberships CSV import, organisations, roles, moderation, reports.

**D. Surveys**
- [ ] Create all five question types, preview, publish now, schedule (starts and closes by itself via Maintenance), close manually, admin removal with reason.
- [ ] Locked fields after first response; eligibility and restricted discovery.
- [ ] Cover upload, **redeploy/restart Render, cover still there** (persistence), cover access follows survey visibility.

**E. Participation and privacy**
- [ ] Submit, revise (where allowed), withdraw; no duplicate participation; results withheld below 5 respondents.
- [ ] Timing modes LIVE / AFTER_PARTICIPATION / AFTER_CLOSING and audience rules on REST and WebSocket.
- [ ] Public/private text and moderation.

**F. Real time**
- [ ] Two browsers: a submission updates the other's results within seconds over **WSS through the Pages origin**.
- [ ] Unauthorized or wrong-Origin socket refused; reconnect after Render spin-down/restart.

**G. GENES (only with owner authorisation for live calls)**
- [ ] Generate, regenerate, edit draft, save; the Render log names the provider that produced it (`provider=groq` expected); error paths show friendly messages with a retry countdown (limits: D-054, D-057).

**H. Operations**
- [ ] Maintenance workflow green hourly; a scheduled-start survey activates; retention run recorded (admin maintenance view).
- [ ] Binary-safe backup dump taken (`pg_restore --list` works) and restored into a throw-away DB. Rollback rehearsed once.
- [ ] Neon CU-hours and Render hours usage reviewed after a week against section 7.

**I. Quality**
- [ ] Mobile (360 px) and desktop checks; keyboard navigation; axe scan on the deployed site.
- [ ] Final backend regression (`pytest --cov`) and Playwright suite against local stack at the release commit.
