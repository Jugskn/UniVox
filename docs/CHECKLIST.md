# UniVox — Milestone Checklist (Phases 1–3: Backend; Phase 4: Frontend and Integration)

> The milestone titles are owner-approved (Phase 0). The tasks and acceptance criteria below
> are **proposed** and need owner review before each milestone starts.
> Rules for every milestone: implement only the approved scope, run the tests, report
> evidence and risks, **stop for review**, and **ask before committing**.
> Out of scope for Phase 1: frontend, AI model, survey response engine, cloud deployment,
> GitHub repository creation, and system-level installs.
> See `docs/DECISIONS.md` for the decisions referenced as D-xxx.

Legend: `[ ]` not started · `[~]` implemented and verified, awaiting owner acceptance ·
`[x]` done and owner-accepted

---

## M1.0 — Environment verification and local Git preparation `[~]`
**Tasks**
- [x] Read-only checks of Docker, Compose, WSL2, Git, Node, the PostgreSQL port and disk
      space (2026-11-23; results are in the session report).
- [x] Owner decides whether to keep the existing `.git`, `.gitignore`, `.gitattributes` and
      `.editorconfig` (Decision note N-1).
- [x] Confirm the repo-local line-ending config (`core.autocrlf=false`, `core.eol=lf`).
- [x] Confirm `.gitignore` excludes `.env*` (except `.env.example`), keys and local data.
- [x] Owner decides whether `CLAUDE.md`, `docs/` and `design-references/` go in the first
      commit.
- [x] Make the first commit only with owner approval.

**Evidence (2026-11-23):** hello-world OK; Compose v5.7.1; WSL `docker-desktop` v2;
Docker disk on D: (259 GB free); host 5432 is held by native PG17, so Compose uses 55432;
owner kept the Git files (N-1) and chose what goes in the first commit; D-021 approved.

**Acceptance criteria**
- `docker run --rm hello-world` succeeds; `docker compose version` reports v2+.
- `wsl -l -v` shows WSL version 2.
- `git status` is clean after the approved commit, and no secrets are tracked.
- The host-port plan avoids 5432 (native PG17 service).

## M1.1 — Django skeleton, Docker Compose, health checks, OpenAPI, test foundation `[~]`
**Tasks**
- [x] `backend/` Django 5.2 project on Python 3.13, with settings split for dev, test
      and prod, all read from the environment.
- [x] `.env.example` with placeholders only.
- [x] `docker-compose.yml`: `db` (postgres:17) and `api`, with the DB on a non-5432 host port
      or not exposed.
- [x] Liveness `/api/v1/health/live` and readiness `/api/v1/health/ready` (checks the DB).
- [x] OpenAPI schema and docs UI under `/api/v1/schema/`.
- [x] Consistent error-response contract, and a pagination default.
- [x] Test runner (pytest-django), coverage, lint/format (ruff), and dependency pinning.
- [x] Security baseline: `DEBUG` off by default, explicit `ALLOWED_HOSTS`, explicit CORS
      allow-list, secure-cookie settings for prod.

Evidence: `docker compose up -d --wait` → db and api healthy; `/health/ready` 200 with the DB up and 503 with the DB stopped (live check); schema validates with `--fail-on-warn`; ruff clean. Commit `4b827a8`.

**Acceptance criteria**
- `docker compose up` starts healthy services, and `/health/ready` returns 200 with the DB up
  and 503 with the DB down.
- The OpenAPI schema generates without warnings.
- The test suite runs in a container and passes, and lint passes.
- No secrets are in the repository.

## M1.2 — Accounts, OTP registration, password authentication, recovery `[~]`
**Prerequisite:** decide the authentication mechanism first (D-021).
**Tasks**
- [x] Custom user model with normalized, unique institutional email.
- [x] Exact `@cmu.edu.ph` domain validation.
- [x] Registration flow: request OTP → verify OTP → set password → account active.
- [x] OTP storage: hashed, purpose-scoped (register/recover), expiring, single-use, with
      limits on attempts and resends; uses a constant-time comparison.
- [x] Login and logout, with throttling, and password validation (Django validators).
- [x] Password recovery by OTP, which invalidates existing sessions and tokens on reset.
- [x] Enumeration-resistant responses for register, recover and login.
- [x] Mock email backend in development; email sending sits behind an interface.

Evidence: `tests/test_auth.py` (47 tests): domain, look-alike, subdomain and homoglyph rejection, OTP expiry, reuse, lockout, resend cap, ticket single-use, recovery ending old sessions, enumeration-neutral responses, CSRF on anonymous login, throttling. Commit `b44278b`.

**Acceptance criteria**
- Tests cover: wrong domain, look-alike and subdomain rejection, OTP expiry, reuse,
  brute-force lockout, resend limits, recovery, and the enumeration-neutral responses.
- Unverified users cannot log in.
- No plain-text OTP or password is stored or logged.

## M1.3 — Membership records, colleges, CSV import, synthetic data `[~]`
**Tasks**
- [x] `College` model and administrator-managed `MembershipRecord`: institutional email or
      ID, member type `STUDENT`/`FACULTY`, college, year level (students only), and status.
- [x] Link accounts to membership records. Eligibility reads only from records.
- [x] Admin CRUD API with filtering, sorting and pagination.
- [x] CSV import: validation, a dry-run preview, row-level error report, idempotent upsert,
      size and type limits, and formula-injection-safe handling.
- [x] Management command that generates synthetic demo data (fictional names and emails).

