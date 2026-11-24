# UniVox — Phase 4 verification evidence (M4.0–M4.19)

Date: 2026-11-24. Machine: Windows 11, Docker Desktop (WSL2), Node 24.21, npm 11.19.
Everything below was run in this session; nothing is copied from earlier reports.

## 1. Baseline (M4.0)

| Check | Result |
|---|---|
| Git | `main`, clean, HEAD `3d85f9f` |
| Services | `univox-api-1`, `univox-db-1`, `univox-redis-1` healthy; `/health/ready` → `{"status":"ok","database":"up","redis":"up"}` |
| Phase 3 | Recorded as owner-accepted for progression with the qualification that the release-specific notice (4→5) was not independently observed (`docs/CHECKLIST.md`) |

## 2. Backend regression (M4.18)

Run: `docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test api pytest --cov`
plus Ruff, migration check and OpenAPI validation.

| Check | Result |
|---|---|
| Tests | **995 passed** (985 baseline + 4 `test_creator_colleges.py` functions = 6 cases, + 4 matrix cases for the new route) in 441 s |
| Coverage | **96 %** (5561 statements, 174 missed) |
| `ruff check .` / `ruff format --check .` | All checks passed / 159 files already formatted |
| `makemigrations --check --dry-run` | No changes detected |
| `spectacular --validate --fail-on-warn` | Passed |

Backend change: `GET /api/v1/creator/colleges/` (see `docs/DECISIONS.md`, Phase 4
defaults). No model change, no migration, no change to any existing endpoint.

## 3. Frontend quality checks (M4.17)

| Check | Command | Result |
|---|---|---|
| Lint (incl. jsx-a11y, no raw HTML, no web storage, no console.log) | `npm run lint` | 0 problems |
| Formatting | `npm run format:check` | All files formatted |
| Types (strict) | `npm run typecheck` | 0 errors |
| Unit and component tests | `npm test` | **14 files, 79 tests passed** |
| Production build | `npm run build` | Passed. Main bundle 611.6 kB (186.2 kB gzip); CSS 65.2 kB (11.9 kB gzip); creator and admin pages in separate lazy chunks (7–33 kB each) |
| Dependency audit | `npm audit` (all and `--omit=dev`) | 0 vulnerabilities |
| Same steps in Linux (`node:24-slim`, as in the new CI job) | see `.github/workflows/ci.yml` | All passed |
| Repository hygiene | `python scripts/ci/check_repo_hygiene.py` | Passed |

Line coverage of `src/` by unit tests: 46 %. The remaining screens (mostly admin lists)
are exercised by the browser tests in section 4.

Tests cover: socket backoff, bounded attempts, terminal codes, offline/online, ping
timeout, message validation, the `undefined`-option regression; live results (clear on
suppression before refetch, stale-response guard, release refetch, loss of connection,
4401, unavailable reasons, identity change, unmount); answer validation for all five types
and server-error mapping; eligibility states; API client CSRF, retry and 401 handling;
safe redirects; results rendering with no figures in the DOM when withheld; D-039 dialog;
questionnaire submit, duplicate, validation and idempotent retry; carousel buttons, keys,
dots and swipe; login, session restoration, guards, logout cache clearing; survey builder
readiness, publish, reorder and locking; moderation confirmation, refusal and rejection;
survey detail participation states.

## 4. Browser end-to-end tests (M4.18)

Real Chromium against the real Django + PostgreSQL + Redis stack, through the Vite proxy.
Isolated Compose project `univox-e2e` (`docker-compose.e2e.yml`: API 127.0.0.1:8100, DB
55433, own volume, `docker-data/e2e-mail`, `docker-data/e2e-media`), reset with
`down -v` **of that project only** and reseeded before the run. The development stack was
untouched (still healthy afterwards).

Command: `npx playwright test` → **12 passed (3.2 min)**.

