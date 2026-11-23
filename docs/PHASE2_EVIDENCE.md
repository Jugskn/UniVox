# UniVox — Phase 2 verification evidence (M2.10)

Date: 2026-11-23/24. Environment: Windows 11, Docker Desktop (WSL2), Compose v5.7.1;
containers run Python 3.13, Django 5.2, DRF 3.18, Pillow 13.0.0 and PostgreSQL 17.
Status: **implemented and verified; awaiting owner review before Phase 3.**

## 1. Verification items

| # | Item | How it was checked | Result |
|---|---|---|---|
| 1 | Docker builds | `docker compose build migrate` (after the Pillow change) | Built |
| 2 | Migrations on the existing dev database | one-shot `migrate` service against the owner's `univox_pgdata`; `showmigrations surveys` | `[X] 0001_initial`; no data removed |
| 3 | Fresh-database migrations | isolated Compose project `univox-p2verify` on a new volume | all 22 migrations applied, `surveys.0001_initial` OK |
| 4 | Phase 1 authentication still works | full regression suite; live login of the three demo accounts, `/auth/me`, CSRF rejection on a new endpoint | pass |
| 5 | Survey drafts can be created | tests + live walkthrough | pass |
| 6 | Questions configured and reordered | tests + live walkthrough (real commit under the deferred constraint) | pass |
| 7 | Covers persist across restarts | live: upload, `docker compose up -d --force-recreate api`, fetch again | same 3,762 bytes served after recreate |
| 8 | Authorized creators publish | tests + live | pass |
| 9 | Scheduled lifecycle commands | tests; live `run_survey_lifecycle --dry-run`, run, re-run (0 changes); `scheduler` profile closed a due survey | pass |
| 10 | Discovery returns only permitted surveys | tests + live (drafts, removed and ineligible `ELIGIBLE_ONLY` surveys absent) | pass |
| 11 | Eligibility checks | tests + live (eligible student, college-ineligible with reason, faculty-only hidden from a student, visitor `AUTHENTICATION_REQUIRED`) | pass |
| 12 | Unauthorized operations → 401/403/404 | permission matrix (83 rows × 4 roles) + object-level tests + live | pass |
| 13 | Administrative removal | tests + live (record minimal; survey 404 publicly) | pass |
| 14 | Audit and retention rules | tests: audit payloads hold no content or emails, append-only; removal record has no actor or note; `inactive-drafts` dry run and idempotency | pass |
| 15 | OpenAPI generation | `manage.py spectacular --validate --fail-on-warn` | 0 warnings, 0 errors, 81 operations |
| 16 | Ruff lint and format | `ruff check .`, `ruff format --check .` | clean |
| 17 | Migration check | `manage.py makemigrations --check --dry-run` | No changes detected |
| 18 | Security checks | `scripts/deploy_check.sh` (prod settings, `--fail-level WARNING`); `pip-audit --strict` | deploy check exit 0 (Info `univox.I001`: local cover storage); **pip-audit found 2 Pillow 12.3.0 advisories → upgraded to 13.0.0 → no known vulnerabilities** |
| 19 | No secrets or personal data committed | `scripts/ci/check_repo_hygiene.py`; all data synthetic (`demo.` addresses, fictional names, generated cover) | passed |
| 20 | Coverage ≥ 85 % | `pytest --cov --cov-fail-under=90` | **657 passed, 94.97 %** |

**Fresh clone:** `git clone` of commit `885aa89`, then `docker compose up -d --build --wait`
as project `univox-fresh` (ports 8003/55435): db and api healthy, migrations applied, demo
data seeded (8 surveys). The README "Try survey authoring" PowerShell block ran verbatim
in Windows PowerShell 5.1 (only the port changed): draft, two questions, reorder,
readiness, publish, then visitor discovery and `AUTHENTICATION_REQUIRED` eligibility. The
cover-upload snippet (.NET `HttpClient`, since PowerShell 5.1 has no `-Form`) returned 200,
and the cover was then served publicly as `image/png`. The project and its volume were
removed.

The live walkthrough (39 checks, all passed) ran over real HTTP inside an isolated Compose
project with its own database volume and media folder, so the owner's development data and
demo-account passwords were not touched. That project and its volume were removed
afterwards. The owner's development database has the new migration but no demo surveys:
seed them with the README command, using a password of your choice.

## 2. Tests

