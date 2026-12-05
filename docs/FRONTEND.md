# UniVox frontend — architecture (Phase 4)

React single-page application in `frontend/`. It talks only to the Django API (`/api/v1/`)
and the results WebSocket (`/ws/v1/`). It holds no business rules of its own: the API
decides eligibility, results access, privacy suppression and every permission. Route guards
exist for usability only.

## Stack

| Concern | Choice | Why |
|---|---|---|
| Build, dev server | Vite 8 | Fast, simple proxy for `/api` and `/ws` |
| UI | React 19.3, TypeScript 5.9 strict | Approved stack (D-003); TS 5.9 because the OpenAPI type generator and typescript-eslint do not support 6/7 yet |
| Styling | Tailwind CSS 4.3 (tokens in `src/index.css`) | Approved stack |
| Routing | React Router 7.18 (data router, `useBlocker`, lazy routes) | Mature major version |
| Server state | TanStack Query 5 | Caching and invalidation for ordinary reads; **never** used for result figures |
| Forms | react-hook-form + zod (login), plain controlled state elsewhere | Small, typed |
| Icons, fonts | lucide-react; self-hosted Inter and Poppins (`@fontsource`) | No third-party font requests |
| Charts | none: CSS bars with visible values plus tables | No tooltip or hidden attribute can carry a suppressed figure |
| Tests | Vitest 5 + Testing Library (jsdom), Playwright 1.65 | Unit/component and real-browser E2E |
| Quality | ESLint 9 (+ jsx-a11y, react-hooks), Prettier | ESLint 9 because jsx-a11y does not support 10 |

## Layout

```
frontend/
  src/api/          client.ts (fetch, CSRF, errors), endpoints.ts (every call), types.ts,
                    schema.d.ts (generated from openapi/openapi.json: npm run gen:api)
  src/auth/         AuthProvider (session mirror, cache clearing), guards (routes, safe next)
  src/realtime/     ResultsSocket (WebSocket client: backoff, liveness, recovery)
  src/components/   brand (logo), layout (public and dashboard shells, user menu), ui
  src/features/     discovery, surveys, participation, results, account,
                    creator (lazy-loaded), admin (lazy-loaded), misc
  src/test/         fixtures, fetch mock, fake WebSocket
  e2e/              Playwright specs, global setup (isolated stack reset), helpers
```

## Routes

| Path | Who | Screen |
|---|---|---|
| `/` | everyone | Carousel (signed in: "Hi, name") |
| `/browse`, `/about` | everyone | Search and filters; about and methodology |
| `/surveys/:id` | everyone (API decides) | Detail, participation panel, results |
| `/surveys/:id/answer`, `/surveys/:id/revise` | signed in | Focused questionnaire |
| `/my-responses`, `/account` | signed in | Own surveys; profile, membership, accreditation requests (D-050: one pending/approved at a time; current request panel, confirmed withdrawal, history), withdrawal |
| `/login`, `/register`, `/forgot-password` | everyone | Auth flows |
| `/creator`, `/creator/surveys`, `/creator/surveys/new`, `/creator/surveys/:id`, `/creator/surveys/:id/results`, `/creator/results`, `/creator/organization` | creators | Surveyor workspace |
| `/admin/memberships` (D-051) | administrators | Roster totals, registration status and filter, CSV template, import preview → confirm (optional reviewed updates) → summary, recent imports |
| `/admin`, `/admin/surveys[/:id]`, `/admin/organizations[/:id]`, `/admin/accreditations`, `/admin/moderation`, `/admin/memberships`, `/admin/users`, `/admin/colleges`, `/admin/logs` | administrators | Administration |

## Authentication and CSRF (D-021)

- Session cookie only. No tokens, passwords, OTPs or responses in `localStorage` or
  `sessionStorage` (ESLint forbids both).
