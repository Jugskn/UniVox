# UniVox — Phase 3 verification evidence (M3.0–M3.17)

Date: 2026-11-24. Environment: Windows 11, Docker Desktop (WSL2), Compose v5.7.1; containers
run Python 3.13, Django 5.2.19, DRF 3.18.3, Channels 4.3.2, channels-redis 4.3.0, Daphne
4.2.3, redis-py 8.2.0, PostgreSQL 17 and Redis 8 (alpine).
Status: **implemented and verified; owner acceptance pending.** Nothing was pushed or
deployed, and Phase 4 was not started.

## 1. Baseline (M3.0)

| Check | Result |
|---|---|
| Git | `main`, clean, at `b6cd290` (D-031 to D-033) |
| Docker | `univox` stack healthy (db, api) |
| Test suite | **681 passed** |
| Coverage | The run reported 92%, but it was taken while the first Phase 3 files were being written into the bind-mounted `backend/` folder: 153 statements of `apps/responses` at 0% were counted. Without them the figure is consistent with the reported 95.04%. |

## 2. Verification items (M3.16)

| # | Item | How it was checked | Result |
|---|---|---|---|
| 1 | Full test suite | `pytest --cov --cov-fail-under=90` | **948 passed, 95.81 % coverage** |
| 2 | Ruff lint and format | `ruff check .`, `ruff format --check .` | clean (157 files) |
| 3 | Migrations up to date | `makemigrations --check --dry-run` | No changes detected |
| 4 | Fresh-database migrations | isolated project `univox-p3e2e` on a new volume | all migrations applied, incl. `accounts.0002`, `surveys.0003`, `surveys.0004`, `responses.0001`, `maintenance.0001` |
| 5 | Existing dev database | the `migrate` one-shot service (started as a dependency of `docker compose run api`) | the five additive migrations applied; no data removed; demo passwords untouched (no seeding) |
| 6 | OpenAPI | `spectacular --validate --fail-on-warn` | 0 warnings, 0 errors, **100 operations** (81 + 19) |
| 7 | Django system checks | `manage.py check` | no issues |
| 8 | Production configuration | `scripts/deploy_check.sh` (prod settings, `--fail-level WARNING`) | exit 0; Info `univox.I001` only (local cover storage) |
| 9 | Production image | `--target prod`, Daphne, real Redis and dev DB | `/health/live` 200; `/health/ready` `{"database": "up", "redis": "up"}`; foreign-origin WebSocket handshake → 403 |
| 10 | Dependency audit | `pip-audit --strict` | No known vulnerabilities found |
| 11 | Secrets scan | `scripts/ci/check_repo_hygiene.py` | passed |
| 12 | Docker and Redis health | `docker compose up -d --build --wait` | db, redis, api healthy; `redis-cli ping`; readiness reports Redis |

## 3. End-to-end walkthrough (M3.17)

An isolated Compose project (`univox-p3e2e`: own database volume, no shared mail or media
folders, no host ports, real Redis) was driven over real HTTP and WebSockets by a script in
a throwaway `python:3.13-slim` container on the project network. All data was synthetic
(seeded demo data plus `e2e.*` members). **44 of 44 checks passed** in four phases.

| # | Walkthrough step | Result |
|---|---|---|
| 1 | Administrator maintains eligible memberships (records listed; eligibility from them) | pass |
| 2 | Creator publishes a survey (students only, LIVE to everyone, revisions, public text) | pass |
| 3 | Eligible participant signs in | pass |
| 4 | Participant submits; an `Idempotency-Key` retry returns the original result (200) | pass |
| 5 | Duplicate submission rejected (409 `already_submitted`) | pass |
| 6 | Revision works when enabled | pass |
| 7 | Ineligible (faculty) participation rejected (403 `not_eligible`) | pass |
| 8 | Below five respondents: public, creator and administrator views carry no numbers | pass |
| 9 | At five: results released; counts correct | pass |
| 10 | A revision moves one answer; respondent count unchanged | pass |
| 11 | Withdrawal while active excludes the answers (back below five); no re-answer | pass |
| 12 | Closed-survey withdrawal keeps the frozen snapshot (`RECORDED`) | pass |
| 13 | WebSocket: data-free `subscribed`, no events while suppressed, `results.changed` at release, `survey.changed` on closure | pass |
| 14 | WebSocket refusals: foreign Origin, missing Origin, hidden survey, forged cookie; a member on a creators-only survey gets `results_available: false` and REST 403 | pass |
| 15 | Moderation approves a de-identified copy, refuses one with an email, public text shows only the approved copy; 30 days after closure (aged in the isolated DB) `run_maintenance --task retention` deleted 5 raw texts and 16 participation rows, kept the approved text and the aggregates, expired pending items; a second run changed nothing | pass |
| 16 | Phase 1 and 2: health, login and profile, discovery, draft creation and readiness, CSRF enforcement | pass |
| 22 | Redis stopped: readiness 200 with `redis: down`, a submission still succeeds (201), a WebSocket subscription fails cleanly; Redis restarted: WebSockets work again | pass |

