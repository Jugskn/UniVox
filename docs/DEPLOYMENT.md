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
GitHub Actions: CI (self-hosted) ─success─> Deploy (Render hook + Pages direct upload)
GitHub Actions: Maintenance (GitHub-hosted, every 30 min) ─> POST /api/v1/maintenance/run/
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
| Render web service (free) | 750 instance-hours/month per workspace; **spins down after 15 min without inbound traffic**, ~1 min cold start; WebSocket connect or HTTP wakes it. No cron jobs, no pre-deploy command, no shell. | First request after idle is slow; live WebSockets drop at spin-down and the client reconnects. Migrations run at container start (`scripts/start.sh`). Admin bootstrap runs from your PC (section 4.6). |
| Render Key Value (free) | 25 MB, 50 connections, **no persistence**, data lost on restart/suspension. | Acceptable: it only holds throttle counters and in-flight notifications (D-022); never survey data. |
| Neon (free) | 100 CU-hours per project per month, 1 GB storage per project, scale-to-zero after 5 min (fixed), direct connections capped (105 usable), no overage billing: at the cap compute suspends / writes fail. | Keep the DB mostly asleep (health probe `/live` never touches it; maintenance every 30 min). Covers are stored in this database, so 1 GB is shared by data and images (about 1.5 MiB max each). |
| Brevo SMTP (free) | 300 emails/day, no credit card. | Alternative to Gmail SMTP; see section 6. |
| GitHub Actions | Free minutes; GitHub-hosted runners for the schedule. | The self-hosted runner runs CI and Deploy and may be offline; Maintenance does not depend on it. |

Not promised: uninterrupted real-time updates on the free tier (CLAUDE.md). While Render is
asleep nobody receives live updates; the first returning user wakes it.

## 3. What was prepared in the repository

| Area | Change |
|---|---|
| Startup | `backend/scripts/start.sh`: `migrate --noinput`, then Daphne on `$PORT`. `Dockerfile` prod stage uses it. |
| Settings | SMTP variables, `UNIVOX_MAINTENANCE_TOKEN`, `UNIVOX_DB_PRIVATE_NETWORK`; prod already enforces strong distinct secrets, explicit hosts, HTTPS redirect, HSTS, secure cookies. |
| Deploy checks | Now **Warnings** (CI fails on them): no Redis (`univox.W002`), local cover storage (`W001`), database without TLS (`W003`). |
| Covers | `apps.surveys.db_storage.DatabaseStorage` (table `surveys_storedfile`) set via `UNIVOX_COVER_STORAGE_BACKEND`. Still served only through the access-checked API view. |
| Email | `mailer` swallows provider failures (logs only the exception class), so an SMTP outage returns the same neutral 202 and cannot reveal whether an account exists. |
| Scheduling | `POST /api/v1/maintenance/run/` with `Authorization: Bearer <token>`; 404 for any failure, disabled when the token is unset, throttled. |
| Frontend | `frontend/functions/` proxy (+ unit tests), `public/_redirects` (SPA), `public/_headers` (CSP, HSTS, nosniff, frame denial). |
| CI/CD | `.github/workflows/deploy.yml` (only after CI success on `main`, only that commit, `production` environment), `maintenance.yml`. |
| Blueprint | `render.yaml` (free web + free Key Value, `autoDeploy: false`), `deploy/*.env.example`. |

## 4. OWNER steps, in order

### 4.1 GitHub (needed for CI/CD)
1. Create an empty **private** repository and add it as `origin`. Tell me when ready, or run
   `git remote add origin <url>; git push -u origin main` yourself (I will not push without your say-so).
2. Settings > Environments > New environment `production`; add yourself as **Required reviewer**.
3. Register the self-hosted runner (Settings > Actions > Runners) with Docker available, as in `docs/CI.md`.
4. Branch protection on `main`: require the `CI` checks.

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
   `python -c "import secrets; print(secrets.token_urlsafe(64))"` (five different values: Django secret,
   OTP key, participation key, respondent key, maintenance token). Store them in a password manager.
4. `DJANGO_ALLOWED_HOSTS` = the `*.onrender.com` host only. `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`,
   `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS` = the Pages origin (you learn it in 4.4; edit and redeploy after).