| Spec | Scenario | Result |
|---|---|---|
| realtime | **4 respondents withheld → 5th submits while the viewer is connected → `results.changed` with `suppressed: false` received → results shown without reload (count 5)** | **Passed** |
| realtime | Withdrawal (typed `WITHDRAW`) → `suppressed: true` received → figures removed from the DOM; withdrawn member cannot answer again | Passed |
| realtime | Controlled interruption (server-side close 1012) → "reconnecting" → reconnected → REST resync | Passed |
| realtime | In-app navigation closes the socket; logout closes it and clears figures; visitor then refused (`CREATORS_AND_ADMINS`) | Passed |
| participant | Visitor carousel (buttons, keyboard), search, detail | Passed |
| participant | Login, ineligible survey, submission, duplicate refused (409), revision (count 1), My Responses | Passed |
| participant | Timing and audience: `AFTER_CLOSING` + eligible members, organization-only, after participation | Passed |
| participant | Registration: non-institutional email refused, OTP from mocked mail, resend cooldown, account, sign in | Passed |
| participant | Participant blocked from `/admin` and `/creator` in the UI and 403 from both APIs | Passed |
| creator-admin | Draft → question → settings → readiness → publish → withheld results → close | Passed |
| creator-admin | Accreditation request → admin approval → creator assignment → creator access → revocation → access lost | Passed |
| creator-admin | Moderation approval with de-identified copy; survey removal; removal history; audit log | Passed |
| mobile (Pixel 7) | Carousel one card, swipe, arrows, menu | Passed |
| mobile | No horizontal overflow on 20 routes for visitor, participant, creator, administrator | Passed |

**The release-specific WebSocket notification that was not observed in Phase 3 passed in
an actual browser.** This is automated verification, not owner observation.

## 5. Defects found and fixed during verification

| Found by | Defect | Fix |
|---|---|---|
| Browser | Live updates never connected: an explicit `createSocket: undefined` overrode the default factory | Undefined options ignored; regression test |
| Unit test | After sign-out the header still showed the user: `queryClient.clear()` orphaned the session query's observers | Set the session, then remove other queries; test |
| Unit test | Pages fetched once as visitor and again as the user while the session loaded | Provider renders nothing until `/auth/me` answers |
| Unit test | Keyboard focus lost after the first arrow key in the carousel (slide re-keyed) | Slide element kept; focus stays |
| Browser | "Settings saved." never shown (form remounted on save) | Form keyed by survey id; values resynced |
| Screenshots | Admin activity bars collapsed; "1 questions"; truncated organization names on phones; "– —" dates; backdrop not covering long pages | Fixed |

## 6. Visual verification (M4.16)

Screenshots (synthetic data) in `docs/evidence/phase4/`, captured with Chromium at
1440×900 (`desktop_*`) and 390×844 (`mobile_*`): landing carousel, login, survey detail
with released results, questionnaire, My Responses, creator dashboard, survey builder,
creator results, admin dashboard, moderation, admin survey list.

Compared with `design-references/univox-interface.png`: matching wordmark treatment (white
"Uni", green "Vox", speech-bubble chart mark), dark-green glass over a blurred backdrop,
single main card with tilted neighbours, status and date pills, option bars with
percentages, organization footer with "Accredited Organization", dots, round arrows;
light dashboards with dark green sidebar, metric cards with tinted icons, table with
results-mode and status pills; admin recent actions and activity chart. Deliberate
differences: no campus photograph (none authorized), no notification bell (no
notification API), no "Contact" page (no contact data), "Avg. Participation" and total
response metrics omitted (no privacy-safe source); the reference's "Settings" entry maps
to Colleges. Not pixel-perfect and not claimed to be.

## 7. Security and privacy review (frontend surface)

- No secrets in the bundle; `VITE_API_ORIGIN` empty (same-origin). No credentials, OTPs,
  tickets or answers in web storage; tickets and codes live in component state only.
- No `dangerouslySetInnerHTML` (lint rule); moderation highlights are built from text
  slices. Cover URLs restricted to the API path.
- Results never enter the query cache; `Cache-Control: no-store` responses are fetched with
  `cache: "no-store"`. Stale-response guard and clear-before-refetch verified by tests.
- Only `console.warn`/`console.error` allowed by lint; the app logs nothing sensitive.
- CSRF on every unsafe call; no wildcard origins; WebSocket uses the session cookie and the
  allowed Origin through the same-origin proxy.

## 8. Limitations

- Owner acceptance of Phase 4 is pending; nothing here claims it.
- E2E tests run locally, not yet in CI (need the stack and browsers; Phase 7).
- Unit-test line coverage is 46 %; admin list screens rely on the browser tests.
- My Responses lists only surveys the member can still discover.
- The main bundle is 186 kB gzipped; further splitting was not needed for local use.
- Render's free tier may sleep and drop sockets (unchanged, CLAUDE.md).
- No assistive-technology session (screen reader) was performed; accessibility rests on
  semantics, lint rules, keyboard tests and manual review.