The README "Try participation and results" PowerShell block was run verbatim in Windows
PowerShell 5.1 (5.1.26100) against the isolated API (only the port and password changed):
submit, 409 duplicate, status, suppressed results, released results, withdrawal. The
scheduler profile (`run_maintenance --loop 60`) ran lifecycle every minute and correctly
skipped retention that had run recently. Afterwards the isolated containers, network and
image were removed. **Its database volume `univox-p3e2e_pgdata` was left in place**,
because this authorization does not allow deleting Docker volumes; it holds only synthetic
data and can be removed with `docker volume rm univox-p3e2e_pgdata`.

### Defects the walkthrough found (fixed, with regression tests)

| Defect | Fix |
|---|---|
| The channel layer used a 1 s read timeout; channels-redis waits up to 5 s in a blocking pop, so idle subscribers were disconnected | read timeout 15 s, connect timeout 1 s (`test_channel_layer_read_timeout_outlasts_the_blocking_pop`) |
| Coalescing let a later `results.changed` replace `survey.changed` | lifecycle events are sent at once and supersede a pending notice (`test_lifecycle_events_are_never_coalesced_away`) |
| With Redis stopped, every cache call waited on connect and DNS timeouts (a login exceeded 15 s) | circuit breaker: after a failure Redis is skipped for 30 s (`test_open_breaker_skips_redis_until_the_retry_time`, readiness test) |
| The `participation-records` dry run double-counted a withdrawn shell | the dry run counts exactly the rows a real run changes (`test_dry_run_counts_exactly_what_a_real_run_changes`) |

Earlier, the unit tests had also caught a `select_for_update` over a nullable join in the
moderation lock (fixed with `of=("self",)`) and a demo-seed slicing bug.

## 4. Tests added in Phase 3

| File | Tests | Covers |
|---|---|---|
| `test_responses_submit.py` | 49 | every question type, optional answers, normalization, 20 invalid-answer cases and 6 malformed payloads (nothing stored), unknown and cross-survey questions, all errors at once, visitors, CSRF, membership, eligibility (record only), hidden surveys, scheduled, closed, removed and overdue surveys, drafts, duplicates, idempotency, devices, rejection audit without identity, storage without identity, moderation queueing, card participation |
| `test_responses_lifecycle.py` | 23 | real-thread double submit and submit-vs-close races, database backstops, keyed identifiers, rotation with `*_PREVIOUS`, salt, revision (replace, validation, refusals, moderation), withdrawal (active, closed, overdue, idempotent, confirmation, scoped, ineligible member), account withdrawal and re-registration |
| `test_results.py` | 27 | per-question aggregates and percentages, no combined percentage or breakdowns, revisions not double-counted, filters ignored, threshold at 0/1/4/5/6 for six viewer paths, withdrawal re-suppression, question-level threshold, threshold not lowerable, timing × audience, D-031, D-033, before opening, ended creator, revocation, removal, hidden surveys, other organizations, snapshot immutability, demo data |
| `test_text_moderation.py` | 35 | screener rules and non-matches, queue, approval, refusals, acknowledgement, rejection, creator exclusion, removed surveys, public text gates, private text, timing, creator text views, parameter validation |
| `test_retention_phase3.py` | 22 | 30-day boundaries, raw text and participation records, active surveys untouched, overdue closure frozen first, removed surveys, archive reported only, audit, D-034 marker, exemption, admin visibility and backfill, `run_maintenance`, dry run, advisory lock skip and release, failures, purge of old runs, oversight statistics, refused attempts, maintenance runs |
| `test_realtime.py` | 33 | handshake origin and visibility, payload shape, data-free notifications, no events while suppressed, results access per viewer, per-event re-authorization (access lost, logout, removal), bad frames, sync, coalescing, group names, commit wiring and rollback, Redis outages (layer, subscription, cache fallback, login throttle, readiness, breaker), deploy check, timeouts |
| `test_permission_matrix.py` | +76 | 19 new endpoint rows × 4 roles (102 rows in total) |
| `test_security.py` | +2 | weak and reused respondent secret refused in production |