Evidence: `tests/test_memberships.py` (31 tests): idempotent CSV, dry run, malformed rows reported, formula injection, file limits, admin-only, self-declared attributes ignored. Commit `7d9608d`.

**Acceptance criteria**
- Self-declared attributes cannot change eligibility (tested).
- Importing the same CSV twice causes no duplicates or changes.
- Malformed rows are reported and skipped, not silently applied.
- Only administrators can import or edit records.

## M1.4 — Roles, permissions, audit logging `[~]`
**Tasks**
- [x] Roles: Participant, Survey Creator (scoped per organization), Administrator.
- [x] DRF permission classes and object-level checks, with deny-by-default.
- [x] Append-only `AuditEvent`: actor, action, target, timestamp, request metadata, and a
      minimal-PII payload.
- [x] Audit every admin and security-relevant action.
- [x] Admin endpoints to read the audit log, read-only and paginated.

Evidence: `tests/test_audit_roles.py` (14) and `tests/test_permission_matrix.py`: 55 endpoint rows × 4 roles = 220 cases, plus a route-completeness check; the DB trigger blocks UPDATE. Commit `9b086d8`.

**Acceptance criteria**
- A permission matrix test covers every Phase 1 endpoint × role (anonymous, participant,
  creator, admin).
- Audit events cannot be edited or deleted through the API.
- Role changes are audited.

## M1.5 — Organizations, accreditation requests, creator assignments `[~]`
**Tasks**
- [x] Models: `Organization`, `AccreditationRequest` (reference number, status, reviewer,
      reason, timestamps), and `OrganizationRepresentative` (role history with
      start and end dates).
- [x] A verified member submits a request. An admin approves or rejects it with a reason.
- [x] Admin assigns or revokes creator access. Revoking accreditation ends creator access.
- [x] Duplicate and pending-request constraints.

Evidence: `tests/test_organizations.py` (21 tests): lifecycle, no self-approval (API + DB), no self-assignment (API + DB), revocation ends access, history kept, re-accreditation, audits. Commit `127dfa6`.

**Acceptance criteria**
- Tests cover the request lifecycle, including no self-approval, no self-granted creator
  access, revocation effects, history kept, and every decision audited.

## M1.6 — Retention and account-withdrawal foundation `[~]`
**Tasks**
- [x] Retention policy configuration holding the D-013 defaults.
- [x] Idempotent cleanup management commands with `--dry-run` and summary output, for
      unverified accounts, expired OTPs and audit events older than 12 months.
- [x] Account withdrawal flow: confirm by password or OTP, deactivate and remove the
      account's PII, audit the event, and keep a non-reversible keyed participation-guard
      identifier so a re-registered account can be matched (D-012).
- [x] Hooks or stubs for the survey-dependent rules, which Phase 3 completes.

Evidence: `tests/test_privacy.py` (12 tests): dry run, idempotent second run, configurable policy, no startup cleanup, guard stable/keyed/non-reversible, withdrawal and re-registration, failing hook aborts. Commit `26076a0`.

**Acceptance criteria**
- Running each command twice gives the same result. A dry run changes nothing.
- No cleanup runs at application startup.
- A withdrawn and re-registered email maps to the same guard identifier, and the guard
  cannot be reversed to the email without the server secret (tested).

## M1.7 — Documentation and self-hosted CI workflow (no deployment) `[~]`
**Tasks**
- [x] `docs/API.md` (Phase 1 endpoints), a setup README for PowerShell users, and updates
      to `docs/DECISIONS.md`.
- [x] `.github/workflows/ci.yml` targeting `runs-on: self-hosted`: backend lint and tests in
      Docker, migration check (`makemigrations --check`), `manage.py check --deploy`
      against prod settings, and a dependency audit. No deploy steps.
- [x] Document runner setup and safety (private repo recommended for self-hosted runners).

Evidence: every workflow step was run locally with the workflow's commands in an isolated Compose project (hygiene, ruff, format, makemigrations, migrate, 357 tests at 94% coverage, OpenAPI, deploy checks, pip-audit: no known vulnerabilities).

**Acceptance criteria**
- The workflow file is valid and its steps run locally with the same commands.
- The workflow cannot run until a GitHub repo and runner exist, and the owner approves both.

## M1.8 — Final Phase 1 verification and test evidence `[~]`
**Tasks**
- [x] Full test suite with a coverage report, plus a fresh-clone `docker compose up` check.
- [x] Security review of auth, OTP, RBAC, CSV import and secrets.
- [x] Evidence summary: commands, outputs, coverage, and known risks.

Evidence: `docs/PHASE1_EVIDENCE.md`: 368 tests passed, 94% coverage; fresh clone healthy and
migrated on an empty database; security review fixed two issues (request-size cap,
production key validation); known risks R-1 to R-9.

**Acceptance criteria**
- All tests and lint pass. Migrations apply cleanly on an empty database.
- The evidence is recorded, and the owner signs off before Phase 2.


---

# Phase 2 — Survey management, publication, discovery and eligibility

> Authorized by the owner on 2026-11-23 to run M2.0–M2.10 continuously, with no review stop
> after each milestone. Local commits at verified milestones are authorized; nothing is
> pushed or deployed. Out of scope: participant answers, submissions, revisions,
> aggregates, push transport, text moderation (Phase 3), the React frontend, AI analysis and
> deployment. Evidence: `docs/PHASE2_EVIDENCE.md`.

## M2.0 — Baseline verification and architecture preparation `[~]`
- [x] Git status clean at start (`dfffef7`); Docker stack healthy; database ready.
- [x] Baseline suite: 368 passed, 94% coverage (re-run, not taken from Phase 1 notes).
- [x] D-023, D-024, D-025, D-027 and D-028 recorded as Approved, with history; Phase 2
      defaults and the new pending decision D-030 (production scheduler) recorded.
