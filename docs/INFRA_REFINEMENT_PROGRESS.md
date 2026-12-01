# Final infrastructure refinement — progress record (D-052, D-053)

Started 2026-12-01 from release `5b56ee9`. Scope: (1) automatic CI/CD deployment, (2) Render
cold-start reliability. D-052 and D-053 were accepted by the owner on 2026-12-01. **Production verification is still pending.**
Claude made one local commit at the owner's request; pushing and deploying are left to the owner.
Untracked `docs/requirements/`, `docs/screenshots/`, `scripts/screenshots/` are not touched.

## Findings

Confirmed means "read in source/config or seen in GitHub run logs". Hypothesis means "plausible,
needs Render/Neon logs or a real cold-start measurement".

| # | Finding | Status | Evidence |
|---|---------|--------|----------|
| F1 | Deploy is `workflow_dispatch` only; nothing runs after a green CI. | Confirmed | `.github/workflows/deploy.yml` |
| F2 | CI on `main` has `cancel-in-progress: true`, so CI runs on main finish in push order (an older run is cancelled by a newer push). | Confirmed | `.github/workflows/ci.yml` |
| F3 | Deploy runs on `ubuntu-latest` (GitHub-hosted, private repo on Free: 2,000 min/month). Recent deploys took 1–2 min; hourly Maintenance is about 720 billed min/month. Auto-deploy fits the allowance. CI stays on the self-hosted runner. | Confirmed | `gh run list`; repo is PRIVATE |
| F4 | `start.sh` runs a full `manage.py migrate` on **every** container start, including every wake from sleep. A no-op migrate still connects to Neon and emits `post_migrate` (content types, permissions for every app). Under `set -eu`, any database error while Neon is waking exits the container before Daphne binds the port, so Render restarts it and the wake takes longer. | Code path confirmed; that it happened in production is a hypothesis | `backend/scripts/start.sh`, `render.yaml` |
| F5 | No PostgreSQL `connect_timeout`. With `CONN_MAX_AGE=0` every request connects. A stalled connect can hang for the OS TCP limit (~2 min on Linux), longer than the frontend's 100 s window. | Confirmed (config); impact is a hypothesis | `config/settings/base.py` |
| F6 | A database connection failure inside an API view becomes a **structured** 500 `server_error`. The frontend treats structured errors as application errors: 2 quick retries (~3 s), then the start-up gate shows a permanent failure, even though Neon is only waking. | Confirmed | `apps/common/exceptions.py`, `frontend/src/api/errors.ts` (`isTransient`), `recovery.ts` (`shouldRetry`) |
| F7 | When the 100 s window ends, every query (including the `/auth/me` start-up gate) stops for good. Nothing resumes on its own while the tab stays open, so a wake longer than ~100 s leaves UniVox "inaccessible" until someone clicks Try again. | Confirmed | `recovery.ts`, `AuthProvider.tsx`, `Startup.tsx` |
| F8 | Render shows a loading page to *browsers* during spin-up (Render docs). If an API read ever got that HTML with a 2xx, `api()` would return the HTML string as data (the session check would then crash on `me.roles`). Whether Render serves it to proxied `Accept: application/json` requests is unknown. | Hypothesis (defensive guard added) | render.com/docs/free; `client.ts` `parse()` |
| F9 | The Pages proxy passes Render's own non-JSON 502/503/504 pages through unchanged, with whatever cache headers they carry. Only fetch exceptions became `upstream_unavailable` + `no-store`. | Confirmed | `frontend/functions/lib/proxy.js` |
| F10 | TanStack Query pauses retries while the tab is hidden (`focusManager.isFocused()`), and the `/auth/me` query refetches on focus. Returning to a tab resumes recovery. This is not a defect. | Confirmed | `@tanstack/query-core` 5.108 `retryer.js` |
| F11 | Redis already has 1 s socket timeouts and a circuit breaker. It is not a hard dependency of the REST API. | Confirmed, no change | `base.py`, `resilient_cache` |

Measured locally (isolated Compose, 2026-12-01): a no-op `migrate` ran 50 queries in 0.21 s, and
`migrate --check` ran 4 queries in 0.02 s. In-region Neon latency is about 1–2 ms, so the time saved per wake is
small (well under a second). The main backend gain is not crashing on a waking database.

Still open: the actual Render boot time (from container start to Daphne listening) and the Neon wake time. These need Render logs or the owner verification below.

## Changes (status)