Updated Phase 1/2 expectations (intended changes only): the retention summary now lists
the three new tasks; the full cleanup no longer lists raw text as deferred; the discovery
card has the new `viewer_participation` field.

## 5. Security and privacy review (Phase 3 surface)

| Area | Reviewed | Finding |
|---|---|---|
| Identity separation | Answers sit under a keyed per-survey respondent key; guards hold a keyed per-survey hash and a day; no account id, email, IP or membership attribute next to answers; no API returns keys or guards | OK |
| Duplicate prevention | survey row lock + two unique constraints; real-thread tests | OK |
| Atomicity | validation before writes; one transaction; rollback tests; nothing partial | OK |
| Results leakage | one rendering path with the D-029 threshold for every viewer and the WebSocket digest; numbers-in-document checks at 0/1/4/5/6; no filters; error bodies carry reason codes only | OK |
| Push channel | Origin allow-list, session re-validation per event, visibility re-check, data-free payloads, frame limit | OK |
| Text | private text never public; public text only moderated copies; identifiers block approval; administrators cannot read private text | OK |
| Audit | no per-person submission events; refused attempts without actor, IP or user agent; moderation actor in audit only | OK |
| Secrets | new respondent secret required, strong and distinct in production; deploy check | OK |
| Redis outage | REST unaffected; throttles fall back; breaker bounds latency | OK after the walkthrough fix |
| Throttle keys | DRF's per-IP throttle keys contain the client IP in Redis for the throttle window (as in Phases 1 and 2) | Accepted; ephemeral |

## 6. Known risks and follow-ups

| ID | Risk | Mitigation / owner action |
|---|---|---|
| R-17 | Live results reveal how counts changed between two refreshes (differencing), and a unanimous small question reveals each answer (homogeneity); there is no cell-level suppression | D-029 is a minimum; consider `AFTER_CLOSING` for sensitive topics, or a higher `UNIVOX_RESULTS_MIN_RESPONDENTS` |
| R-18 | Whoever holds both HMAC secrets and the database can link answers to accounts | Secrets only in the host secret store; documented in D-012 defaults |
| R-19 | `AFTER_PARTICIPATION` results became creator/admin-only once participation records were deleted | **Resolved:** D-036 entitlements active (1461 days, capped at the archive end); surveys cleaned before activation cannot be restored |
| R-20 | Creators read raw `PRIVATE` text; administrators moderate public text | **Resolved:** approved as D-037 and D-038 (with redaction) |
| R-21 | Per-event re-authorization costs database queries per connection; no WebSocket connection cap | Campus scale is fine; add a proxy connection limit in Phase 7 |
| R-22 | Production Redis and scheduler hosts are not chosen (D-022, D-030) | Phase 7; `univox.I002` reports a missing Redis |
| R-23 | Archive deletion after four years is reported, not performed | Needs an approved procedure |
| R-24 | D-034 drafts are kept indefinitely until a retention policy is approved | Owner decision |
| R-15 | Aggregate CSV/PDF exports are not built yet | When built: aggregates only, formula escaping |

Phase 1 and 2 risks R-1 to R-16 are unchanged, except that R-11 (production scheduler)
now has an approved mechanism (D-030) and an extended command, with the host still open.

## 7. Final policy corrections (2026-11-24, D-035 to D-039)