| File | Tests | Covers |
|---|---|---|
| `test_survey_authoring.py` | 67 | draft create and edit, defaults, validation (titles, control characters, eligibility, schedule, enums), organization ownership and isolation, shared team workspace, delete drafts only, locking after publication and the whitelist, every question type, option replacement with stable ids, type changes, reorder, limits, DB constraints, preview, readiness |
| `test_survey_lifecycle.py` | 31 | immediate and scheduled publication, unready refusal, accreditation, double publish, unschedule, idempotent close, admin close, scheduler (dry run, idempotency, catch-up), effective status, revocation, removal (all source states, terminal, validation, creators refused, history), DB lifecycle constraints, deferred constraint at real commit |
| `test_survey_covers.py` | 31 | PNG, JPEG and WebP; traversal-style names ignored; EXIF and appended payloads stripped; 12 malformed or spoofed uploads (empty, garbage, SVG, GIF, type mismatch, too small, too wide, decompression bomb, too many pixels, animated, truncated); size limit; 413 cap first; cleanup on replace, remove and draft delete; access-checked serving and headers; unsafe names refused; deploy check |
| `test_survey_discovery.py` | 16 | visitor visibility, hidden detail 404s, ineligible reasons, `ELIGIBLE_ONLY`, visitor vs member statuses, missing or inactive records, college and year rules, faculty and year levels, self-declared data ignored, state reasons, no private data, scheduled questions hidden, card shape, ordering, filters, search, pagination, query bound |
| `test_results_policy.py` | 18 | audience × timing × viewer matrix, before opening, removed surveys, reason codes, ended creator, independent dimensions, moderated text release |
| `test_survey_admin.py` | 14 | cross-organization list, archive and removal metadata, read-only admin, minimal audit payloads, append-only audit, creator withdrawal (D-027 compatibility), participant withdrawal, inactive-draft retention, demo data (idempotent, every state and restriction, needs accounts, refuses production) |
| `test_permission_matrix.py` | 333 | 83 endpoint rows (55 Phase 1 + 28 Phase 2) × anonymous/participant/creator/admin, plus route completeness |
| Phase 1 files | 147 | unchanged, plus one updated expectation (the cleanup summary now includes `inactive-drafts`) |

Uncovered lines are mostly defensive branches (rows locked by a concurrent scheduler, storage
renaming a generated name, the `--loop` sleep) and `DEBUG` paths.

## 3. Security review (Phase 2 surface)

| Area | Reviewed | Finding |
|---|---|---|
| Authorization | Creator endpoints scope the queryset to the caller's active creator organizations (others 404) and re-check under the row lock; admin endpoints are admin-only; deny-by-default kept | OK |
| Lifecycle races | Every mutation uses `select_for_update`; the scheduler uses `skip_locked`; DB check constraints back the state machine | OK |
| Locking | Substantive fields are locked from publication (stricter than "once responses exist") | OK |
| Uploads | MIME and content agreement, size, dimensions, pixels, frames, decompression bomb, re-encoding, generated names, deletion only of generated names, the 2 MiB cap kept | OK |
| Media exposure | No `MEDIA_URL` serving; covers only through an access-checked view with `nosniff` and a sandbox CSP | OK |
| Privacy | No creator identity, no membership data in public responses; audit payloads hold ids and field names only; the D-028 record has no actor or note | OK |
| Dependencies | `pip-audit` flagged Pillow 12.3.0 (CVE-2026-128066, CVE-2026-128067) | **Fixed:** upgraded to 13.0.0 |
| CSRF | New unsafe endpoints go through the same CSRF-enforcing authentication (live check: bogus token → 403) | OK |

## 4. Known risks and follow-ups

| ID | Risk | Mitigation / owner action |
|---|---|---|
| R-10 | Production cover storage is not chosen; Render's disk is ephemeral | Choose a free object store in Phase 7; `check --deploy` reports `univox.I001` until then |
| R-11 | Scheduled transitions need a production scheduler (D-030); stored state can lag | Reads use the effective state; Phase 3 submission must also call `accepts_responses()` |
| R-12 | A refused lifecycle request rolls back a due transition it applied first | Harmless: reads show the effective state, and the scheduler persists it |
| R-13 | `AFTER_PARTICIPATION` is strict: closing does not open results to non-participants | **Resolved:** approved as D-031 (2026-11-24) |
| R-14 | Surveys published before an organization's revocation keep their schedule | **Resolved:** D-032 (2026-11-24) closes active and cancels scheduled surveys on revocation |
| R-15 | Aggregate CSV exports (Phase 3) must neutralize formula-like titles and prompts | Escape at export time |
| R-16 | The development scheduler uses a sleep loop and restarts with Compose | Development only |

Phase 1 risks R-1 to R-9 are unchanged.

## 5. Decisions D-031 to D-033 (2026-11-24)

After the revocation integration (D-032) and the results-policy updates (D-031, D-033): the
full suite gave **681 passed, 95.04% coverage** (25 new tests; one
superseded test, "scheduled activation is unaffected by revocation", was removed). Ruff, `makemigrations
--check` (new migration `surveys.0002_close_kind_revoked`, which only changes the choices) and
OpenAPI validation (0 warnings, 81 operations) are clean. Risks R-13 and R-14 are resolved.
