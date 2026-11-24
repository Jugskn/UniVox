# UniVox — Phase 6 evidence (integration, testing, hardening)

Date: 2026-11-24. Windows 11, Docker Desktop (WSL2), Node 24. Everything below was run in this
session. **Phase 6 is not declared accepted; that needs owner approval.** Phase 7 not started.

## 1. Owner decisions recorded (D-041)

Phases 0–3 accepted. Phase 4 approved for progression (manual acceptance deferred here).
Phase 5 GENES approved **with a qualification: live generation is unverified.** The last owner
browser test (`gemini-3.5-flash-lite`, 60 s deadline) returned upstream 503 UNAVAILABLE, mapped
to 502 after 13.85 s. Live GENES is **not** claimed as passed. Question-Quality Assistant remains
out of scope.

## 2. Environment and isolation

| Item | Result |
|---|---|
| Isolated stack | Compose project `univox-e2e-p6`: API 8300, DB 55436, frontend 5176, media/mail `docker-data/p6-*`; own DB and Redis volumes |
| Existing stacks | `univox-*` (dev/acceptance), `univox-e2e`, `univox-e2e-r4` untouched; nothing deleted; no volume removed except p6's own by the Playwright reset |
| Readiness | `/api/v1/health/ready` → `{"status":"ok","database":"up","redis":"up"}`; `manage.py check` clean; no pending migrations |
| Gemini key | **Defect found:** the e2e Compose overlay inherited `GEMINI_API_KEY` from `.env`, so the e2e containers held the real key (key length 53 inside the container). Fixed: `docker-compose.e2e.yml` forces it empty; p6 API verified at length 0; pytest also ran with length 0. Older `univox-e2e`/`univox-e2e-r4` containers started before the fix still hold the key until recreated; they were not used. Automated settings (`config.settings.test`) already blank it. |
| No live Gemini calls | None made. The provider is only reachable in automated tests through mocks; e2e GENES tests stub the browser→GENES route. |

## 3. Defects found and fixed

| # | Defect | Fix | Verified by |
|---|---|---|---|
| 1 | Real Gemini key reachable inside e2e containers (privacy/cost risk) | Empty override in `docker-compose.e2e.yml` | `echo` length 0 in container; e2e "no key → unavailable" test |
| 2 | **WCAG AA colour contrast**: white text on `leaf-600` (3.08:1; 3.58:1 for the `/90` nav items) on primary buttons, "Sign in/Create" CTAs, sidebar/user-menu active items, account page | Primary buttons, survey-card CTA, active nav items now `leaf-700` (≈4.6:1), hover `leaf-800` (new token). Same hue, one step darker; layout unchanged | New axe scan: 22 screens, 0 serious/critical |
| 3 | Flaky `test_notifications_are_coalesced` (failed once under CPU load while Playwright ran in parallel; 3/3 pass in isolation). Cause: 0.5 s coalescing window vs. sends spread under load | Wider timing margins only (1.5 s window; assertions unchanged) | `test_realtime.py` 34 passed |

No product code defect was found in the backend, privacy, or authorization paths.

## 4. Automated verification

| Check | Result |
|---|---|
| Backend `pytest --cov` (standard test settings) | **1062 tests**: 1061 passed + 1 timing flake (defect 3, fixed and re-run: 34/34 in the file) in 747 s |
| Coverage | **96 %** (5804 statements, 170 missed; `prod.py`/`dev.py` settings not exercised) |
| `ruff check` / `ruff format --check` | All checks passed / 161 files formatted |
| `makemigrations --check` | No changes |
| `spectacular --validate --fail-on-warn` | Passed |
| `pip-audit --strict` | No known vulnerabilities |
| Frontend lint / prettier / tsc | 0 problems / clean / 0 errors |
| Frontend unit tests | 19 files, **114 passed** |
| Production build | Passed |
| `npm audit` (all deps, incl. new dev dependency `@axe-core/playwright`) | 0 vulnerabilities |
| Playwright (desktop + mobile, real backend, p6 stack) | Baseline 27 passed + 1 test-script bug (fixture without session) fixed; new specs: GENES (6), accessibility (4). Final full run (after the contrast fix, reset p6 data): **32 passed, 0 failed, 11.1 min** (22 existing, 6 GENES, 4 accessibility) |

New Playwright specs: `e2e/genes.spec.ts` and `e2e/a11y.spec.ts`.

## 5. Workflows exercised (real backend, browser)

* **Visitor**: carousel, search, public results gating, protected redirects (`participant.spec`).
* **Participant**: OTP registration, login, eligibility states, all question types, duplicate
  prevention, revision, results timing/audience (`participant.spec`, `realtime.spec`).
