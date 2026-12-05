# UniVox owner deployment checklist

Status at commit after `3814cec`: code is deployment-ready; **nothing is provisioned, pushed or deployed**.
Only the owner performs the steps below (account creation, secrets, push, first release). Free tiers only: never
enter a payment method. Details and rationale: `docs/DEPLOYMENT.md`. Never paste a secret into chat, a commit or an issue.

## 0. Remaining blockers (resolve first)

| # | Blocker | Why it blocks | What to do |
|---|---|---|---|
| B1 | ~~Email sender~~ **Resolved (2026-11-25):** Mailjet Free, verified Gmail sender, standalone delivery succeeded (landed in spam, accepted limitation). Application-integrated delivery is unverified until deployment. | OTP email. | Set the Mailjet variables in Render (section 6). |
| B2 | Private GitHub repository, push approval. | CI and deploy run there. | Section 1. |
| B3 | A mailbox on `@cmu.edu.ph` for the first administrator (the app only registers institutional addresses; no membership record is needed for the administrator). | Registration needs the OTP sent to that mailbox. | Use your own institutional address. |

## 1. GitHub (about 20 min)
1. *(Done: repository created and pushed, Windows x64 runner online.)* Create a **private** repository `UniVox`. Add the self-hosted runner (Settings > Actions > Runners). Expect: runner "Idle".
2. Tell the assistant to push (`git remote add origin ...; git push -u origin main`). Expect: CI starts and goes green on the runner (it must be online). Before the push the assistant should re-run the hygiene check (section 8).
3. Free-tier note: no environment reviewers and no branch protection on private Free repos; the deploy workflow's own SHA/CI check is the gate. Keep write access to yourself. 2,000 Actions minutes/month.

## 2. Generate secrets (PowerShell; copy each straight into the target, do not save to a file)
```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```
Run it **once per secret** (all different): `DJANGO_SECRET_KEY`, `UNIVOX_OTP_HASH_KEY`, `UNIVOX_PARTICIPATION_GUARD_KEY`, `UNIVOX_RESPONDENT_KEY_SECRET`, `UNIVOX_MAINTENANCE_TOKEN` (reused as GitHub `MAINTENANCE_TOKEN`), `UNIVOX_PROXY_SECRET` (reused as Pages `PROXY_SECRET`). Keep them in a password manager.

## 3. Neon (database)
1. Sign up (free, no card). Create project, region AWS **ap-southeast-1** (matches Render Singapore).
2. Copy the **direct (non-pooled)** connection string (host without `-pooler`), with `?sslmode=require`. Goes to Render `DATABASE_URL` only.
3. Expect: project shows 0 branches issues, compute "Idle" until first use. Limits: 100 CU-hours and 1 GB per project; scales to zero after 5 min.

## 4. Render (backend; free web service + free Key Value)
1. Sign up (free, GitHub login OK). New > Blueprint from the repo (`render.yaml`), or create the web service (Docker, `backend/Dockerfile`, context `backend`) and a Key Value instance `univox-redis` manually. Plan **Free** for both; **Auto-Deploy off**.
2. Enter the secret values when prompted (names and sources):

| Variable | Value / source |
|---|---|
| `DATABASE_URL` | Neon direct URL (step 3) |
| `DJANGO_ALLOWED_HOSTS` | `<service>.onrender.com` |
| `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS` | the Pages origin `https://<project>.pages.dev` (known after section 5; edit then) |
| `UNIVOX_PROXY_SECRET` | secret from section 2 (same as Pages `PROXY_SECRET`) |
| `DJANGO_SECRET_KEY`, `UNIVOX_OTP_HASH_KEY`, `UNIVOX_PARTICIPATION_GUARD_KEY`, `UNIVOX_RESPONDENT_KEY_SECRET` | section 2, all different |
| `UNIVOX_MAINTENANCE_TOKEN` | section 2 (same as GitHub `MAINTENANCE_TOKEN`) |
| `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`, `DEFAULT_FROM_EMAIL` | section 6 |
| `UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN` | `cmu.edu.ph` |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | optional (D-057); with both empty GENES reports unavailable. Order and models: `docs/DEPLOYMENT.md` 4.7 |
Preset by the blueprint: `DJANGO_SETTINGS_MODULE`, `REDIS_URL` (from the Key Value), `UNIVOX_NUM_PROXIES=1`, `DJANGO_DB_CONN_MAX_AGE=0`, cover backend, `EMAIL_BACKEND`.
3. Copy the **Deploy Hook** URL (Settings > Deploy Hook). It is a secret. Do not click Manual Deploy yet if Pages is not ready.
4. Expect after the first deploy: log shows migrations "OK" then Daphne listening; `https://<service>.onrender.com/api/v1/health/live` returns `{"status":"ok","release":"<sha>"}`. Limits: 750 h/month, sleeps after 15 min idle (about 1 min cold start), no SMTP ports, no shell, Key Value 25 MB without persistence.

