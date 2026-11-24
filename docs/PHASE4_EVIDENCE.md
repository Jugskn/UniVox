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

## 8. Limitations (see also §9)

- Owner acceptance of Phase 4 is pending; nothing here claims it.
- E2E tests run locally, not yet in CI (need the stack and browsers; Phase 7).
- Unit-test line coverage is 46 %; admin list screens rely on the browser tests.
- My Responses lists only surveys the member can still discover.
- The main bundle is 186 kB gzipped; further splitting was not needed for local use.
- Render's free tier may sleep and drop sockets (unchanged, CLAUDE.md).
- No assistive-technology session (screen reader) was performed; accessibility rests on
  semantics, lint rules, keyboard tests and manual review.

## 9. Refinement round (M4.20–M4.22)

Status: **Phase 4 is still awaiting final owner acceptance.** Nothing below is owner-accepted.

### 9.1 Owner-reported acceptance (not independently re-run by the assistant)

The owner manually verified public, participant, creator and administrator workflows:
survey creation, all five question types, cover upload, publication, closure, revision and
administrative removal. The owner also observed results release at five respondents and
automatic suppression after a withdrawal through independent browser sessions. This
resolves the earlier Phase 3 qualification (release notice 4→5 not independently observed).
Mobile homepage was inspected at 390 × 844 by the owner.

### 9.2 Confirmed causes of the console messages (Chrome, localhost:5174)

1. **HTTP 403 from `client.ts`** — each carousel card mounts `useLiveResults`, which
   requests `GET /surveys/{id}/results/`. "Library hours preference" is
   `AFTER_PARTICIPATION` and "Engineering capstone readiness" has a restricted
   audience/eligibility, so the API correctly answered 403 `results_not_available`
   (`details.reason`: `after_participation` / `audience_restricted`). Behaviour was correct
   but the requests were avoidable: the survey list already carries `results.timing`,
   `results.audience`, `viewer_eligibility` and `viewer_participation`. No retry occurred
   (react-query does not retry 4xx; the hook does not retry), so this was one request per
   card view, not a loop.