| Policy | Status before | Change | Evidence |
|---|---|---|---|
| A — public moderation, administrators only (D-037) | correct | none (verified) | creator approve/reject → 403; queue admin-only (matrix); identifiers block approval |
| B — private text (D-038) | partly | identifiers and likely names redacted (`redacted[]` per item); after closure the held texts must also number ≥5 | redaction, question threshold, live count after withdrawal, former/unrelated/admin/public refused, gone after 30-day retention |
| C — AFTER_PARTICIPATION entitlements (D-036) | access ended at 30 days | `ResultsEntitlement` (survey, keyed value, day, expiry) written at record deletion from the respondent key, before the key is erased; deleted with the account; purged on expiry/removal; capped at the archive end; disabled by default at first, **activated by §8** | 11 tests incl. disabled default, enabled access, no linkage, audience and threshold kept, withdrawal, expiry, removal, cap |
| D — `WITHDRAW` confirmation (D-039) | correct, lenient message | exact, case-sensitive word; message explains permanence | 5 wrong inputs refused; E2E 4c |
| E — D-034 drafts | correct | none | `run_maintenance --task retention --force` twice keeps them |
| F — guard identifier (D-035) | email-based (matches approved architecture) | additional university-ID guard; legacy rows untouched | normalization, replaced-record scenario, legacy compatibility, rotation, no guard in API bodies |
| Real-time privacy | 5→4 sent a bare version change | `suppressed` flag on all messages; `no-store` caching headers | WS 5→4 test, E2E 11d, header test |

**New migration:** `responses.0002_results_entitlement` (additive). Fresh databases: the test
database is built from migrations on every run. Upgrade path: applied to the isolated
`univox-p3e2e` database (`Applying responses.0002_results_entitlement... OK`) and, through
the `migrate` dependency, to the development database.

**Verification after the corrections:** full suite **977 passed, 95.85 % coverage**;
Ruff clean; `makemigrations --check` no changes; OpenAPI 0 warnings, 100 operations; system
check clean; deploy check exit 0 (Info I001 only); pip-audit no known vulnerabilities;
hygiene passed. E2E on the isolated project with real Redis: **46/46** (main 32, retention 5,
Redis down 3, Redis up 6). The README acceptance walkthrough ran in Windows PowerShell 5.1
with all expected outcomes, including both WebSocket pushes.

**Residual risks (unchanged by design):** a viewer who saw results at five respondents and
again at four, or before and after one more answer, can still compare what they saw
(differencing); unanimity in a small question reveals each answer (homogeneity); figures
already shown cannot be withdrawn from a viewer's memory or copies. The `suppressed`
invalidation and `no-store` headers limit, not remove, this. Stronger options need a policy
change (for example `AFTER_CLOSING` for sensitive surveys, or a higher threshold).
Permission changes reach an open socket at its next event, not instantly; REST always
re-checks.


## 8. D-036 retention activation (2026-11-24)

The owner approved keeping `AFTER_PARTICIPATION` results access until the end of the
four-year closed-survey archive, measured from closure.

| Item | Result |
|---|---|
| Configuration | `UNIVOX_RESULTS_ENTITLEMENT_RETENTION_DAYS = 1461` (settings default, `docker-compose.yml`, `.env.example`); the running dev settings report 1461 |
| Effective expiry | `min(closure + 1461 days, Survey.archive_until)` = exactly closure + 4 calendar years; never counted from creation; no entitlement without a recorded closure |
| Leap years | closure 2028-02-29 → 2032-02-29; 2096-02-29 → 2100-02-28; 2027-03-01 → 2031-03-01; cleanup 31 or 400 days after closure gives the same expiry |
| Late cleanup | after the archive end: no entitlement, keys still erased |
| Historical surveys | records already deleted before activation: no entitlement, nothing restored (tested) |
| Unchanged | 30-day raw-text and participation-record cleanup, account-withdrawal deletion, removal purge, audience rules, five-respondent suppression, no respondent-to-answer mapping, D-034 exemption |
| Suite | **985 passed, 95.88 % coverage** |
| Checks | Ruff clean; `makemigrations --check` no changes (no migration needed); OpenAPI 0 warnings; system check clean; deploy check exit 0; pip-audit no known vulnerabilities; hygiene passed |