- [x] Pillow added to the hash-pinned locks (image-content validation).

**Acceptance:** baseline suite green before changes; decisions dated 2026-11-23; no
unrelated pending decision approved (D-020, D-022, D-026 and D-029 stay pending).

## M2.1 — Survey domain and database models `[~]`
- [x] `Survey` (UUID, organization, creator, title, description, language, cover metadata,
      lifecycle state and timestamps, eligibility, discoverability, results timing and
      audience, revision policy, text visibility), `SurveyEligibleCollege`, `Question`,
      `QuestionOption`, `SurveyRemoval`.
- [x] Database check constraints for lifecycle and timestamp consistency, eligibility,
      end-after-start, question-type configuration and non-empty prompts and labels; unique
      constraints for option labels (case-insensitive) and deferred unique positions.
- [x] Creation requires an active creator of an accredited organization, checked on the server.

**Acceptance:** invalid states are rejected by the database itself (tested); timezone-aware
timestamps; all transitions run under `select_for_update`.

## M2.2 — Questions and options `[~]`
- [x] Five types (D-024); required/optional; type-specific config; stable ids.
- [x] Atomic option replacement keeps ids and allows renaming onto a label already in use.
- [x] Validation: blank prompts, unknown types, options on non-choice types, duplicate
      labels, 2–20 options (at publication), selection limits, text length limits.

**Acceptance:** every invalid case in `test_survey_authoring.py` returns 400 and writes
nothing; the reorder commits under the deferred constraint (transactional test).

## M2.3 — Draft creation and editing `[~]`
- [x] Creator CRUD, questions CRUD, reorder, eligibility/results/revision settings, cover,
      preview, readiness. Other organizations' surveys 404. Administrators read only.
- [x] Substantive fields lock at publication; whitelisted edits only, audited.

**Acceptance:** drafts never in discovery; locked-field edits → 409 `survey_locked`;
audit events hold ids and field names, never content.

## M2.4 — Cover-image storage `[~]`
- [x] `STORAGES["covers"]` adapter; Docker-mounted `docker-data/media`; generated names.
- [x] MIME and content agreement, size (1.5 MiB), dimensions, pixel count, single frame,
      decompression-bomb guard, re-encoding (EXIF stripped), safe deletion after commit.
- [x] Served only through `GET /surveys/{id}/cover/` with access checks and safe headers;
      the 2 MiB request cap is unchanged; deploy check `univox.I001` for local storage.

**Acceptance:** malformed, spoofed, oversized, undersized, animated and SVG uploads rejected
with nothing stored; cover survives a container recreate (live check).

## M2.5 — Publication and lifecycle `[~]`
- [x] Readiness; immediate and scheduled publication; unschedule; manual close
      (creator or administrator, idempotent); administrative removal (terminal).
- [x] `run_survey_lifecycle` (dry run, idempotent, skip-locked); opt-in Compose
      `scheduler` profile; effective state derived from timestamps on every read.
- [x] D-028 removal record (survey id, time, category, previous state, retain-until);
      actor and note only in the 12-month audit log.
- [x] Reopen and restore explicitly deferred (documented).

**Acceptance:** every transition and every invalid transition tested; a second scheduler
run changes nothing; a survey that missed both start and end is caught up in one run.

## M2.6 — Discovery and eligibility `[~]`
- [x] List, detail, eligibility; active, scheduled and closed; organization, language and
      status filters; search; pagination; chronological order; eligibility indicators.
- [x] Reusable `evaluate_participation` service for Phase 3; visitors get
      `AUTHENTICATION_REQUIRED`, never `INELIGIBLE`.

**Acceptance:** drafts, removed surveys and ineligible `ELIGIBLE_ONLY` surveys are absent
and 404; no membership data or creator identity in responses; bounded query count.

## M2.7 — Results configuration and privacy foundation `[~]`
- [x] Independent timing and audience settings; `results_access` service; text release
      requires opt-in **and** moderation.

**Acceptance:** an audience × timing × viewer matrix is tested; no counts are computed.

## M2.8 — Administrative oversight `[~]`
- [x] Cross-organization list and detail (drafts included, read-only), remove, close,
      removal history; creators cannot remove or restore.

**Acceptance:** admin endpoints admin-only (matrix); audit stays append-only.

## M2.9 — API documentation and tests `[~]`
- [x] `docs/API.md` Phase 2 sections; OpenAPI schema validates with no warnings.
- [x] Permission matrix extended: 83 endpoint rows × 4 roles + route completeness.

## M2.10 — Final integration and verification `[~]`
- [x] All 20 verification items in `docs/PHASE2_EVIDENCE.md`.

## M2.11 — Behavioral decisions D-031 to D-033 (2026-11-24) `[~]`
- [x] D-031: `AFTER_PARTICIPATION` stays participant-only after closure, for every audience (tested).
- [x] D-032: revocation closes active surveys (`REVOKED`) and cancels scheduled ones (back to `DRAFT`) in the revocation transaction; idempotent; atomic (rollback tested); nothing marked `REMOVED`; cancelled surveys cannot activate or be published until re-accreditation.
- [x] D-033: `results_access` grants oversight to active creators and administrators for every timing × audience combination, flagged `oversight=True`; it never opens unopened surveys and never releases unmoderated text.

