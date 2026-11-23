# UniVox — Phase 1 Milestone Checklist (Backend Foundation)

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