- Every request: `credentials: "include"`, `cache: "no-store"`. Unsafe methods send
  `X-CSRFToken` from the `csrftoken` cookie; if missing, `GET /auth/csrf` first. After login
  and logout the token is refreshed (login rotates it). A 403 whose message mentions CSRF is
  retried once with a fresh token; nothing else is retried automatically.
- `AuthProvider` blocks rendering until `GET /auth/me` answers, so no page fetches as the
  wrong identity. Login, logout, any 401 and any change to roles, organizations or
  membership remove every cached response. Query keys also include the account id.
- Post-login redirects accept only in-app relative paths (`safeNext`).

## Real-time results

`useLiveResults(surveyId, fetcher)` combines REST and the socket:

1. Load results over REST (the API re-authorizes every call).
2. Subscribe to `/ws/v1/surveys/{id}/results/` (one socket per results view).
3. On `subscribed` (connect, reconnect, `sync`): revalidate over REST.
4. On `results.changed` / `survey.changed` with `suppressed` not `false` or results not
   available: **clear the figures first**, then revalidate.
5. Every request has a sequence number; clearing bumps it, so a slower older response is
   discarded and can never bring back withheld figures.
6. Connection lost (not by us): clear, revalidate; show "Live updates interrupted";
   re-check over REST every 30 s while down; offline keeps figures hidden.
7. Close 4401: clear, refresh the session. 4403: clear, stop, show the REST state.
8. Reconnect: 1 s doubling to 30 s with 50–100 % jitter, at most 8 failures in a row, then
   "Live updates unavailable — Reconnect". `online` and returning to the tab retry at once.
   Liveness uses the documented `ping`/`pong` (25 s, 10 s timeout).
9. Unmount, navigation and identity change close the socket (code 1000).
10. **No avoidable requests (M4.20).** `resultsKnownDenial(survey, viewer)`
    (`features/results/access.ts`) uses only list fields (`results.timing/audience`,
    `viewer_eligibility`, `viewer_participation`) to recognise results the API is certain to
    refuse. Carousel cards and the survey page then make **no REST request and open no
    socket**, and show the explanation the refusal would carry. It never grants access and is
    never applied to creators or administrators (oversight depends on organization
    assignment); every other case is decided by the API as before.