**Acceptance:** `tests/test_survey_revocation.py` (11) and the D-031/D-033 cases in `tests/test_results_policy.py` pass; full regression suite, Ruff, migration check and OpenAPI validation pass.


---

# Phase 3 — Participation, anonymous responses, privacy-preserving results, real-time updates

> Authorized by the owner on 2026-11-24 to run M3.0–M3.17 continuously without milestone
> stops. Local commits at verified milestones are authorized; nothing is pushed or deployed;
> Phase 4 is not started. Out of scope: the React frontend and the AI question-quality
> assistant. Evidence: `docs/PHASE3_EVIDENCE.md`.
>
> **Owner-accepted for progression on 2026-11-24, with one qualification.** The owner's
> independent test confirmed authentication, duplicate prevention, suppression below five
> and release at five, all four aggregation types, question-level suppression, WebSocket
> subscription, withdrawal notification and re-suppression, permanent withdrawal,
> revision, health and Git integrity. The release-specific WebSocket notice (4→5) was **not
> independently observed**: the owner's socket had disconnected before the fifth
> submission. That scenario was carried into Phase 4 browser testing (M4.11, passed).
> **Resolved (owner-reported, 2026-11-24):** the owner observed release at five
> respondents and automatic suppression after a withdrawal, through independent browser
> sessions.

## M3.0 — Baseline verification and decisions `[x]`
- [x] Git clean on `main` at `b6cd290`; Docker stack healthy; no uncommitted work.
- [x] Baseline suite re-run: 681 passed (see evidence for the coverage note).
- [x] D-022, D-026, D-029, D-030 recorded as Approved (2026-11-24) with history; D-034 added.
- [x] Phase 3 acceptance criteria below.

**Acceptance:** baseline green before changes; decisions dated 2026-11-24; superseded
"pending" entries kept as history; no unrelated decision approved.

## M3.1 — Participation data models `[x]`
- [x] `ParticipationGuard`, `Submission`, `SubmissionRevision`, `Answer`, `AnswerSelection`,
      `TextAnswer`, `AggregateSnapshot`, `TextModerationItem`, `SurveyDataRetention`;
      `MaintenanceRun`; `User.respondent_salt`; D-034 fields on `Survey`.
- [x] Constraints: one guard per (survey, guard); one submission per (survey, respondent key);
      withdrawal/severance/revision consistency; rating 1–5; one answer per question;
      unique selections; non-empty text; moderation state consistency.

**Acceptance:** no account id, email, IP or membership attribute next to answers (tested);
constraints rejected by the database itself (tested).

## M3.2 — Anonymous participation architecture `[x]`
- [x] Per-survey guard under `UNIVOX_PARTICIPATION_GUARD_KEY`; per-survey respondent key under
      the new `UNIVOX_RESPONDENT_KEY_SECRET` and a per-account salt; `*_PREVIOUS` rotation.
- [x] Production refuses weak or reused keys (four distinct secrets).

**Acceptance:** guards and keys differ per survey and from each other; a different secret
gives different values; rotation with `*_PREVIOUS` keeps matching; withdrawal plus
re-registration cannot answer again or reach old answers (tested).

## M3.3 — Answer validation and submission `[x]`
- [x] Five types; required/optional; ids; limits; duplicates; unknown and cross-survey
      questions; lifecycle; eligibility (membership record only); authentication; CSRF.
- [x] One transaction; validation before any write; errors keyed by question id.

**Acceptance:** 20 invalid-answer cases and 6 malformed payloads return 400 and store nothing.

## M3.4 — Duplicate prevention and concurrency `[x]`
- [x] Survey row lock + unique constraints; `Idempotency-Key` replay.
- [x] Real-thread tests: 4 simultaneous submits → exactly 1; submits racing a closure are
      never accepted after it, and the snapshot contains every accepted answer.

## M3.5 — Response revision `[x]`
- [x] Whole-questionnaire replacement; one respondent; revision number and day only.
- [x] Refused when disabled, closed, missing; old moderation items withdrawn.

## M3.6 — Response withdrawal `[x]`
- [x] Active: answers deleted, excluded, guard kept, idempotent.
- [x] Closed: snapshot frozen first and unchanged; answers deleted; link severed (D-027).
- [x] Account withdrawal: active excluded, closed severed (answers kept), public text withdrawn.

## M3.7 — Aggregation engine `[x]`
- [x] Single and multiple choice distributions, rating distribution/mean/median, respondent
      and per-question answered counts, text counts; methodology and basis notes.

**Acceptance:** exact counts and percentages for a 6-respondent fixture; revisions not
double-counted; no combined percentage; no breakdown fields.

## M3.8 — Small-group privacy (D-029) `[x]`
- [x] Survey-level and question-level threshold of five, for every viewer and every endpoint,
      WebSocket versions included; settings cannot lower it; no filters exist.

**Acceptance:** respondent counts 0, 1, 4, 5, 6 × visitor, member, creator, administrator,
creator endpoint and administrator endpoint: below five no number at all is released.

## M3.9 — Results timing and audience `[x]`
- [x] Every timing × audience; D-031 after closure; D-033 oversight; no results before
      opening; ended creators and revoked organizations lose oversight; removed surveys
      administrator-only. Access matrix in `docs/API.md`.

## M3.10 — Text moderation and privacy `[x]`
- [x] Deterministic screener (EN/FIL/CEB phrases); queue; approve with de-identified copy,
      confirmation and acknowledgement rules; reject; private text never public.