2. **"WebSocket is closed before the connection is established"** — the carousel reuses one
   card component and only changes `survey.id`, so the hook's effect stopped the previous
   socket while it was still CONNECTING whenever the user paged quickly (and React Strict
   Mode's dev mount/unmount/mount does the same). Calling `close()` on a CONNECTING socket
   makes the browser print that warning. It was harmless to behaviour, and was churn.

### 9.3 Fixes

- `resultsKnownDenial` (new, mirrors `results_access`): known-denied cards and survey pages
  do no REST/WebSocket work and show the same explanation. Not applied to creators or
  administrators. **Backend authorization is unchanged**; the API still refuses (browser test
  "the API still refuses withheld results").
- `connectDelayMs` (350 ms cards / 150 ms page) so passed cards never connect; and
  `ResultsSocket` detaches and self-closes a CONNECTING socket instead of `close()`.
  Reconnect/backoff, session isolation, clear-before-refetch, stale-response guard and
  privacy suppression are untouched (existing tests pass; the realtime browser test still
  passes). React Strict Mode stays on; no console output is suppressed.
- Campus life check-in cover: the uploaded demo image itself was a plain two-tone gradient
  (`apps/surveys/demo.py`), so it was working as designed; the seed now draws an
  illustrated cover. Valid uploads render (browser test reads `naturalWidth`); fallbacks are
  branded (3 variants, stable per survey).
- Mobile carousel: arrows overlay the cover, so the card is full width (≥ 340 px at 390).
  Full organization names wrap. Smaller laptop heights: cover 176/208/192/224 px by
  breakpoint. Browse and My Responses tiles stretch to equal height per row.
- Creator "Preview": interactive, see `docs/FRONTEND.md`.
- Mobile management screens: no overflow at 320 and 390 for visitor, participant, creator
  and administrator key screens (browser test).

### 9.4 Regression tests added

- Vitest: `access.test.ts` (6), `useLiveResults` known-denial and connect-delay (2),
  `ResultsSocket` connecting-close (2), `PreviewQuestionnaire` (2, all five types, no fetch,
  no web storage), `SurveyCover` (3).
- Playwright `e2e/refinements.spec.ts` (7): no 403 and no WebSocket warning while paging the
  whole carousel as visitor and participant; API still 403; no request on a known-withheld
  page; preview makes no write request; 320/390 overflow; mobile card width.

### 9.5 Results

Frontend unit/component: **94 passed** (was 79). Playwright desktop **17 passed**, mobile
**2 passed** (isolated project). Type check, ESLint, Prettier: clean. Backend (`config.settings.test`, run inside the isolated r4 container): **994 passed, 1 failed**,
96 % coverage; the one failure, `test_notifications_are_coalesced`, is an artifact of the e2e
compose override `UNIVOX_RESULTS_NOTIFY_COALESCE_SECONDS=0` and passes with the default (2 s)
(`test_realtime.py` + `test_survey_admin.py`: 48 passed). A first run with the default
(non-test) settings also failed `test_subscription_fails_cleanly_when_the_layer_is_down`
because that container uses Redis: use the documented `config.settings.test`. Ruff check and
format clean (after wrapping the new demo skyline constant), no migration changes. A full
re-run on a standard (non-e2e) stack was not repeated after the Ruff-only change.
`npm audit`: 0 vulnerabilities. Screenshots: `docs/screenshots/phase4-refine/` (desktop and 390 px home,
Browse, creator dashboard and list).

### 9.6 Environment safety

The owner's `univox` (5173/8000) and `univox-e2e` (5174/8100) projects and volumes were not
reset, deleted or written. Browser runs used a new project `univox-e2e-r4` (API 8200, DB
55434, frontend 5175, `docker-data/e2e-r4-*`). `docker-compose.e2e.yml` and the Playwright
files now take `E2E_PROJECT`, `UNIVOX_E2E_API_PORT`, `UNIVOX_E2E_DB_PORT`,
`UNIVOX_E2E_FRONTEND_PORT`, `UNIVOX_E2E_DATA`; the reset guard accepts only `univox-e2e` or
`univox-e2e-<suffix>`. **Plain `npm run e2e` still resets `univox-e2e`, i.e. the owner's
acceptance data: set `E2E_PROJECT` and the ports first (or `E2E_SKIP_RESET=1`).**

### 9.7 Remaining limitations

- Creators opening another organization's survey can still see one 403 (client cannot know).
- Visitors always see the `auth/me` 401 in the console.
- The already-seeded owner databases keep their old plain-gradient cover until reseeded
  (not done: it would reset accounts). Uploading any image replaces it.
- No screen-reader session; no pixel-level comparison with the reference was claimed.

### 9.8 Owner verification steps (PowerShell, `D:\Development\UniVox\frontend`)

1. Refresh the app (the 5174 Vite server hot-reloads), open the Chrome console, load `/` and
   page through all cards: no 403 and no "WebSocket is closed" message.
2. Creator → a survey → **Preview**: answer all five types, see required-field blocking,
   review, finish; confirm no new response appears in results or My Responses.
3. Check `/`, `/browse` and creator/admin screens at 390 and 320 px (DevTools device mode).
4. Optional: `npm test`, `npm run lint`, `npm run typecheck`.

## 10. Mobile swipe carousel and final backend regression (M4.23)

Status: **Phase 4 is still awaiting final owner acceptance.**

### 10.1 What changed

Owner-approved design: below 768 px the carousel is a native horizontal scroll-snap track
(see `docs/FRONTEND.md`, "Survey carousel"). The card follows the finger and snaps one card
at a time; 14 px of each neighbour is visible (card = `min(100vw - 44px, 26rem)`: 276 px at
320, 346 px at 390); arrows are gone (screen-reader-only Previous/Next buttons remain);
dots, a "Swipe left or right to explore surveys" hint, keyboard and reduced-motion support
are kept. Only the current card is live (`ActiveSurveyCard`); neighbours are request-free
`PeekSurveyCard`s. Desktop (768 px and up) is unchanged.

Defects found and fixed while testing it:
1. A smooth programmatic scroll (a dot several cards away) stopped at an intermediate card;
   a settle handler then left the view and the index disagreeing. Now: instant jumps over
   more than one card, guarded one-card smooth moves with retry, touch cancels.
2. Chrome re-snapped to a stale card after a layout change (found by a full-page screenshot
   resizing the viewport). A `ResizeObserver` now re-centres the current card.

### 10.2 Backend regression (standard configuration)

Effective settings verified before the run: `DJANGO_SETTINGS_MODULE=config.settings.test`,
`UNIVOX_RESULTS_NOTIFY_COALESCE_SECONDS=2.0` passed to the container (the e2e compose value
`0` overridden). Note: `config.settings.test` itself sets `NOTIFY_COALESCE_SECONDS: 0.0`
for the global default, and `test_notifications_are_coalesced` sets its own value; the
earlier failure only occurred with the e2e container's environment and a different settings
module, and no test or production code was changed to accommodate it.

| Check | Result |
|---|---|
| `pytest --cov` | **995 passed**, 0 failed, 500 s, coverage **96 %** (5572 statements, 174 missed) |
| `ruff check .` / `ruff format --check .` | All checks passed / 159 files formatted |
| `makemigrations --check --dry-run` | No changes detected |
| `spectacular --validate --fail-on-warn` | Passed (exit 0) |

This supersedes the "994 passed, 1 failed" line in §9.5 (that run used the e2e overrides).

### 10.3 Frontend and browser results

- Vitest: **106 passed** (18 files; +12: 10 in `CarouselMobile.test.tsx`, covering swipe
  next/previous, settle thresholds, peeks, no arrows, vertical scrolling not captured, dots,
  reduced motion, tap not navigating, travel guard, desktop unchanged, `nearestSlide`).
- Playwright (isolated `univox-e2e-r4`, reset first): **22 passed** (17 desktop-project,
  5 mobile-project) in one run; the mobile carousel tests then passed 5/5 repeated runs. New
  mobile tests use real touch input (CDP `touchStart/touchMove/touchEnd`): @320 and @390
  swipe left/right, boundary at card 1, 12–16 px peek, card width, no visible arrow
  buttons, dots, vertical scroll over a card, only the current card requests results,
  fast swiping gives no 403 and no WebSocket warning; a swipe starting on a button does not
  open the survey; a tap does; desktop arrows and neighbours unchanged; no horizontal
  overflow at 320 and 390 for visitor, participant, creator and administrator screens.
- `tsc`, ESLint, Prettier, production build clean; `npm audit`: 0 vulnerabilities.
- Screenshots (inspected): `docs/screenshots/phase4-carousel/mobile-320-card1.png`,
  `mobile-320-card2.png`, `mobile-390-card1.png`, `mobile-390-card2.png`, `desktop.png`.

### 10.4 Limitations and caveats

- Synthetic-touch artifact (not confirmed as a product defect): in Chrome with CDP-synthesized
  flicks, a tap issued after several quick swipes plus a dot jump made the track advance two
  cards instead of opening the survey. A mouse click, a tap without prior flicks, and a tap
  after any further drag all behave correctly, so the browser tests tap on a fresh page. It was
  not reproduced with a real finger; please try "swipe several cards, tap a dot, tap the
  button" on a real phone or in DevTools device mode.
- The first card has no left peek and the last no right peek (nothing there to show).
- Swiping does not wrap around; keys, dots and the hidden buttons do.
- Test method: Chrome (Chromium) only; no iOS Safari or Firefox run; no screen-reader session.
- The `univox-e2e-r4` stack and a Vite server on port 5175 may still be running.
  Remove with the `down -v` command in the README only for the r4 project.
