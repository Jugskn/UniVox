# UniVox — Phase 1 verification evidence (M1.8)

Date: 2026-11-23. Environment: Windows 11, Docker Desktop 29.9.3 (WSL2), Compose v5.7.1;
containers run Python 3.13.18, Django 5.2.19, DRF 3.18.3 and PostgreSQL 17.
Status: **implemented and verified; awaiting owner sign-off before Phase 2.**

## 1. Results

| Check | Command (inside the `api` container) | Result |
|---|---|---|
| Test suite + coverage | `pytest --cov` | **368 passed**, 0 failed; **94% coverage** (statements + branches) |
| Lint / format | `ruff check .` / `ruff format --check .` | clean / 87 files formatted |
| Migrations current | `manage.py makemigrations --check --dry-run` | No changes detected |
| Migrations on empty DB | fresh Compose project and volume | all 21 migrations applied OK |
| OpenAPI | `manage.py spectacular --validate --fail-on-warn` | 0 warnings, 0 errors |
| Deploy checks | `sh scripts/deploy_check.sh` (`config.settings.prod`) | no issues (HSTS preload deliberately silenced) |
| Dependencies | `pip-audit --strict` | no known vulnerabilities |
| Secret scan | `python scripts/ci/check_repo_hygiene.py` | passed |
| Fresh clone | `git clone` → `docker compose up -d --build --wait` (ports 8001/55433) | db + api healthy; `/health/live` 200, `/health/ready` 200 |
| Readiness with DB down | `docker compose stop db` → `GET /health/ready` | 503 `{"status":"unavailable"}`; 200 again after `start db` |
| Manual walkthrough | README PowerShell flow on the fresh clone | registration via mocked-email OTP, login, `/auth/me`, admin audit list; participant → admin endpoint 403; POST without CSRF 403 |

### Tests by area

| File | Tests | Covers |
|---|---|---|
| `test_foundation.py` | 11 | health 200/503, error contract, deny-by-default, OpenAPI, CORS allow-list, security baseline |
| `test_auth.py` | 47 | domain, look-alike and homoglyph rejection; OTP expiry, reuse, lockout, cooldown and cap; ticket single-use and expiry; cross-purpose tickets; enumeration-neutral register, recovery and login; recovery ends sessions; CSRF on anonymous login; throttles; self-declared attributes ignored |
| `test_memberships.py` | 31 | college/record CRUD and audit; validation; filter, search, sort, paginate; CSV dry run, idempotency, updates, malformed rows, formula injection, file limits, BOM, admin-only; demo data |
| `test_audit_roles.py` | 14 | ORM immutability, DB trigger, retention purge path, read-only API, filters, request metadata; admin grant/revoke audited; last-admin guard; CLI bootstrap |
| `test_permission_matrix.py` | 221 | 55 endpoint rows × anonymous/participant/creator/admin, plus a route-completeness check |
| `test_organizations.py` | 21 | request lifecycle; no self-approval (API + DB); duplicate constraints; withdraw; privacy of requests; creator assignment and end; no self-assignment (API + DB); revocation ends access, history kept; re-accreditation; object-level team view |
| `test_privacy.py` | 12 | D-013 defaults; dry run; idempotent second run; configurable policy; no startup cleanup; guard stable, keyed, non-reversible; withdrawal; re-registration guard match; failing Phase 3 hook aborts |
| `test_security.py` | 11 | request-size cap (413); production refuses weak, placeholder or reused keys and wildcard hosts; secure production cookies |

Uncovered lines are mostly defensive branches: races handled by DB constraints, and
`DEBUG` paths. `config/settings/dev.py` and `prod.py` show 0% in-process because they are
exercised in subprocesses (`test_security.py`) and in the deploy check.

## 2. Security review (auth, OTP, RBAC, CSV import, secrets)

| Area | Reviewed | Finding |
|---|---|---|
| Session + CSRF | CSRF enforced on all unsafe requests, anonymous included; HttpOnly SameSite=Lax session; login rotates session and CSRF token; logout flushes | OK |
| Password reset | New password changes the session auth hash; all old sessions rejected (tested) | OK |
| OTP storage | HMAC-SHA256 with a dedicated key; no plain code in DB, logs or audit (tested) | OK |
| OTP brute force | 5 attempts per code, 5 codes per hour → ≤ 25 guesses/hour against 10⁶ codes; constant-time compare; advisory lock against races | OK |
| Enumeration | Same 202 body and status for every register/recover request; one login error; existing accounts get a notice, not a code | OK, with a residual timing risk (R-3) |
| Account takeover via registration | A registration ticket cannot touch a verified account (tested) | OK |
| RBAC | Deny-by-default; matrix over every route; object-level checks for creators and request owners (404 for others); no self-approval or self-assignment (DB constraints too) | OK |
| Audit | Append-only (ORM + trigger); minimal PII (email fingerprints) | OK |
| CSV import | Admin-only; type, encoding, NUL and row limits; formula-injection rejection and neutralized echoes; dry run by default; atomic | **Fixed:** the size check ran only after Django had spooled the whole upload, so `RequestSizeLimitMiddleware` now caps bodies first |
| Secrets | None in Git (hygiene scan); `.env*` ignored; dev defaults clearly labelled | **Fixed:** prod settings now also reject weak, placeholder or reused OTP and guard keys and wildcard hosts |
| Error leakage | Non-DEBUG 500s return a generic JSON body | OK |
| Dependencies | Hash-pinned; pip-audit clean | OK |

## 3. Known risks and follow-ups

| ID | Risk | Mitigation / owner action |
|---|---|---|
| R-1 | Throttle counters live in per-process memory; with several production workers the limits multiply | Choose a shared cache with D-022 before production. OTP limits are DB-backed and unaffected |
| R-2 | The per-email login throttle can be used to lock a victim out of login for up to an hour | Accepted for the MVP; revisit (for example, count only failures) if abused |
| R-3 | Recovery requests for real accounts do slightly more work (DB write + email) than for unknown ones, a small timing side channel | Send email asynchronously when the real provider is added (D-020) |
| R-4 | Unverified-account rows are created on OTP request (bounded by IP throttling; purged after 7 days) | Run `retention_cleanup` on a schedule once deployed |
| R-5 | The participation guard depends on a long-lived key; rotating it breaks earlier guards | Document key custody in Phase 7 |
| R-6 | No email notice after a password reset | Consider adding with the real email provider |
| R-7 | The CI workflow has never run on GitHub (no repo or runner yet) | Owner approval for repo and runner; pin `actions/checkout` to a SHA |
| R-8 | Swagger UI loads its assets from a CDN | Self-host the assets (drf-spectacular-sidecar) or restrict docs in production, Phase 7 |
| R-9 | The local dev database from early M1.1 still holds an unused `auth_user` table, created before the custom user model existed | Harmless; fresh databases (CI, fresh clone) never create it. Recreate the dev volume when convenient |

## 4. Pending owner decisions (unchanged by Phase 1)

D-020 (OTP email provider), D-022 (push transport and shared cache), D-023 to D-026,
D-027 (proposed text in DECISIONS.md), D-028, D-029. None blocks Phase 1. D-023 to D-025
and D-028 are needed before Phase 2.