## M3.11 — Redis and Django Channels `[x]`
- [x] Redis 8 in Compose; Redis cache and channel layer from `REDIS_URL`; Daphne ASGI.
- [x] Session-authenticated WebSockets; origin allow-list; per-event re-authorization;
      data-free notifications; coalescing; safe group names; outage handling.

## M3.12 — Retention and scheduled maintenance `[x]`
- [x] `raw-text-responses`, `participation-records`, `maintenance-runs` tasks; archive
      reported only; D-034 drafts exempt; `run_maintenance` with advisory locks and run log.

## M3.13 — Administrative oversight `[x]`
- [x] Participation statistics (banded), activity list, moderation queue, maintenance runs,
      refused-attempt summary without identities.

## M3.14 — API integration `[x]`
- [x] 19 new endpoints under `/api/v1/` plus the WebSocket; permission matrix extended
      (102 rows × 4 roles); OpenAPI validates with no warnings; `docs/API.md` Phase 3.

## M3.15 — Synthetic demonstration data `[x]`
- [x] Eight Phase 3 demo surveys, twelve fictional respondents that cannot sign in; idempotent;
      never touches existing submissions; refuses production.

## M3.16 — Automated testing and security `[x]`
- [x] Full suite, coverage, Ruff, migrations, OpenAPI, deploy checks, pip-audit, hygiene.

## M3.17 — End-to-end verification `[x]`
- [x] Live walkthrough in an isolated Compose project with real Redis and WebSockets
      (`docs/PHASE3_EVIDENCE.md`).

## M3.18 — Final policy corrections (D-035 to D-039, 2026-11-24) `[x]`
- [x] D-035 guard verified: normalized institutional email is the authoritative identifier;
      an additional university-ID guard is stored when the record has an ID; legacy
      email-only guards keep working, nothing migrated or deleted.
- [x] D-036 results entitlements for `AFTER_PARTICIPATION` after record deletion: keyed,
      unlinked, deleted with the account, purged on expiry and removal, capped at the
      archive; **disabled (0 days) until the owner approves a retention period**.
- [x] D-037 administrator-only moderation: verified (no code change).
- [x] D-038 private text: redaction of identifiers and likely names; live text count must
      also reach five after closure; former, unrelated and administrator viewers refused.
- [x] D-039 exact `WITHDRAW` confirmation with a permanence warning.
- [x] D-034 reaffirmed; scheduled maintenance never deletes revocation-cancelled drafts.
- [x] Real-time privacy: `suppressed` flag on every push message (5→4 invalidation, no
      counts); `Cache-Control: no-store, private` and `Vary: Cookie` on results and text.

**Acceptance:** `tests/test_phase3_corrections.py` and the new realtime test pass; full
suite, Ruff, migration check, OpenAPI and E2E (46/46) pass; owner acceptance pending.

## M3.19 — D-036 retention activation (2026-11-24) `[x]`
- [x] `UNIVOX_RESULTS_ENTITLEMENT_RETENTION_DAYS = 1461` in settings, Compose and
      `.env.example`; expiry = archive end measured from closure, never from creation.
- [x] No entitlement without a recorded closure; late cleanup neither extends nor creates
      expired rows; historical, already-cleaned surveys get nothing restored.
- [x] Tests: approved default active, archive-bound expiry, leap years (2028→2032,
      2096→2100), late cleanup, historical surveys; withdrawal, removal, audience and
      threshold tests now run under the approved default. D-034 unchanged.

---

# Phase 4 — Frontend and backend integration

> Authorized by the owner on 2026-11-24 to run M4.0–M4.19 continuously, with local commits
> at verified milestones. Nothing is pushed or deployed. Out of scope: the AI
> question-quality assistant (now Phase 5, see note N-4), production email, storage and
> deployment. Evidence: `docs/PHASE4_EVIDENCE.md`; architecture: `docs/FRONTEND.md`.
> Status `[~]` = implemented and verified, owner acceptance pending.

## M4.0 — Baseline verification and Phase 3 acceptance record `[~]`
- [x] Git clean on `main` at `3d85f9f`; Docker stack (API, PostgreSQL, Redis) healthy.
- [x] Phase 3 recorded as owner-accepted for progression **with one qualification**: the
      release-specific WebSocket notice (4→5 respondents) was not observed by the owner,
      because the socket had disconnected. Not claimed as observed in Phase 3.
- [x] Phase numbering reconciled with the owner's instruction (note N-4).

## M4.1 — Frontend scaffolding and dependencies `[~]`
- [x] `frontend/`: Vite 8, React 19.3, TypeScript 5.9 (strict), Tailwind 4.3, React Router
      7.18, TanStack Query 5, react-hook-form + zod, lucide icons, Vitest 5 + Testing
      Library, Playwright 1.65, ESLint 9 + jsx-a11y, Prettier. Exact versions, npm lockfile,
      0 known vulnerabilities.

## M4.2 — Design system and responsive shells `[~]`
- [x] Tokens from `design-references/univox-interface.png`; original SVG mark and wordmark;
      photo-free blurred backdrop; dark glass participant shell; light dashboards with a
      dark green sidebar (drawer on small screens); skip link; visible focus.

## M4.3 — Typed API integration and error handling `[~]`
- [x] Types generated from the OpenAPI schema (`npm run gen:api`); one client with
      credentials, CSRF header from the cookie, a single safe retry after a CSRF refusal,
      normalized errors and field errors, 401 handling, no automatic retry of unsafe calls.

## M4.4 — Authentication and account management `[~]`
- [x] Login, registration (OTP, 60 s resend cooldown), password recovery, logout, session
      restoration, profile (display name only), read-only membership, accreditation
      requests, account withdrawal (`WITHDRAW` + password).
