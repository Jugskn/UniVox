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