5. Service Settings > Deploy Hook: copy the URL (secret) for step 4.5. Auto-Deploy stays **Off**.
6. Do the first deploy by clicking **Manual Deploy** only after 4.4 exists (so the origins are right).

### 4.4 Cloudflare Pages (frontend)
1. Sign up at cloudflare.com (free). Workers & Pages > Create > Pages > **Upload assets** (direct upload,
   no Git integration, so Cloudflare can never auto-deploy an untested commit). Name it `univox`.
2. Settings > Variables and Secrets (Production): `BACKEND_ORIGIN=https://<your-render-host>`
   (`deploy/pages.env.example`).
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
`PUBLIC_URL=https://<project>.pages.dev`.

### 4.6 First administrator
Render's free plan has no shell, so grant the role from your PC against Neon (the URL is only in
the process environment for this one command):
1. Register your institutional address on the deployed site (OTP arrives by email, section 6).
2. ```powershell
   cd D:\Development\UniVox
   $env:NEON_URL = "<direct url>"
   docker compose run --rm --no-deps -e DATABASE_URL=$env:NEON_URL api python manage.py grant_administrator you@cmu.edu.ph --reason "Initial administrator"
   Remove-Item Env:NEON_URL
   ```
3. Import real membership records through the admin UI (CSV import). **Never use real membership
   records for testing**; use synthetic ones until acceptance is done.

### 4.7 Optional: GENES
Add `GEMINI_API_KEY` in Render. Free-tier Google may use prompts to improve products (D-040), the UI
already warns creators not to enter personal data, and per-creator throttling is 10/hour. No live call is
made until you authorise it. Keep `GEMINI_MODEL=gemini-3.5-flash-lite` unless `genes_model_unavailable` appears.

## 5. Security configuration summary