- [x] Protected caches dropped on login, logout, any 401 and privilege changes; the app
      waits for the session check before rendering (no fetches under the wrong identity).

## M4.5 — Landing page and carousel `[~]`
- [x] One main survey card, tilted neighbours on desktop, arrows, dots, swipe, keyboard
      (arrows, Home, End), polite announcements, loading/empty/error states, API default
      order (chronological by start). Live results preview on the main card only.

## M4.6 — Discovery and survey detail `[~]`
- [x] Browse with real parameters (search, status, language, ordering, pagination).
- [x] Detail with dates, eligibility, results rules, revision policy, privacy notice,
      methodology and every participation state from the API.

## M4.7 — Participant dashboard and eligibility `[~]`
- [x] Greeting, My Responses (from `viewer_participation` only), eligibility states.

## M4.8 — Answering and submission `[~]`
- [x] Focused one-question-at-a-time questionnaire with review step; all five types;
      validation mirroring the server; server field errors mapped back; Idempotency-Key
      reused on retry; unsaved-change guard; no draft-answer storage.

## M4.9 — Revision and withdrawal `[~]`
- [x] Revision prefilled from the current response (PUT); D-039 dialog (exact `WITHDRAW`)
      with D-027 open/closed explanation.

## M4.10 — Results and privacy states `[~]`
- [x] Bars + visible values (no tooltips), table alternatives, rating mean/median,
      multi-choice >100% note, moderated public text, unavailable reasons, methodology.
- [x] Withheld survey or question: notice only, no numbers anywhere in the DOM.

## M4.11 — Real-time integration `[~]`
- [x] Native WebSocket client: backoff 1→30 s with jitter, bounded attempts, 4401/4403
      terminal, offline/online and visibility recovery, documented ping/pong liveness.
- [x] Notices invalidate only; `suppressed !== false` clears figures before refetching;
      sequence guard against stale responses; connection loss clears and re-verifies.
- [x] **Release at five observed in a real browser** (Playwright, `e2e/realtime.spec.ts`).

## M4.12 — Creator dashboard `[~]`
- [x] Metrics from real counts, survey table, analytics list, organization and team.

## M4.13 — Survey builder and publication `[~]`
- [x] Draft creation; settings with locked fields after publication; colleges picker;
      cover upload; question editor (types, options, required, selection and length
      limits, keyboard reordering); readiness; preview; publish/schedule; unschedule;
      close; delete draft; creator results with D-038 redacted private text.
- [x] Backend: `GET /api/v1/creator/colleges/` (read-only, active creators), with tests.

## M4.14 — Administration: memberships and organizations `[~]`
- [x] Membership records (filters, CRUD, CSV import with dry run), colleges, users
      (grant/revoke administrator), accreditation review, organizations, creator
      assignment and ending, revocation with D-032 consequences.

## M4.15 — Administration: survey oversight and moderation `[~]`
- [x] Survey list/detail, banded participation, oversight results, close, removal with
      category; moderation queue (D-037) with highlighted findings and confirmations;
      reports (participation, refused attempts, removals, audit log, maintenance runs).

## M4.16 — Accessibility, responsiveness, visual refinement `[~]`
- [x] Screenshots at 1440×900 and 390×844 compared with the reference; fixes applied
      (carousel focus loss, chart layout, wording, overflow). No horizontal overflow on
      20 checked mobile routes.

## M4.17 — Frontend automated tests and security checks `[~]`
- [x] 79 Vitest tests; ESLint (incl. jsx-a11y, no raw HTML, no web storage); Prettier;
      `tsc`; production build; `npm audit` 0 vulnerabilities.

## M4.18 — Browser E2E and backend regression `[~]`
- [x] 12 Playwright tests (desktop + mobile) against the real backend in the isolated
      `univox-e2e` project, reset per run; backend 995 passed, 96% coverage; Ruff,
      migrations and OpenAPI clean.

## M4.20–M4.22 — Phase 4 refinement (2026-11-24) `[~]`
- [x] M4.20 console issues: known-denied results are not requested; socket connect delay;
      no close() of a connecting socket (see `docs/PHASE4_EVIDENCE.md` §9).
- [x] M4.21 interactive creator preview; branded cover fallbacks; mobile carousel width;
      full organization names; equal-height Browse tiles.
- [x] M4.22 verification: tests added; isolated `univox-e2e-r4` project for browser runs.
- [ ] Owner verification of the refinements. **Phase 4 stays "awaiting final owner
      acceptance".**

## M4.23 — Mobile swipe carousel (owner-approved design) `[~]`
- [x] Native horizontal scroll-snap track below 768 px: finger-following, one card per
      swipe, 14 px neighbour peeks, no arrow buttons, dots, swipe hint, reduced-motion,
      request-free neighbours; desktop unchanged.
- [x] Full backend regression with the standard 2 s coalescing: 995 passed, 96 %.
- [x] Unit, 22 Playwright tests (real touch input), screenshots in
      `docs/screenshots/phase4-carousel/`.
- [ ] Owner verification. **Phase 4 stays "awaiting final owner acceptance".**

## M4.19 — Documentation and acceptance preparation `[~]`
- [x] README (run, walkthrough), `docs/FRONTEND.md`, `docs/API.md`, `docs/DECISIONS.md`
      (N-4, Phase 4 defaults), `docs/PHASE4_EVIDENCE.md`, frontend CI job.
- [ ] Owner acceptance.

---

# Phase 5 - GENES (GenerateSurveys), AI survey drafting