11. **No connection churn.** The socket starts after a short delay (350 ms on carousel
    cards, 150 ms on the survey page), so paging quickly or React Strict Mode's
    mount/unmount/mount never opens a connection. A socket still CONNECTING when stopped is
    not `close()`d (which makes browsers log "WebSocket is closed before the connection is
    established"); it is detached and closes itself as soon as it opens.

### Expected browser messages

- `GET /api/v1/auth/me` → 401 for a visitor who is not signed in: the app's session probe.
  The browser always logs a failed request; the app handles it.
- Dev only: React Router's "No `HydrateFallback` element provided" (Vite terminal) and the
  React DevTools hint. Neither appears in a production build.
- A 403 `results_not_available` is now only seen where the client cannot know in advance
  (e.g. a creator opening a survey of another organization). The API contract is unchanged.

## Survey carousel (M4.23)

`features/discovery/Carousel.tsx` has two renderings chosen by a media query (`max-width: 767px`):

- **md and up (desktop)** — one live card, tilted neighbours at lg and up, arrow
  buttons, dots, Left/Right/Home/End. **Drag (D-049):** mouse, finger or pen drags the main
  card, which follows the pointer (`translate3d`, written to the DOM, no React render per move).
  A drag starts after 8 px of mostly horizontal movement (mostly vertical = page scroll, ignored);
  release past 60 px, or a flick faster than 0.45 px/ms past 20 px, moves one survey, otherwise
  the card springs back (260 ms; instant under reduced motion). The click that follows a drag is
  swallowed in the capture phase, so a drag never opens a survey; a still press does. The new card
  slides in from the side it came from (280 ms CSS keyframe, restarted on the same element so
  keyboard focus inside the carousel survives).
- **Phones: circular carousel (D-055).** One node per survey, all in the same grid cell, positioned by
  `slideOffset` (circular distance from the current index). Card width is `min(100% - 44px, 26rem)`, so about 14 px
  of each neighbour shows; with two surveys the second card waits on the side the finger came from, and with one
  there are no arrows or dots. Dragging uses the same pointer handlers as desktop (`touch-action: pan-y
  pinch-zoom`, the click after a drag is swallowed); positions, scale (`1 - 0.05·d`) and opacity (`1 - 0.2·d`) are
  written to the DOM and settle in 280 ms with `requestAnimationFrame` (instant under reduced motion).
  `overflow: clip` keeps the page from scrolling sideways. A `ResizeObserver` repaints after a resize or rotation.
- **Controls.** Previous/Next arrows flank the dots; tapping a visible neighbour edge centres it; Left/Right/Home/End
  work; changes are announced politely. A hint "Swipe left or right to explore surveys" sits under the dots.
  Non-current cards are `inert`.
- **Order and selection.** Newest publication first (`ordering=-published_at`). The visitor's current survey is kept
  by id across refreshes.
- **Requests.** Only the current card is `ActiveSurveyCard` (live results, subscription after the
  350 ms delay, known-denial short-circuit). Neighbours are `PeekSurveyCard`: the same card with
  no results hook, so no REST request and no socket for adjacent cards.

## Phone layout rules (D-055)

- Below 768 px every `input`, `select` and `textarea` is 16 px (`index.css`), so iOS does not zoom on focus.
- `Dialog` is limited to the dynamic viewport and scrolls its body; on very short screens the whole panel scrolls.
- Admin `Table` rows stack by container width (D-056) and take their value labels from the `head` prop.
- Buttons may wrap their label below 640 px; use `flex-wrap` on button rows.
- `e2e/mobile.spec.ts` checks overflow and field size at 320 and 390 px, dialogs and the drawer, and the carousel
  at 320, 360, 390 and 430 px.

## Responsive layout rules (D-056)

- Data tables adapt to the width of their own box, not the window: wrap them in a `@container` panel. Admin tables
  stack below 56rem (`.stack-table` in `index.css`, two or four aligned fields per row); creator survey tables below
  48rem.
- Phones: two metrics per row, filters two per line, survey lists as horizontal rows, compact panel padding.
- Create Survey: setup bar, then two columns from 1024 px (GENES brief and draft; manual form and next steps).
- The carousel keeps every dot on one line in a strip that scrolls to the current one and shows "n of total".
  The card is the viewport minus 44 px on phones.
- Sticky action bars only where there is something to act on (GENES draft; settings with unsaved changes).

## Creator preview (M4.21)

`features/creator/PreviewQuestionnaire.tsx` runs the participant's `QuestionField` and
`answers.ts` validation (one question at a time, required/optional rules, review). It is
labelled **Preview mode** in an amber note and a PREVIEW chip, ends with "Preview complete"
and has no submit call, idempotency key, storage or participation record: the only request
is the existing read-only `GET /creator/surveys/{id}/preview/`.

## Covers

`SurveyCover` shows the access-checked uploaded image, or one of three branded gradient
fallbacks (dotted grid, brand mark; stable per survey id). The demo seed cover is now an
illustrated image; before, it was a plain gradient, which is why "Campus life check-in"
looked empty.

## Privacy-sensitive rendering

- Suppressed survey or question: a notice only; no counts, percentages, zeros, chart
  elements, tooltips, `aria-*` values or table rows.
- Written answers: public excerpts only for `PUBLIC_AFTER_MODERATION` surveys; creators see
  D-038 redacted private text. Text is always rendered as text (no `dangerouslySetInnerHTML`,
  enforced by ESLint).
- Cover images load only from the access-checked API path (`safeApiUrl` refuses other
  origins and non-http schemes).
- No service worker; nothing protected is persisted.

## Commands (PowerShell, from `D:\Development\UniVox\frontend`)

```powershell
npm ci                 # install exactly the locked versions
npm run dev            # http://localhost:5173 (backend must run on 127.0.0.1:8000)
npm run lint; npm run format:check; npm run typecheck
npm test               # Vitest
npm run build          # production bundle in dist/
npm run e2e            # Playwright against the isolated univox-e2e stack (see README)
npm run gen:api        # regenerate src/api/schema.d.ts from openapi/openapi.json
```

`openapi/openapi.json` is a snapshot of `GET /api/v1/schema/?format=json`; refresh it when
the API changes, then run `npm run gen:api`.

## Configuration

`frontend/.env.example`: `UNIVOX_DEV_API_TARGET` and `UNIVOX_DEV_PORT` (dev proxy only) and
`VITE_API_ORIGIN` (build time; empty means same-origin, the planned production setup).
Never put secrets in `VITE_*` variables: they end up in public JavaScript.

## Cold-start recovery (D-048)

Render Free sleeps after 15 idle minutes. `api/recovery.ts` + `api/client.ts`:

- **Transient** = no response, a timed-out read, or an edge answer (502/503/504, Cloudflare
  520–524, the proxy's `upstream_unavailable`). Never 4xx or Django's own 500.
- **Reads (GET)** have a per-attempt timeout (30 s, never past the window). Queries retry
  transient failures with jittered backoff (≈1, 2, 4, 8, then every 10 s) inside **one shared
  100 s window** measured from the start of the first failed request; then they stop and show an
  error with **Try again**, which opens a fresh window (plus the bounded automatic resume, D-053). Other 5xx keep two retries;
  4xx never retry.
- **Writes** (login, OTP, submissions, publish, withdraw, ...) are never timed out or replayed
  (`mutations.retry: false`); a transient failure shows "UniVox is starting up or briefly
  unavailable".
- **Start-up gate.** `AuthProvider` holds every route (public and protected) behind one
  `/auth/me` query, so a cold start is one probe, not one per page. A fast backend shows the
  plain "Loading UniVox…"; after a failed attempt or 2.5 s the branded "Getting UniVox ready…"
  card explains the wake-up. A transient failure never reads as signed out: no `/login`
  redirect, and a failed background refetch keeps the known session. Only a real 401 ends it.
- `PageLoader` switches to the same message while a read is recovering; `ErrorState` offers
  Try again for transient errors even where a page passed no retry handler.
- WebSocket reconnection (`realtime/ResultsSocket.ts`) is unchanged.

### Additions (D-053)

- **`database_unavailable`** (Django's 503 when PostgreSQL cannot be reached, e.g. Neon waking) is
  transient like `upstream_unavailable`. Structured application errors on gateway statuses (GENES
  `genes_quota_exhausted`) still are not.
- A **2xx HTML page** on an API call (a host's loading page) is transient, never returned as data.
- **Automatic resume** (`api/resume.ts`): when a read gives up after the window, one shared probe
  (`GET /health/ready`, no cookies) runs every 20 s while the tab is visible, for at most 5 min, and
  immediately on tab-visible / `online`. On ready it resets the window and refetches only the
  *active* queries that failed transiently (one `/auth/me`, no storm). It never touches mutations.
  The failed start-up card says it keeps checking while the probe runs; Try again stays available.
- Pages proxy: a non-JSON 5xx from upstream becomes `upstream_unavailable` (503); every 5xx is
  `Cache-Control: no-store`; WebSocket 101 and all < 500 answers pass through untouched.

## Greeting hand (2026-11-26)

`components/ui/WavingHand.tsx` replaces the static emoji beside "Hi, name!" on the carousel page
(the only personalized greeting). A lucide `Hand` in `leaf-400` inside a button labelled "Wave
hello", outside the `<h1>` so the heading name stays "Hi, name!". One 1 s CSS wave
(`.greeting-wave`, pivot near the wrist, transform only, no layout shift) on first appearance;
replays on mouse hover, tap/click and Enter/Space, never while a wave is running; state is
per instance, so re-renders and data refreshes do not replay it. No motion under
`prefers-reduced-motion`. No requests, no dependency.