## 5. Cloudflare Pages (frontend + same-origin proxy)
1. Sign up (free). Workers & Pages > Create > Pages > **Upload assets**, project name `univox`. (No Git integration, so nothing deploys automatically.)
2. Settings > Variables and Secrets (Production): `BACKEND_ORIGIN=https://<service>.onrender.com` (no path), `PROXY_SECRET` (Secret, section 2).
3. API token: My Profile > API Tokens > custom, Account > Cloudflare Pages > Edit. Note the Account ID.
4. First upload from your PC (see `docs/DEPLOYMENT.md` 4.4) or let the workflow do it. Expect: `https://univox.pages.dev` shows the app; `https://univox.pages.dev/api/v1/health/live` returns the same JSON as Render (proves proxy and secret wiring). Limit: 100,000 Function requests/day.
5. Return to Render and set the three origin variables to the Pages origin; redeploy.

## 6. Mailjet (email)
Free account (done), API key and secret key (Account settings > REST API > API key management), verified sender (done). In Render set `MAILJET_API_KEY`, `MAILJET_SECRET_KEY` and `DEFAULT_FROM_EMAIL` (the verified sender). Free: 200 emails/day, 6,000/month. Expect: after deploy, registering with your own institutional address delivers a code (likely in spam; the screen says to check spam/junk). Application-integrated delivery is unverified until then.

## 7. GitHub secrets and variables
Secrets: `RENDER_DEPLOY_HOOK_URL`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `MAINTENANCE_TOKEN`.
Variables: `PAGES_PROJECT=univox`, `PUBLIC_URL=https://univox.pages.dev`, **`BACKEND_URL=https://<service>.onrender.com`** (new: the workflow polls the backend directly, because on a first release the Pages proxy may not exist yet).
Dependency order: Neon -> Render (needs Neon URL, Key Value) -> Pages (needs Render host) -> Render origins (needs Pages host) -> GitHub (needs hook, token) -> release.

## 8. Before the first push (assistant, on request)
Hygiene audit already done at this commit, without printing values: `.env` is untracked and git-ignored; 377 tracked files; no private keys, API keys or token patterns in tracked files or in any commit; the only credential-shaped lines are placeholders in `.env.example` (local dev DB URL, 41 chars, commented) and `deploy/render.env.example`. `.gitignore` now also excludes `*.dump`, `backups/`, `*.sql.gz`, `*.pgdump`; mail files (`backend/var/`), media, `docker-data/` and `.coverage` were already excluded. **Suspected exposure: none in Git.** Credentials outside Git: your local `.env` (and old test containers) hold a Gemini key; it is not in the repository, but rotate it if it was ever pasted anywhere shared. No history rewrite needed.

## 9. First release and first administrator
1. Push to `main`; when CI is green the Deploy workflow starts automatically (D-052). Manual recovery: Actions > Deploy > Run workflow > paste `git rev-parse HEAD` of a `main` commit with green CI. Expect: checks pass, Render deploys that commit, backend `release` equals the SHA, Pages deploys, ready check passes.
2. Register your `@cmu.edu.ph` address on the site (OTP by email). **No circular dependency in code:** registration needs only the institutional domain and OTP, not a membership record or an administrator; the administrator role is then granted from your PC (`docs/DEPLOYMENT.md` 4.6, `grant_administrator`) against Neon, audited. A fresh database therefore initialises securely; the only external dependency is working email (B1). Do not open registration to others before this and the checklist below are done.
3. Import **synthetic** membership records for testing; real records only after acceptance.