> Authorized by the owner on 2026-11-24 to run M5.0-M5.4 continuously, with local commits at
> verified milestones. Nothing is pushed or deployed; no paid services; Phase 6 is not started.
> **Phase 4 is approved for progression.** Its final manual acceptance, extensive regression
> testing, debugging and noncritical UI refinements move to Phase 6.
> **Scope change (D-040):** the originally planned question-quality assistant is replaced by
> GENES. Question-quality assistance and single-question regeneration are optional future
> enhancements after all essential phases.
> Status `[~]` = implemented and verified, owner acceptance pending.

## M5.0 - Scope and decision record `[x]`
- [x] D-040 (GENES: Gemini free tier, backend only), Phase 4 progression, N-5 recorded.

## M5.1 - Backend: generation endpoint `[~]`
- [x] `POST /api/v1/creator/surveys/generate/` (`apps/surveys/genes.py`): active creators of an
      accredited organization only; returns an unsaved draft; persists nothing.
- [x] Gemini REST `generateContent` with structured JSON (response schema); key in the
      `x-goog-api-key` header, backend-only; configurable `GEMINI_MODEL`.
- [x] Strict validation of the output against the builder limits (types, options, selections,
      text lengths, control characters); bounded prompt (1500), questions (25, capped by the
      survey limit), output tokens, timeout (30 s) and retries (1, transient 5xx only).