* **Creator**: draft → question → settings → publish → locked → results withheld below five →
  close; accreditation request/review (`creator-admin.spec`).
* **Administrator**: accreditation review, text moderation, survey removal, all admin screens
  (axe scan).
* **GENES (stubbed provider)**: preview, regenerate, "Use this draft" creates a real **DRAFT**
  through ordinary endpoints, contents editable in the builder, survey is **not** public and
  not published; provider unavailable (502), quota (503), malformed output (502), timeout (504)
  show actionable messages with manual creation still available; unconfigured server reports
  "not configured".
* Backend GENES: 63 mocked tests (validation, bounded retry, total 60 s deadline, timeout,
  quota, malformed/oversized output, injection text as data, key only in header, no
  prompt/secret in logs, throttle, authorization, rollback on partial save).
  Frontend: rollback of a half-made draft (unit test "removes the half-made draft").

## 6. Security and privacy

Covered by the standing automated suites (all passed in this run): session/CSRF/CORS and
cookies, OTP limits, role and object-level permission matrix, cross-organization isolation,
eligibility, duplicate-participation DB constraints and concurrency, participation guards
separated from answers, five-respondent threshold and per-question suppression, entitlement
and withdrawal, WebSocket authorization/suppression, text redaction and moderation, cover
upload validation, rate limits, audit and retention. No control was weakened. `pip-audit` and
`npm audit` clean. Secrets: none printed or committed (`.env` ignored).

## 7. Responsive, accessibility, browser

* Playwright `mobile.spec` (Pixel 7 emulation; 320 px and 390 px carousel tests, no horizontal
  overflow, swipe/peek/snap/dots). The tap-after-swipe issue is covered: a swipe starting on a
  card button does not open the survey; a plain tap does (`mobile.spec` "a tap on a card's
  button opens the survey; a swipe that starts on it does not").
* axe-core (WCAG 2.0/2.1 A and AA) on 22 screens across all roles, desktop viewport.
* Engine: Chromium only. **Not verified**: Firefox/Safari, real iOS/Android devices, screen
  readers, full keyboard-only walkthrough of every dialog, axe at 320 px, automated visual
  comparison against `design-references/univox-interface.png`.

## 8. Final full Playwright run

**32 passed, 0 failed, 0 flaky, 11.1 min** on the isolated p6 stack (desktop + mobile projects).

## 9. Remaining limitations and blockers

* **Release blocker/qualification: live GENES generation is unverified** (Google 503 on last
  owner test). Do not repeatedly change code for transient provider errors.
* Performance: no separate load test was run; observed full backend suite and browser suite
  timings only. N+1 protection exists as query-count assertions in earlier phases. Not
  re-profiled in Phase 6.
* Old e2e containers (`univox-e2e`, `univox-e2e-r4`) hold the key until recreated.
* Free-tier hosting limits (Render sleep) are Phase 7 topics.

## 10. Owner-operated live GENES verification (when ready)

1. Confirm the key is in your local `.env` only and `GEMINI_MODEL=gemini-3.5-flash-lite`
   (`GET models` check optional). Recreate the dev `api` container so it reads `.env`.
2. Sign in as a creator in the dev/acceptance app → Create Survey → Generate with GENES.
3. Use a short prompt, 3–5 questions. Expect a preview in < 60 s.
4. Success criteria: preview shows valid questions; "Use this draft" opens the builder with a
   **Draft** survey; nothing is published; questions editable.
5. On 502/503/504 wait a few minutes and retry once or twice (free-tier 503 is transient). If
   it fails repeatedly, record the HTTP status/code shown and `docker compose logs api` line
   "GENES provider returned HTTP …" (no prompt or key is logged).
6. Record result in `docs/CHECKLIST.md` M5.3.

## 11. Owner manual acceptance checklist

- [ ] Participant: register/OTP, answer all five question types, revise, withdraw.
- [ ] Creator: build survey with cover upload, schedule, publish, close, view results.
- [ ] Admin: CSV import, accreditation, moderation, removal, audit log.
- [ ] Mobile phone: carousel swipe/tap, questionnaire, no sideways scrolling.
- [ ] Keyboard-only pass of login, questionnaire and builder; screen-reader spot check.
- [ ] Live GENES run (section 10).

## 12. Phase 7 readiness

Ready from an automated-quality standpoint (all suites green, no known vulnerabilities),
subject to owner acceptance and the GENES qualification above.

## 13. Local commits

See `git log` (Phase 6 commit referenced in the final report).