- [x] CI/CD: `deploy.yml` also runs on `workflow_run` (CI completed); gated to success + push + main + same repo; deploys `workflow_run.head_sha`; stale-release guard; manual dispatch kept.
- [x] Backend: `start.sh` runs `migrate --check` first, does a full migrate only when needed, with bounded retries; `connect_timeout`; DB connection errors become 503 `database_unavailable`.
- [x] Proxy: non-JSON upstream 5xx are normalized to `upstream_unavailable` (503, `no-store`); 5xx always `no-store`; 101/WebSocket untouched.
- [x] Frontend: `database_unavailable` is transient; an HTML 2xx on an API read is transient; one shared resume probe after the window ends (every 20 s while visible, 5 min, also on `online`/visible), then refetch of errored transient queries; start-up copy.
- [x] Tests, docs, decisions (D-052, D-053 marked Proposed until the owner approves).

## Test results (2026-12-01, local, not production)

- Backend, isolated Compose project `univox-ci-local` (same steps as CI): ruff check and format clean;
  `makemigrations --check` no changes; migrate on an empty DB OK; **1162 passed**, coverage 95.89% (gate 90%);
  `check --deploy` against prod settings: no issues; OpenAPI `--validate --fail-on-warn` OK.
  New: `tests/test_cold_start.py` (503 `database_unavailable` + Retry-After, no driver detail leak, other errors
  stay 500, session lookup failure on `/auth/me` is 503 not 401, connect timeout set, start script order).
- `start.sh` exercised in the container: empty DB applied 31 migrations and then Daphne listened; the next boot
  ran no migration and went straight to "Listening"; an unreachable DB made 4 attempts (5/10/15 s) and exited 1.
- Frontend: lint, Prettier, `tsc` clean; **171 tests passed** (42 in api/ + proxy, including slow start,
  persistent failure with bounded probes, auto-resume, hidden tab, waking DB, HTML 2xx, genuine 401, no write
  replay, GENES 503, proxy normalization); `npm run build` OK.
- Workflows: actionlint 1.7.7 clean on `deploy.yml`, `ci.yml`, `maintenance.yml` (after the pre-commit review).

## Pre-commit safety review (2026-12-01)
- **Fixed:** workflow-level concurrency put *every* Deploy run in `deploy-production`, including runs whose job is
  skipped (PR CI, failed CI). GitHub keeps one pending run per group, so such a run could cancel a queued real
  deploy. Ineligible runs now use their own `deploy-skipped-<run_id>` group. Also fixed: unused loop variable (SC2034).
- **Exact commit:** job `if` requires `conclusion == success`, `event == push`, `head_branch == main`, same
  repository. SHA = `workflow_run.head_sha`, re-checked: checkout HEAD equals SHA, SHA is an ancestor of
  `origin/main`, and the API shows a successful CI push run for that SHA.
- **Untrusted PR code:** `workflow_run` executes the default-branch workflow file. PR runs (including from forks
  with a branch named `main`) fail the `event == push` and repository checks. Only commits already on `main` are
  checked out. Manual dispatch requires repository write access (unchanged).
- **Manual rollback:** dispatch skips the stale guard on purpose. A manual run that is waiting can replace an
  automatic run that is waiting (one pending run per group), and the reverse; a running deploy is never cancelled.
- **First push:** `workflow_run` workflows must exist on the default branch. The push that adds this trigger
  puts it on `main` before that push's CI completes, so the first green CI should start Deploy automatically.
  If it does not, run Deploy manually with that SHA. This is expected GitHub behaviour, but not yet observed.
- **Migrations:** `migrate --check` exits 0 only when no migration is unapplied. Pending migrations and connection
  errors both exit non-zero, and both lead to the full `migrate` (so the check never needs to tell them apart and
  can never skip a required migration). If the full migrate fails 4 times, the container exits and Daphne never starts.
- **Resume bounds:** probes at 20 s intervals and stops once 5 min have passed since it started (at most 15 probes,
  none while hidden). It stops at the first ready answer, then refetches only active queries in a transient error
  state. It restarts only when another read gives up later (each start has the same bound). Mutations use
  `retry: false` and are never touched by the probe.
- Not testable locally: the `workflow_run` trigger itself (runs only from the default branch on GitHub), and
  real Render/Neon cold starts. Both are covered by the owner steps below.

## Remaining (owner)
1. Review and approve D-052/D-053; commit and push (Claude has not committed).
2. First push to main: confirm Actions shows CI, then Deploy starting by itself with "Trigger: workflow_run".
3. Confirm the Render dashboard still has Auto-Deploy **off** and the Pages project still has **no Git integration**.
4. Run the cold-start procedure (DEPLOYMENT.md 9a) and record T2 − T0 here.

## Production verification (owner)
See `docs/DEPLOYMENT.md` section 9a "Cold-start verification (D-053)". Not yet performed.