- [x] Per-account throttle `genes_user` (10/hour); stable error codes for missing key, quota,
      model, timeout, provider and invalid-output failures; no key, prompt or provider text in
      logs or responses (only Google's status enum is logged).
- [x] Audit event `survey.genes_generated` (counts and model only).
- [x] OpenAPI, typed client, permission-matrix route; `.env.example` and Compose pass-through.
- [x] Tests: `backend/tests/test_genes.py` (61, mocked provider); test settings blank the key.

## M5.2 - Frontend: GENES in the creation flow `[~]`
- [x] "Start from scratch" / "Generate with GENES" choice; prompt, question count, language,
      audience; loading state; preview; Regenerate; Use this draft; actionable errors.
- [x] Accuracy and privacy notice. Accepting creates a NEW draft through the ordinary creator
      endpoints (rolled back if a question fails) and opens the builder; eligibility,
      schedule and publishing stay with the creator.
- [x] Tests: `CreateSurveyPage.test.tsx` (7).

## M5.3 - Verification and live smoke test `[~]`
- [x] Backend: ruff clean; `test_genes.py` 61 passed; permission matrix and authoring suites
      passed (541 across `test_genes`, `test_survey_authoring`, `test_permission_matrix`).
- [x] Frontend: lint, typecheck, 114 unit tests, production build, prettier all pass.
- [ ] **Live Gemini smoke test: root cause found and fixed; final live GENES run pending.**
      Evidence (2026-11-24): container config was correct (AQ-prefixed key accepted, header
      auth unchanged). A direct minimal `generateContent` returned 404 NOT_FOUND with Google's
      message "models/gemini-2.5-flash is no longer available to new users", so the cause was a
      retired model, not the application, URL, API version, key type or payload. `models.list`
      shows the current models. Fix: default model is now `gemini-3.5-flash-lite` (`.env`,
      `.env.example`, Compose, settings, docs). `gemini-flash-lite-latest` was tried first and
      returned 503 UNAVAILABLE (twice, after one retry), so it was not adopted. A direct request
      to `gemini-3.5-flash-lite` returned 200. Not yet done: one successful end-to-end GENES run
      with this model (the live-request allowance was used up; see the report).
      Operational note: Google retires models, so keep `GEMINI_MODEL` configurable and re-check
      `models.list` when GENES reports `genes_model_unavailable`.

- [x] **Timeout fix (2026-11-24, no live calls made).** The owner's browser test returned 504
      after 31.6 s: that is the backend provider timeout (`UNIVOX_GENES_TIMEOUT_SECONDS`, was
      30); the frontend sets no request timeout and Compose/Daphne add none. Changes: default
      60 s as ONE total deadline across attempts (the retry is skipped when under 5 s remain);
      `temperature` removed (deprecated on Gemini 3.x); shorter system prompt; optional
      `UNIVOX_GENES_THINKING_LEVEL` (`generationConfig.thinkingConfig.thinkingLevel`),
      unset by default because `gemini-3.5-flash-lite` already defaults to `minimal` per
      Google's docs and the REST casing is not documented clearly enough to send untested.
      Validation, throttle, privacy and error handling are unchanged. Tests: `test_genes.py` 63
      and permission matrix pass (480 together); ruff, frontend lint/typecheck/creator tests pass.
      If 60 s is still exceeded the model is slow or overloaded; a manual retest is needed.

## M5.4 - Documentation `[~]`
- [x] `docs/DECISIONS.md` (D-040, N-5), `docs/API.md`, README (setup, config), this checklist.
- [ ] Owner acceptance. Phase 5 stays "implemented, awaiting owner acceptance"; the live smoke
      test is an open item.

## Phase 6 - Integration, testing and hardening `[~]` (2026-11-24, owner approval pending)
- [x] D-041 recorded; isolated `univox-e2e-p6` stack; e2e Compose overlay no longer inherits the Gemini key.
- [x] Backend regression, coverage 96 %, ruff, migrations, OpenAPI, pip-audit; frontend lint, types, 114 unit tests, build, npm audit.
- [x] New Playwright specs: GENES (stubbed provider, 6) and axe accessibility scan (22 screens); contrast defect fixed.
- [ ] Live GENES generation: **unverified** (release qualification; procedure in `docs/PHASE6_EVIDENCE.md` section 10).
- [ ] Owner manual acceptance (`docs/PHASE6_EVIDENCE.md` section 11). Evidence: `docs/PHASE6_EVIDENCE.md`.


## Phase 7 - Deployment preparation `[~]` (2026-11-25; **not deployed**)
- [x] D-042 recorded: GENES live generation verified by the owner; Phase 6 approved; manual acceptance deferred to the deployed environment.
- [x] Provider limits verified from official pages (`docs/DEPLOYMENT.md` section 2).
- [x] Backend production readiness: migrate-on-start entrypoint, Mailjet HTTPS email backend (D-046, replaced Brevo), DB-backed persistent covers (D-044), token-protected maintenance trigger (D-045), deploy checks for Redis/cover storage/DB TLS now fail CI.
- [x] Frontend hosting: Pages Functions same-origin proxy with unit tests (D-043), SPA routing, security headers; production build, lint, types, format, audit pass.
- [x] Gated CI/CD design: `deploy.yml` (after CI success only), `maintenance.yml`, `render.yaml` with auto-deploy off.
- [x] Env templates and `docs/DEPLOYMENT.md` (owner steps, security summary, backups, rollback, acceptance checklist). Evidence: `docs/PHASE7_EVIDENCE.md`.
- [ ] **OWNER:** GitHub repo + push, Neon, Render, Cloudflare Pages, Mailjet credentials in Render (account and Gmail sender verified; integrated delivery unverified until deploy, D-046), secrets (`docs/DEPLOYMENT.md` section 4).
- [ ] Deploy, then run the consolidated post-deployment acceptance checklist (section 10). Nothing in it is claimed passed.
- [x] **Compatibility correction (2026-11-25):** Render Free SMTP block -> Mailjet HTTPS API (originally Brevo); GitHub Free reviewers/branch protection -> owner-triggered `workflow_dispatch` that verifies CI for the exact SHA and deploys that SHA to both hosts; hourly maintenance with corrected Neon budget; unspoofable client IP (proxy secret); binary-safe PowerShell backups; admin bootstrap with the production OTP key; Render health-host allowance. See `docs/PHASE7_EVIDENCE.md` section 7.
- [x] **Cold-start handling and carousel motion (2026-11-26, D-048/D-049):** bounded start-up recovery with branded wait screen and manual retry; carousel drag/interpolation/animated dots. Targeted Vitest suites, lint, types and build pass; Playwright check at 320/390/1440 against a mocked API. Not yet verified against a real Render cold start.
- [x] **Accreditation abuse prevention (2026-11-26, D-050):** one blocking request per account (lock + partial unique constraint, safe pre-check migration), confirmed withdrawal, per-account/IP submission throttle, account-page status panel. Backend tests incl. real concurrency; Vitest panel tests.
- [x] **Bulk membership management (2026-11-26, D-051):** additive import with NEW/UNCHANGED/UPDATE/INVALID/CONFLICT preview, reviewed updates, SHA-pinned confirmation, no silent reactivation, roster stats, registration status/filter, CSV template, import history from the audit log. No migration. Backend and Vitest tests pass.
- [x] **Greeting hand (2026-11-26):** interactive waving hand beside the carousel greeting; Vitest + Playwright check at 320/1440.

## Post-evaluation refinements `[~]` (2026-12-04; **not deployed**)
Made after the academic evaluation; its questionnaires, logs, workbooks and results are unchanged.
- [x] GENES configuration handling, error classification, allowances and cooldowns, required `options` in the
      provider schema, frontend failure states and countdown (D-054).
- [x] Newest-published-first carousel; circular phone carousel (D-055).
- [x] Phone layout pass over public, participant, creator and administrator screens.
- [ ] **OWNER:** check the Render GENES settings and logs (`docs/DEPLOYMENT.md` 4.7), push, deploy, then verify one
      production generation. The production GENES failure is not claimed fixed until then.

## Post-evaluation refinement 2: responsive layout (D-056, 2026-12-05)
- [x] Production release checked: `1ac515f`; D-054/D-055 were unmerged, not cached.
- [x] Responsive rules, Create Survey workspace and phone layouts implemented (frontend only).
- [ ] **OWNER:** merge and deploy, confirm `/api/v1/health/live` reports the merge commit, check on real phones.
- [ ] **OWNER:** after deploy, try GENES once and read the Render log line for the sanitised provider message.

## Post-evaluation refinement 3: GENES dual provider (D-057, 2026-12-05; **not deployed**)
- [x] Provider interface, Groq integration, automatic failover, per-provider cooldown and recovery.
- [x] Configuration templates, Compose and Render blueprint; privacy notice names both providers.
- [x] Mocked failure tests, full backend suite, focused frontend tests; live local generations
      (`docs/GENES_DUAL_PROVIDER_EVIDENCE.md`).
- [ ] **OWNER:** set the Render variables (`docs/DEPLOYMENT.md` 4.7), pull request, deploy, verify one production
      generation and its `provider=` log line. Groq from Render is unverified until then.
- [ ] **OWNER:** have a native Cebuano and Filipino speaker review sample Groq drafts.

## Final refinement: authentication pages and release preparation (D-058, 2026-12-05; **not deployed**)
- [x] Compact sign-in, registration and recovery pages; focused tests; lint, format, types, unit tests and build.
- [x] Full backend suite in an isolated stack; OpenAPI export regenerated.
- [ ] **OWNER:** push, pull request, CI, merge, deploy, then check sign-in, registration and recovery on the live site.