- **Cookies/CSRF:** session `HttpOnly`, `Secure`, `SameSite=Lax`; CSRF cookie readable by the SPA, header `X-CSRFToken`;
  `CSRF_TRUSTED_ORIGINS` = Pages origin (the proxy forwards the browser's `Origin`, while `Host` becomes the Render host).
- **CORS:** explicit allow-list (same Pages origin); with the proxy it is defence in depth.
- **WebSocket:** Origin must be in `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS`; authorization is per subscription (Phase 3).
- **Hosts/HTTPS:** `DJANGO_ALLOWED_HOSTS` explicit (prod refuses `*`), SSL redirect (health probes exempt), HSTS 1 year.
- **Secrets:** four distinct strong keys required at startup; prod refuses weak/placeholder values.
- **Client IP for throttles:** the Pages Function sets `X-Forwarded-For` from `CF-Connecting-IP` (client-supplied
  values are discarded) and `UNIVOX_NUM_PROXIES=2`. Known limit: someone calling the onrender.com host directly can
  spoof their IP and dodge only the per-IP limits; per-email and per-account limits still apply.
- **TLS to Neon:** `sslmode=require` (deploy check `W003`). Redis is on Render's private network (internal URL).
- **CSP:** `default-src 'self'`, no external scripts/fonts; `wss:` allowed for live results.

## 6. Email (D-020, decision needed: D-046)

Django's SMTP backend is configured by environment only (no new dependency). Without a domain you
own, mail "From" a free address that the provider does not authenticate lands in spam or is rejected
by DMARC. Options, both free:
1. **Gmail SMTP** (`smtp.gmail.com:587`, STARTTLS) with a dedicated sender account, 2-Step Verification and
   an **App Password**. Mail is authenticated by Google, so it delivers; ~500/day. OTP codes pass through
   that Gmail account, so use a dedicated account, not a personal one. *Recommended for the ITSD 85 pilot.*
2. **Brevo SMTP** (300/day, no card) with a verified single sender. Deliverability to the institutional
   domain is weaker without your own verified domain.
OTP/recovery codes are never logged; a provider outage returns the neutral response and a new code can be
requested after the 60 s cooldown. Verify real delivery to a synthetic institutional mailbox in acceptance.

## 7. Scheduling, retention and Neon compute budget (D-045)

Read endpoints derive survey state from timestamps, so correctness never depends on the scheduler; it
performs closures, result snapshots, notifications and retention. The Maintenance workflow runs at
:07 and :37 (every 30 min) and each call wakes Neon for about 5 minutes. Rough budget at the minimum 0.25 CU:
~40 % awake x 744 h x 0.25 CU ≈ 75 CU-h of the 100 CU-h, **before** user traffic. If the monthly allowance gets
tight, change the cron to hourly (`7 * * * *`) in `maintenance.yml`. Do not use keep-alive pings: they burn
Render and Neon hours. Retention runs once per day inside the same call (`retention_due`). Fallback if GitHub
Actions is unavailable: cron-job.org (free) calling the same URL with the same header, or run
`docker compose run ... python manage.py run_maintenance` from your PC with the Neon URL.

## 8. Backups, recovery, rollback, logging

- **Backups:** Neon free keeps only a short point-in-time restore window (check the dashboard for the current
  length). Take your own dump before acceptance, before each release, and weekly:
  ```powershell
  docker run --rm -e PGPASSWORD=<pw> postgres:17 pg_dump "host=<neon-host> dbname=neondb user=<user> sslmode=require" --format=custom > univox-$(Get-Date -Format yyyyMMdd).dump
  ```
  Store it off the repo, encrypted if it will leave your PC; dumps contain accounts and hashed codes.
  Restore test: `pg_restore` into a throw-away local Compose project, never over production first.
- **Rollback:** Render dashboard > Deploys > Rollback (previous image); Pages > Deployments > Rollback.
  Migrations are additive in Phase 7 (one new table); a rollback never needs a schema downgrade.
- **Recovery from Key Value loss:** nothing to recover; counters reset and WebSocket clients reconnect.
- **Logs:** Render log stream. The app logs request ids, no OTP codes, no email addresses, no answers.
- **Errors/monitoring:** free option: Render email alerts for failed deploys, plus the Maintenance workflow
  failing visibly in GitHub Actions. No third-party error tracker is added (would be a new service).

## 9. Known limitations and risks

1. Cold starts (~1 min) and dropped live connections at spin-down. 2. Pages Functions 100k requests/day.
3. Neon 100 CU-h and 1 GB shared by data and covers. 4. Key Value is volatile by design.
5. Free-tier terms can change; re-check before the defence. 6. Gmail/Brevo daily send caps.
7. Direct-onrender.com IP-spoof caveat (section 5). 8. The Pages WebSocket pass-through is standard Workers
behaviour but is **unproven for this app until the post-deploy test in section 10 passes**.
If WebSockets through Pages fail, report it: the fallback is `VITE_API_ORIGIN` pointed at Render for the
WebSocket only, which needs `SameSite=None` and is weaker, so I will ask before switching.

## 10. Post-deployment acceptance checklist (all deferred, none claimed passed)

Use only **synthetic** membership records and accounts. Tick, date and note each item in `docs/PHASE7_EVIDENCE.md`.

**A. Platform smoke**
- [ ] `https://<pages>/` loads; deep link (e.g. `/login`) refreshes without 404; headers show CSP/HSTS.
- [ ] `/api/v1/health/live` and `/ready` return 200 through the Pages origin; HTTP redirects to HTTPS.
- [ ] Cold start after 20 min idle recovers; note the delay.
- [ ] Deploy workflow ran only after a green CI; a failing CI run does not deploy.
- [ ] Cookies in the browser: `univox_session` HttpOnly+Secure, host = Pages origin.

**B. Accounts**
- [ ] Register with institutional email; OTP email arrives (inbox, not spam); wrong/expired/reused code rejected; resend cooldown.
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
- [ ] Generate, regenerate, edit draft, save; error paths (quota, bad key) show friendly messages; throttle 10/h.

**H. Operations**
- [ ] Maintenance workflow green; a scheduled-start survey activates; retention run recorded (admin maintenance view).
- [ ] Backup dump taken and restored into a throw-away DB. Rollback rehearsed once.
- [ ] Neon CU-hours and Render hours usage reviewed after a week.

**I. Quality**
- [ ] Mobile (360 px) and desktop checks; keyboard navigation; axe scan on the deployed site.
- [ ] Final backend regression (`pytest --cov`) and Playwright suite against local stack at the release commit.