## 9a. Independent administrator `univox.platform@gmail.com` (D-047)
Do this only after the commit containing `provision_administrator` has passed CI and been released (section 9 step 1), so Render serves the new login rule. No registration or OTP is involved; the Gmail inbox is never used by the system.
1. PowerShell, from the repo. Secrets live only in process variables; the local `.env` and local database are not touched (`--no-deps` starts no local services). `docker compose run` gives you a terminal, so the password prompt is hidden:
   ```powershell
   cd D:\Development\UniVox
   $env:NEON_URL = Read-Host "Neon direct URL"
   $env:PROD_OTP_KEY = Read-Host "UNIVOX_OTP_HASH_KEY"
   docker compose run --rm --no-deps -e DATABASE_URL=$env:NEON_URL -e UNIVOX_OTP_HASH_KEY=$env:PROD_OTP_KEY api python manage.py provision_administrator univox.platform@gmail.com --reason "Independent platform administrator"
   Remove-Item Env:NEON_URL, Env:PROD_OTP_KEY
   ```
   Type a long, unique password twice when asked (nothing is echoed). Expect `Provisioned administrator univox.platform@gmail.com.` Running it again prints `Already provisioned; nothing changed.` and never changes the password.
2. Verify on the live site: sign in at `/login` with that address; you land on `/admin`. Registering that address, or any non-`@cmu.edu.ph` address, on `/register` must still be refused.
3. **Password reset (forgotten or rotated):** same command plus `--reset-password`; it asks for the new password twice, ends all of that account's sessions, and is audited:
   ```powershell
   $env:NEON_URL = Read-Host "Neon direct URL"
   $env:PROD_OTP_KEY = Read-Host "UNIVOX_OTP_HASH_KEY"
   docker compose run --rm --no-deps -e DATABASE_URL=$env:NEON_URL -e UNIVOX_OTP_HASH_KEY=$env:PROD_OTP_KEY api python manage.py provision_administrator univox.platform@gmail.com --reason "Password rotation" --reset-password
   Remove-Item Env:NEON_URL, Env:PROD_OTP_KEY
   ```
4. Store the password in a password manager. Do not put it in GitHub, Render, `.env` or chat. "Forgot password?" on the site does not work for this account by design.

## 10. Post-deployment test sequence (run in this order; stop at the first failure)
1. `/api/v1/health/live` on Render and on Pages return the same `release` = deployed SHA.
2. `/api/v1/health/ready` (database up, redis up). Render deploy shows "Live" (probe passes).
3. OTP email arrives in inbox (not spam); register, login, logout; neutral response for an unknown email.
4. Cookies are `Secure`, `HttpOnly`, SameSite Lax, first-party on the Pages host; CSRF-protected POST works.
5. **WebSocket through Pages**: open a LIVE survey as two users; a submission updates the other within seconds; reconnect after Render sleep.
6. **Client IP**: five wrong logins from your browser trigger throttling; the same attempts directly against the Render host with a forged `X-Forwarded-For` are still throttled (not bypassed).
7. First administrator granted; admin UI works; CSV membership import (synthetic data).
8. Cover upload persists across a Render redeploy (database storage).
9. Maintenance: run "Maintenance" workflow manually, then confirm the scheduled run; unauthenticated call returns 404.
10. Backup and restore rehearsal (`docs/DEPLOYMENT.md` section 8: PowerShell-safe dump, `pg_restore --list`, throw-away restore).
11. Remaining manual acceptance from `docs/CHECKLIST.md` (eligibility, timing modes, revisions, moderation, accessibility, visual comparison).
Do not claim any item passed until it has been run on the deployed site.

## 11. Free-tier limits to remember
Render sleeps after 15 min (first request slow; WebSockets drop and reconnect); 750 h/month. Neon 100 CU-h and 1 GB. Pages Functions 100,000 requests/day. Mailjet 200 emails/day (6,000/month). GitHub Free private: 2,000 Actions minutes, no required reviewers. Live results are best-effort, not guaranteed uninterrupted.
