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
| `/my-responses`, `/account` | signed in | Own surveys; profile, membership, accreditation requests, withdrawal |
| `/login`, `/register`, `/forgot-password` | everyone | Auth flows |
| `/creator`, `/creator/surveys`, `/creator/surveys/new`, `/creator/surveys/:id`, `/creator/surveys/:id/results`, `/creator/results`, `/creator/organization` | creators | Surveyor workspace |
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

- **md and up (desktop): unchanged** — one live card, tilted neighbours at lg and up, arrow
  buttons, dots, Left/Right/Home/End, optional pointer swipe on touch laptops.
- **Phones: native horizontal swipe.** A scroll-snap track (`snap-x snap-mandatory`,
  `snap-always` on every card, `overscroll-x-contain`): the card follows the finger, the browser
  snaps to exactly one card, vertical page scrolling is untouched, and the browser cancels the
  click that would follow a drag, so swiping never opens a survey while taps on a card, its
  button or its links do. Card width is `min(100vw - 44px, 26rem)` with 22 px edge padding and
  an 8 px gap, so **14 px of each neighbour** shows (276 px card at 320, 346 px at 390). The
  current card is the one nearest the track centre once scrolling has settled for 90 ms (never
  mid-drag; past the halfway point), so nothing is committed by a short drag. There are **no arrow
  buttons**; alternatives are the pagination dots, Left/Right/Home/End, and two visually hidden
  Previous/Next buttons for screen readers. Changes are announced politely. A hint "Swipe left
  or right to explore surveys" sits under the dots. Under `prefers-reduced-motion`
  programmatic moves (dots, keys) scroll instantly. Swiping stops at the first and last survey
  (no wrap); keyboard and the hidden buttons wrap, as on desktop.
- **Programmatic moves (dots, keys).** One card away scrolls smoothly; further jumps are
  instant, because Chrome stops a smooth scroll at the first intermediate `snap-always`
  card. While such a move is travelling, a pause is not treated as a decision (it resumes, up
  to three times); a touch or wheel cancels it. `scroll-snap-type` is never toggled. A
  `ResizeObserver` puts the track back on the current card after a resize or rotation, because
  the browser can otherwise re-snap to a stale card.
- Cards at the ends have a neighbour on one side only (first: right; last: left).
- **Requests.** Only the current card is `ActiveSurveyCard` (live results, subscription after the
  350 ms delay, known-denial short-circuit). Neighbours are `PeekSurveyCard`: the same card with
  no results hook, so no REST request and no socket for adjacent cards. The card swaps to the
  live version when the scroll settles.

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
