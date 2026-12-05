# UniVox API — Phases 1 to 4

Base path: `/api/v1/`. JSON, plus multipart for uploads and image bytes for cover images.
The machine-readable contract is the OpenAPI schema at `GET /api/v1/schema/` (Swagger UI
at `/api/v1/schema/docs/`); this page summarizes it. Phase 1 covers health, authentication,
membership records, roles, audit, organizations and privacy. Phase 2 adds survey authoring,
cover images, publication and lifecycle, public discovery and eligibility, and
administrative survey oversight. Phase 3 adds participation (submit, revise, withdraw),
privacy-preserving results, text moderation, WebSocket notifications and maintenance
oversight (section *Phase 3* below).

## Conventions

| Topic | Rule |
|---|---|
| Authentication | Django session cookie `univox_session` (HttpOnly, SameSite=Lax, Secure in production). Decision D-021. |
| CSRF | Every unsafe request (POST/PUT/PATCH/DELETE), **including anonymous ones** such as login, must send `X-CSRFToken` with the value of the `csrftoken` cookie. Get it from `GET /auth/csrf`. |
| Errors | `{"error": {"code": "...", "message": "...", "details": {...}}}`. `details` holds field errors for `validation_error` and `retry_after_seconds` for `throttled`. A database that cannot be reached (e.g. waking) answers **503 `database_unavailable`** with `Retry-After: 5` (temporary; safe reads may be retried, writes must be resubmitted by the user; D-053). |
| Status codes | 400 `validation_error` / `business_rule_violation` / `survey_not_ready` / `identifier_remains` / `findings_not_acknowledged`, 401 `not_authenticated` / `invalid_credentials`, 403 `permission_denied` (or a specific code such as `self_review_forbidden`), 404 `not_found`, 405 `method_not_allowed`, 409 `conflict` / `survey_locked` / `invalid_transition` / `already_submitted` / `survey_not_accepting` / `revision_not_allowed` / `moderation_conflict`, 403 `not_eligible` / `membership_required` / `results_not_available`, 404 `no_submission`, 413 `payload_too_large` (body above `UNIVOX_MAX_REQUEST_BYTES`, about 2 MiB by default), 429 `throttled`, 503 readiness failure. |
| Pagination | `?page=N&page_size=M` (default 20, max 100). Lists return `{count, next, previous, results}`. |
| Filtering | Exact-match filters as query parameters; `?search=` free text; `?ordering=field` or `-field`. Each list below names its filters. |
| IDs | UUIDs for users, membership records, organizations, requests, assignments, surveys, questions and options. Integers for colleges, audit events and removal records. |
| Trailing slash | Router resources end in `/` (`/admin/colleges/`). The `health/*` and `auth/*` endpoints do not. |
| Request id | Send `X-Request-ID` (8–64 chars of `[A-Za-z0-9-]`) to correlate logs; every response echoes one. |
| Deny by default | Any view that does not declare a permission is closed (`DenyAll`). |

### Roles

| Role | Who | How it is obtained |
|---|---|---|
| Anonymous | Not signed in | — |
| Verified user | Signed in, institutional email verified | OTP registration |
| Participant | Verified user linked to an **ACTIVE** membership record | Administrator-managed record with the same email |
| Survey creator | Active creator assignment in an **accredited** organization (scoped per organization) | Assigned by an administrator; never self-granted |
| Administrator | Platform role | Granted by another administrator, or bootstrapped with `manage.py grant_administrator` |

## Endpoints

Access: **Public** = anyone; **Verified** = verified user; **Member** = verified user with an
active membership record; **Creator(org)** = active creator of that organization, or an
administrator; **Admin** = administrator.

### Health

| Method | Path | Access | Notes |
|---|---|---|---|
| GET | `/health/live` | Public | Process is up; never touches the database. |
| GET | `/health/ready` | Public | 200 when the database answers, 503 when it does not. |

### Authentication and account (`/auth/`)

| Method | Path | Access | Body → result |
|---|---|---|---|
| GET | `/auth/csrf` | Public | Sets the `csrftoken` cookie; returns `{csrf_token}`. |
| POST | `/auth/register/request-otp` | Public | `{email}` → **202**, always the same message (enumeration-neutral). Only exact `@cmu.edu.ph` addresses are accepted (400 otherwise). |
| POST | `/auth/register/verify-otp` | Public | `{email, code}` → `{ticket, expires_in_seconds}`. Wrong, expired, used or locked codes all give the same 400. |
| POST | `/auth/register/complete` | Public | `{ticket, password, display_name?}` → **201** profile. The ticket is single-use and valid 15 minutes. Passwords run through Django's validators (min. 10 characters). |
| POST | `/auth/login` | Public | `{email, password}` → profile. Rotates the session. One generic 401 `invalid_credentials` for any failure; unverified accounts cannot log in. Addresses outside the institutional domain can sign in only when the account is an Administrator provisioned by CLI (D-047); registration and recovery stay institutional-only. |
| POST | `/auth/logout` | Verified | → 204. |
| POST | `/auth/password-recovery/request-otp` | Public | `{email}` → **202**, same message whether or not the account exists. |
| POST | `/auth/password-recovery/verify-otp` | Public | `{email, code}` → `{ticket, expires_in_seconds}`. |
| POST | `/auth/password-recovery/complete` | Public | `{ticket, password}` → 200. **Every existing session of the account ends.** |
| GET | `/auth/me` | Verified | Profile: `id, email, display_name, email_verified, membership, roles, creator_organizations, date_joined`. |
| PATCH | `/auth/me` | Verified | Only `display_name` is writable. Membership, roles and email in the body are ignored. |
| POST | `/auth/withdraw` | Verified | `{password, confirm: "WITHDRAW"}` → 204. Removes the account's PII and keeps only the participation guard (D-012). The last administrator cannot withdraw. |

**OTP rules:** 6 digits; 10-minute expiry; single use; a new code invalidates the previous
one; 5 wrong guesses lock the code; 60 s resend cooldown; at most 5 codes per email per hour.
Over-limit requests still answer 202, but nothing is sent.

**Throttles (per hour, configurable):** OTP request and complete steps 30/IP; OTP verify
30/IP; login 20/IP and 10/email; CSV import 30/IP.

### Organizations (members)

| Method | Path | Access | Notes |
|---|---|---|---|
| GET | `/organizations/` | Verified | Accredited organizations only. `?search=` name/acronym. |
| GET | `/organizations/{id}/` | Verified | |
| GET | `/organizations/{id}/representatives/` | Creator(org) | The organization's active creators: `id, display_name, role, start_at` only. |
| GET | `/accreditation-requests/` | Member | **Your own** requests. `?status=`. |
| POST | `/accreditation-requests/` | Member | `{proposed_name, proposed_acronym?, description?, reference_number}` → 201. **D-050:** 409 `accreditation_request_exists` if the account already holds a PENDING or APPROVED request (any name or reference; an approved request keeps blocking after revocation). 429 `throttled` past 5 attempts per rolling hour per account (`UNIVOX_THROTTLE_ACCREDITATION_USER`) or 30 per IP (`UNIVOX_THROTTLE_ACCREDITATION_IP`). 409 if a pending request for the name, or a live request with the reference number, exists. 400 if the organization is already accredited. A request naming a revoked organization re-accredits it. |
| GET | `/accreditation-requests/{id}/` | Member | Own requests only (others → 404). The reviewer's identity is not shown. |
| POST | `/accreditation-requests/{id}/withdraw/` | Member | Pending own requests only (409 otherwise; others' → 404). Sets `WITHDRAWN` + `withdrawn_at`, audited `accreditation.withdrawn`; organizations and creator access are untouched. Row-locked against a simultaneous approve/reject (one wins, the other gets 409). Not throttled. |

### Administration (`/admin/`, Admin only)

| Method | Path | Notes |
|---|---|---|
| GET, POST | `/admin/colleges/` | Filters `is_active`; search `code, name`; ordering `code, name`. |
| GET, PUT, PATCH, DELETE | `/admin/colleges/{id}/` | DELETE of a college in use → 409. |
| GET, POST | `/admin/memberships/` | Filters `member_type, status, year_level, college` (code), `linked`, `registration` (`REGISTERED`, `ACCOUNT_INACTIVE`, `PENDING_VERIFICATION`, `NOT_REGISTERED`; D-051). Each record carries a derived `registration_status` (verified linked account / deactivated account / signed up but email unverified / none), computed in the page query (no N+1); search email, name, institutional id; ordering `institutional_email, full_name, member_type, year_level, created_at`. |
| GET, PUT, PATCH, DELETE | `/admin/memberships/{id}/` | The institutional email of a record cannot change. Students need `year_level` 1–6; faculty must have none. |
| POST | `/admin/memberships/import/` | multipart `file` (.csv), `dry_run` (default **true**), `apply_updates` (default false), `expected_sha256` (optional; 409 `import_file_changed` if the file differs from the preview). **Additive (D-051):** `NEW` rows are created, identical rows counted `unchanged`, rows differing from a stored record reported as `UPDATE` with `changes {field: {from, to}}` and applied only with `apply_updates=true` (else counted `skipped_updates`). `INVALID` rows (`rejected`) and identity `CONFLICT`s (`conflicts`: email/ID held by another record, a changed university ID, duplicates in the file) are reported and never applied. Records absent from the file are never changed; a blank `status` keeps the stored status (no silent reactivation). Response adds `sha256`, `rows[]` (≤500; `rows_truncated`). A concurrent unique-key race → 409 `import_conflict`, nothing saved. Audit `membership.import_previewed` / `membership.import_applied` with counts, `apply_updates`, `outcome` and the file hash only. |
| GET | `/admin/memberships/stats/` | One aggregate query: `total, active, inactive, registered, account_inactive, pending_verification, not_registered, students, faculty`. |
| GET | `/admin/memberships/import-template/` | `text/csv` template (accepts `Accept: text/csv` or `application/json`; refusals are always JSON errors): the real import columns and two synthetic rows (student, faculty) using the institutional domain and the first active college code. |
| GET | `/admin/users/` | Filters `is_active, is_administrator, email_verified`; search email, display name. |
| GET | `/admin/users/{id}/` | |
| POST | `/admin/users/{id}/grant-administrator/` | `{reason}`. Target must be active and verified. |
| POST | `/admin/users/{id}/revoke-administrator/` | `{reason}`. The last administrator cannot be revoked. |
| GET | `/admin/audit-events/` | Read-only. Filters `action, action_prefix, target_type, target_id, actor, occurred_after, occurred_before`. No write, update or delete method exists (405). |
| GET | `/admin/audit-events/{id}/` | |
| GET | `/admin/accreditation-requests/` | Filters `status, organization`; search name, reference number. |
| GET | `/admin/accreditation-requests/{id}/` | Includes requester and reviewer ids. |
| POST | `/admin/accreditation-requests/{id}/approve/` | `{reason}` → creates (or re-accredits) the organization. No self-review (403 `self_review_forbidden`). Does **not** grant creator access. |
| POST | `/admin/accreditation-requests/{id}/reject/` | `{reason}` required. |
| GET | `/admin/organizations/` | Filters `status`; search name, acronym, reference. Organizations are created only by approving requests. |
| GET, PATCH | `/admin/organizations/{id}/` | `name, acronym, description` are editable; status changes only through revocation or approval. |
| POST | `/admin/organizations/{id}/revoke-accreditation/` | `{reason}` → status REVOKED; every active creator assignment ends (history kept). In the same transaction (D-032) its active surveys close (`close_kind: REVOKED`) and its scheduled surveys return to `DRAFT`; nothing is marked `REMOVED`. Revoking twice → 409. |
| GET | `/admin/organizations/{id}/representatives/` | Full assignment history of the organization. |
| POST | `/admin/organizations/{id}/representatives/` | `{user, reason}` → 201. Requires an accredited organization and a user with an active membership record. Self-assignment → 403 `self_assignment_forbidden`; a duplicate active assignment → 409. |
| GET | `/admin/representatives/` | All assignments. Filters `organization, user, role, active`. |
| GET | `/admin/representatives/{id}/` | |
| POST | `/admin/representatives/{id}/end/` | `{reason}`. Ending an ended assignment → 409. |

### Surveys: public discovery (`/surveys/`, Public)

Visitors and members browse the same endpoints; what they see depends on who they are
(D-025). Drafts and removed surveys are never listed and return 404 to everyone here.

| Method | Path | Notes |
|---|---|---|
| GET | `/surveys/` | Published surveys the viewer may discover. `PUBLIC` surveys are listed to everyone, including ineligible members; `ELIGIBLE_ONLY` surveys only to eligible signed-in members. Default order **chronological** (`starts_at`, oldest first); `?ordering=` `starts_at, ends_at, published_at, title` (prefix `-` to reverse; ties broken by id). The home carousel uses `-published_at` (D-055). Filters `organization` (uuid), `language` (`en, fil, ceb`), `status` (`SCHEDULED, ACTIVE, CLOSED`; repeatable). `?search=` title, description, organization name or acronym. Paginated. |
| GET | `/surveys/{id}/` | The card fields plus `questions_available`, `questions` (participant shape; empty until the survey opens) and `methodology_note`. |
| GET | `/surveys/{id}/eligibility/` | Can the viewer take part now? See *Eligibility* below. |
| GET | `/surveys/{id}/cover/` | The cover image bytes (`image/jpeg`, `image/png` or `image/webp`), only if the viewer may see the survey. Draft covers: creators of the organization and administrators; removed surveys: administrators. Otherwise 404. Headers: `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Cache-Control: private, max-age=300`. |

**Carousel card** (list item; one card per slide in the Phase 5 carousel):

```json
{
  "id": "…", "title": "Campus life check-in", "description": "…", "language": "en",
  "organization_detail": {"id": "…", "name": "UniVox Demo Society", "acronym": "UDS"},
  "status": "ACTIVE", "starts_at": "…", "ends_at": "…", "accepting_responses": true,
  "cover": {"url": "https://…/api/v1/surveys/{id}/cover/?v=…", "content_type": "image/png",
            "width": 1280, "height": 720, "alt_text": "…"},
  "question_count": 5,
  "eligibility": {"member_types": ["STUDENT", "FACULTY"], "colleges": [], "year_levels": [],
                  "label": "Students and faculty of every college"},
  "viewer_eligibility": {"status": "ELIGIBLE", "reasons": [], "can_participate": true,
                         "accepting_responses": true, "state_reason": null},
  "results": {"timing": "LIVE", "audience": "EVERYONE", "text_responses": "PRIVATE"},
  "allow_response_revision": false
}
```

`cover` is `null` when there is no cover; clients then draw the gradient card. `status` is the
**effective** state computed from the timestamps, so a survey whose end has passed shows
`CLOSED` even if the scheduler has not run yet. No creator identity and no membership data are
included.

#### Eligibility

`viewer_eligibility.status` is one of:

| Status | Meaning |
|---|---|
| `ELIGIBLE` | The viewer's administrator-managed membership record matches the survey's rules. |
| `AUTHENTICATION_REQUIRED` | Visitor: sign in to check. Visitors are never told they are ineligible. |
| `MEMBERSHIP_REQUIRED` | Signed in, but no active membership record is linked. |
| `INELIGIBLE` | Signed in and does not match; `reasons[]` explains (`member_type`, `college`, `year_level`). |

`can_participate` means eligible **and** `accepting_responses`. `state_reason` explains why a
survey is not open (`not_open_yet`, `closed`, `removed`, `not_published`). Rules: students
and/or faculty; optional colleges (empty means all); optional student year levels (empty
means all; faculty are never restricted by year level). Only the membership record is
consulted, never profile fields. Phase 3 calls the same service
(`apps.surveys.eligibility.evaluate_participation`) before it accepts a submission.

### Surveys: creator workspace (`/creator/`, active creator of the survey's organization)

Access needs an active creator assignment in an accredited organization. Surveys of other
organizations are 404; callers without any assignment (participants, and administrators who
are not creators) get 403. Administrators oversee surveys through `/admin/surveys/`.

| Method | Path | Notes |
|---|---|---|
| GET | `/creator/surveys/` | Your organizations' surveys in every state, `REMOVED` included. Filters `organization, status, language`; search `title`; ordering `created_at, updated_at, starts_at, title` (default `-updated_at`). |
| POST | `/creator/surveys/` | Create a draft: `{organization, title, …settings}` → 201. Settings: `description, language, starts_at, ends_at, open_to_students, open_to_faculty, eligible_colleges` (college codes), `eligible_year_levels` (1–6), `discoverability` (`PUBLIC`/`ELIGIBLE_ONLY`), `results_timing` (`LIVE`/`AFTER_PARTICIPATION`/`AFTER_CLOSING`), `results_audience` (`EVERYONE`/`ELIGIBLE_MEMBERS`/`CREATORS_AND_ADMINS`), `allow_response_revision`, `text_response_visibility` (`PRIVATE`/`PUBLIC_AFTER_MODERATION`), `cover_alt_text`. Defaults: public discovery, results after closing to eligible members, private text, no revision, English. |
| POST | `/creator/surveys/generate/` | **GENES.** `{organization, prompt (10-1500 chars), question_count (1-25), language (en/fil/ceb), audience (optional, 200 chars, wording context only)}` -> `{title, description, language, questions[{prompt, help_text, question_type, is_required, options[], min_selections, max_selections, text_max_length}]}`. Returns an **unsaved** draft (`Cache-Control: no-store`); create it with the endpoints above. Active creators of that organization only (other organization 400, non-creators 403). Limits per account (D-054): throttle `genes_user` 40/hour for all requests (429 `throttled`); 429 `genes_limit_reached` after 10 drafts in an hour; 429 `genes_cooldown` after 5 failed generations in 10 minutes; 409 `genes_in_progress` while one is running. The provider (Google Gemini or Groq) is chosen by the server with automatic failover (D-057); one generation counts once. 422 `genes_refused`: a provider declined the description on safety grounds (no failover). Provider and setup errors when no provider produced a draft (503/502/504): `genes_unavailable` (missing, unusable or rejected key or request), `genes_quota_exhausted`, `genes_model_unavailable`, `genes_timeout`, `genes_provider_error`, `genes_invalid_output`. Where a wait is known the response has `Retry-After` and `error.details.retry_after_seconds`. |
| GET | `/creator/surveys/{id}/` | Full settings plus `status`, `effective_status`, lifecycle timestamps, `removal` (category and time only), `cover` and `editable_fields`. |
| PATCH | `/creator/surveys/{id}/` | Drafts: any setting. After publication only `editable_fields` may change. Scheduled or active: `description, cover_alt_text, ends_at` (future times only). Closed: `description, cover_alt_text`. Removed: nothing. Sending an unchanged value is fine; changing a locked one → 409 `survey_locked`. `organization` never changes. |
| DELETE | `/creator/surveys/{id}/` | Drafts only → 204 (the cover file is deleted too). Published surveys → 409 `invalid_transition`. |
| GET | `/creator/surveys/{id}/readiness/` | `{ready, issues[], warnings[]}`. Issues block publication (`no_questions`, `too_few_options`, `min_selections_exceed_options`, `max_selections_exceed_options`, `ends_at_not_future`, `organization_not_accredited`, …); warnings do not (`no_end_time`, `participation_gates_results`, `inactive_college`). |
| GET | `/creator/surveys/{id}/preview/` | `{survey, questions, methodology_note}`: the questionnaire exactly as participants receive it. |
| POST | `/creator/surveys/{id}/publish/` | Drafts only. A future `starts_at` → `SCHEDULED`; otherwise `ACTIVE` now. Not ready → 400 `survey_not_ready` with `details.issues`. |
| POST | `/creator/surveys/{id}/unschedule/` | `SCHEDULED` (not yet open) → `DRAFT`. |
| POST | `/creator/surveys/{id}/close/` | `ACTIVE` → `CLOSED` now. Closing a closed survey is a no-op (200). Drafts and scheduled surveys → 409. |
| PUT | `/creator/surveys/{id}/cover/` | multipart `image` (+ optional `alt_text`). Replaces any existing cover. Any state except removed. |
| DELETE | `/creator/surveys/{id}/cover/` | Removes the cover (idempotent). |
| GET | `/creator/colleges/` | Phase 4. Code and name of every **active** college, for the eligibility picker; not paginated, read-only. Active creators only (administrators use `/admin/colleges/`). |
| GET, POST | `/creator/surveys/{id}/questions/` | The questions in display order (not paginated; at most 50). POST appends one; see *Questions and options*. |
| GET, PATCH, DELETE | `/creator/surveys/{id}/questions/{question_id}/` | PATCH and DELETE work on drafts only (409 `survey_locked` otherwise). Deleting renumbers the rest. |
| POST | `/creator/surveys/{id}/questions/reorder/` | `{question_ids: [...]}`: every question of the survey exactly once, in the new order. |

#### Questions and options (D-024)

| `question_type` | Configuration | Participant `config` |
|---|---|---|
| `SINGLE_CHOICE` | 2–20 `options` | `{"selection": {"min": 1, "max": 1}}` |
| `MULTIPLE_CHOICE` | 2–20 `options`; `min_selections` ≥ 1 (default 1); `max_selections` ≥ min and ≤ option count (default: option count) | `{"selection": {"min": m, "max": M}}` |
| `RATING` | none: fixed integer scale 1–5 | `{"scale": {"min": 1, "max": 5}}` |
| `SHORT_TEXT` | `text_max_length` 1–500 (default 200) | `{"max_length": n}` |
| `LONG_TEXT` | `text_max_length` 1–5000 (default 2000) | `{"max_length": n}` |

Every question has a `prompt` (at most 500 characters, not blank), optional `help_text`, and
`is_required` (default true). Settings that do not apply to the type are ignored and cleared.
`options` is a list that **replaces** the option set atomically: items with an `id` keep that
option (a stable identifier; the label may change), items without one are created, options
left out are deleted, and list order becomes display order. Labels are unique per question
(case-insensitive) and at most 200 characters. Changing a question's type resets its
type-specific settings, and drops the options when it stops being a choice question. A choice
question may have fewer than two options while it is drafted; readiness blocks publication
until it has enough.

#### Cover images (D-023)

- JPEG, PNG or WebP only. The declared type must match the content Pillow detects.
- At most `UNIVOX_COVER_MAX_BYTES` (default 1.5 MiB, below the ~2 MiB request cap, which still
  answers 413 first); from 320×180 to 4096×4096 pixels; a single frame (no animation).
- The file is re-encoded, which strips EXIF (including GPS) and any appended data. It is
  stored as `covers/<survey id>/<random>.<ext>`; the client's file name is never used.
- Replaced and removed covers are deleted after the database transaction commits.
- Storage adapter: Django's `STORAGES["covers"]`. Development uses a FileSystemStorage on the
  Docker-mounted `docker-data/media` folder (`UNIVOX_MEDIA_DIR` overrides it). A cloud object
  store replaces it by changing only that setting (for example django-storages `S3Storage`
  with a private bucket). No code changes are needed, because every read, write and delete
  goes through `apps.surveys.covers.cover_storage()`. Covers are always served through the
  access-checked endpoint above, never from a public media URL. Render's disk is ephemeral,
  so `check --deploy` reports `univox.I001` while local storage is configured.

#### Lifecycle

```
DRAFT --publish--> SCHEDULED --(starts_at)--> ACTIVE --(ends_at or close)--> CLOSED
  ^                    |
  +----unschedule------+
SCHEDULED | ACTIVE | CLOSED --administrator removal--> REMOVED (terminal; no restore)
```

Publishing with no future start goes straight to `ACTIVE`. Reopening a closed survey and
restoring a removed one are deferred until their Phase 3 behaviour is defined. Every
transition is audited. `manage.py run_survey_lifecycle` applies scheduled transitions (see
Management commands); reads never wait for it.

### Surveys: administration (`/admin/`, Admin only)

| Method | Path | Notes |
|---|---|---|
| GET | `/admin/surveys/` | Every survey across organizations, drafts included, read-only. Filters `organization, status, discoverability, language`; search title, organization name or acronym. |
| GET | `/admin/surveys/{id}/` | The creator view plus `created_by` (account id), `archive_until` (closure + 4 years, D-013) and `removal_record`. |
| POST | `/admin/surveys/{id}/remove/` | `{reason_category, note}` (both required) → `REMOVED`. Categories: `POLICY_VIOLATION, MISLEADING, HARASSMENT_OR_HATE, PRIVACY_RISK, SPAM, ORGANIZATION_REQUEST, OTHER`. Published surveys only (drafts → 409); a second removal → 409. |
| POST | `/admin/surveys/{id}/close/` | Oversight closure of an active survey (idempotent). |
| GET | `/admin/survey-removals/` | Minimal removal history (D-028): `survey, survey_title, removed_at, reason_category, status_before_removal, retain_until`. Filter `reason_category`; search survey title. |
| GET | `/admin/survey-removals/{id}/` | |

The removal record never holds the administrator's identity or the note. Both are kept only
in the `survey.removed` audit event, which the 12-month audit retention deletes (D-028).

### Results configuration (enforced since Phase 3)

`results_timing` and `results_audience` are independent settings, locked at publication. The
rule service `apps.surveys.results_policy.results_access(user, survey, has_participated=…)`
grants access only when **both** pass. `AFTER_PARTICIPATION` stays participant-only after
closure (D-031). Active creators of the organization and administrators have oversight
access to available aggregates whatever the timing (D-033). Such decisions carry
`oversight: true` and never cover respondent identities, raw private responses,
suppressed small groups or unmoderated text. Nothing is shown before the survey opens,
and a removed survey's results are for administrators only. `may_release_text_response` releases a text answer
only when the survey opted in (`PUBLIC_AFTER_MODERATION`) **and** moderation approved it.
See *Phase 3* for the endpoints that apply these rules.

## Phase 3: participation, results, moderation and push

Privacy model in brief: a member's participation is recorded as a keyed, per-survey
**guard** (no account id, no link to answers, only a day). Their answers sit under a
separate keyed, per-survey **respondent key** that only the server can recompute from the
signed-in account. Neither value is ever returned, logged or broadcast. Creators and
administrators see aggregates only, withheld below **five** respondents (D-029). See
`docs/DECISIONS.md` (D-012, D-022, D-026, D-027, D-029, D-030 and "Phase 3 implementation
defaults").

### Participant endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| GET | `/surveys/{id}/participation/` | Verified | Your status and next actions (below). |
| POST | `/surveys/{id}/response/` | Member | Submit the whole questionnaire → **201**. Optional `Idempotency-Key` header (8–128 of `[A-Za-z0-9_-]`): a retry with the same key after success → **200** with the same result. |
| GET | `/surveys/{id}/response/` | Verified | Your current answers, in the request shape. 404 `no_submission` when none is linked. |
| PUT | `/surveys/{id}/response/` | Member | Replace the whole response (revision). Needs `allow_response_revision`, an open survey and current eligibility. |
| POST | `/surveys/{id}/response/withdraw/` | Verified | `{"confirm": "WITHDRAW"}`: exactly that word, case-sensitive (D-039); anything else → 400 explaining that withdrawal is permanent. Final and idempotent; returns `{survey, status}` (`WITHDRAWN` while open, `RECORDED` after closure). |

Submit, revise and withdraw are throttled per account (`UNIVOX_THROTTLE_RESPONSES_USER`,
60/hour) and per IP (`UNIVOX_THROTTLE_RESPONSES_IP`, 300/hour). A survey you cannot discover
is 404, unless you already have a record in it, so a member who became ineligible can still
view or withdraw.

**Submission body** (`selected_options` for choice questions, `rating` 1–5, `text`):

```json
{"answers": [
  {"question": "…", "selected_options": ["…"]},
  {"question": "…", "rating": 4},
  {"question": "…", "text": "Fine"}
]}
```

Optional questions may be left out, or sent as `null`, `[]` or blank text. Text is
NFC-normalized and trimmed; short text joins lines; control characters are refused. All
problems come back at once, keyed by question id:

```json
{"error": {"code": "validation_error", "message": "Some answers are missing or invalid.",
  "details": {"answers": {"<question id>": [{"code": "selection_count",
                                             "message": "Select between 1 and 2 options."}]},
              "non_field_errors": [{"code": "unknown_field", "message": "…"}]}}}
```

Answer codes: `required`, `unknown_question` (also used for questions of another survey),
`duplicate_answer`, `unknown_field`, `wrong_answer_field`, `invalid_type`, `unknown_option`,
`duplicate_selection`, `selection_count`, `out_of_range`, `too_long`, `invalid_characters`.
General codes: `invalid_payload`, `invalid_question`, `invalid_answer`, `too_many_answers`
(more than 200). Other refusals: 403 `membership_required`, 403 `not_eligible` (with
`details.reasons`), 409 `survey_not_accepting` (with `details.state_reason`), 409
`already_submitted`, 409 `revision_not_allowed`, 404 `no_submission`. Nothing is stored when
a request is refused.

**Participation status** (`GET /participation/`):

```json
{"survey": "…", "status": "SUBMITTED", "submitted_at": "…", "revised_at": null,
 "revision_count": 0, "can_submit": false, "can_revise": true, "can_withdraw": true,
 "allow_response_revision": true,
 "eligibility": {"can_participate": true, "accepting_responses": true, "state_reason": null,
                 "status": "ELIGIBLE", "reasons": []}}
```

`status` is `NOT_PARTICIPATED`, `SUBMITTED`, `WITHDRAWN` (withdrawn while open), or
`RECORDED`: participation is on record but no answers are linked to this account any more
(withdrawn after closure, a re-registered account, or past the 30-day participation-record
retention).

### Results

| Method | Path | Access | Notes |
|---|---|---|---|
| GET | `/surveys/{id}/results/` | Public | Released when timing **and** audience allow (D-010, D-025, D-031). Otherwise 403 `results_not_available` with `details.reason`: `not_open`, `authentication_required`, `audience_restricted`, `after_closing`, `after_participation`. Hidden and removed surveys are 404. Query parameters are ignored: there are no filters. |
| GET | `/surveys/{id}/text-responses/?question={id}` | Public | Moderated, de-identified public text of one text question (`PUBLIC_AFTER_MODERATION` surveys only), paginated `{count, next, previous, results: [{text}]}`. Same access as the results, plus the threshold for the survey and the question (`reason: suppressed`). Private text → 403 `text_not_public`. |
| GET | `/creator/surveys/{id}/results/` | Creator(org) | Oversight aggregates whatever the release timing (D-033), still withheld below five. Ended creators lose it. |
| GET | `/creator/surveys/{id}/text-responses/?question={id}` | Creator(org) | `PRIVATE` surveys (D-038): the answers as `{text, redacted[]}`, with emails, phone numbers, ID-like numbers, links, handles, self-identification and titled names replaced by `[removed: …]`; random order; no ids, times or cross-question links; only when the question has ≥5 counted answers **and** ≥5 texts are still held. Not guaranteed anonymous. Public-text surveys: only the approved public versions. Former creators, other organizations and administrators are refused. |
| GET | `/admin/surveys/{id}/results/` | Admin | Oversight aggregates, removed surveys included. |

The results document has the same shape for every audience; `access` says why it was
released:

```json
{"survey": "…", "status": "ACTIVE", "source": "LIVE", "suppressed": false,
 "respondents": {"count": 12, "suppressed": false, "minimum": 5},
 "questions": [
   {"id": "…", "position": 1, "prompt": "…", "question_type": "SINGLE_CHOICE",
    "is_required": true, "suppressed": false, "answered": 12,
    "options": [{"id": "…", "label": "Walk", "count": 7, "percent": 58.3}]},
   {"id": "…", "position": 3, "question_type": "RATING", "suppressed": false, "answered": 12,
    "rating": {"distribution": [{"value": 1, "count": 0, "percent": 0.0}],
               "mean": 3.75, "median": 4.0, "scale": {"min": 1, "max": 5}}},
   {"id": "…", "position": 5, "question_type": "LONG_TEXT", "suppressed": true,
    "answered": null}],
 "methodology_note": "Voluntary-response survey. … not a representative sample. …",
 "basis_note": "Counts include each respondent's current answer once; …",
 "access": {"oversight": false, "reason": "allowed"}}
```

(Abbreviated: every question carries `id, position, prompt, question_type, is_required,
suppressed, answered`, and the rating distribution lists the values 1 to 5.)

- `source` is `LIVE` while the survey accepts responses and `FINAL_SNAPSHOT` once it
  stopped: frozen at closure, so later withdrawals do not change it (D-027).
- Every results and text response (including 403s) carries `Cache-Control: no-store,
  private` and `Vary: Cookie`, so no browser or proxy keeps figures that later become
  withheld or that another viewer may not see.
- Fewer than five counted respondents: `suppressed: true`, `respondents.count: null`, and
  every question is `suppressed` with no figures. A question answered by fewer than five
  people is suppressed on its own. Percentages are of the question's answered count;
  multiple-choice totals can exceed 100%. Text questions report `{answer_count,
  public_excerpts}` only. No combined percentage across questions is computed.

### Push updates (WebSocket)

`ws(s)://<api host>/ws/v1/surveys/{id}/results/`. It is not HTTP, so it is not in the
OpenAPI schema. The handshake must carry an allowed `Origin`
(`UNIVOX_WEBSOCKET_ALLOWED_ORIGINS`, by default the CSRF trusted origins; a missing or other
origin is refused) and authenticates with the session cookie. You may subscribe to any
survey you could open over REST.

| Direction | Message |
|---|---|
| server → client | `{"type": "subscribed", "survey", "status", "results_available", "version", "suppressed"}` on connect, and in reply to `sync` |
| server → client | `{"type": "results.changed", "survey", "version", "suppressed"}` when the released results changed (only to viewers who may see them) |
| server → client | `{"type": "survey.changed", "survey", "status", "results_available", "version", "suppressed"}` after a lifecycle change |
| client → server | `{"type": "ping"}` → `{"type": "pong"}`; `{"type": "sync"}` → `subscribed` |

Messages never contain counts, answers or identities: refetch the REST results, which
re-authorize every time. `suppressed` is `true` below the five-respondent threshold (for
example after a withdrawal takes a survey from five to four) and `null` when results are not
available to you: **clients must then discard every figure they display.** It never says
how many responded. `version` is an opaque value that changes only when the released,
already suppressed document changes, so it does not tick with each response below the
threshold. `results.changed` notices are coalesced per connection
(`UNIVOX_RESULTS_NOTIFY_COALESCE_SECONDS`, default 2); `survey.changed` is sent at once and supersedes a pending notice. Close codes: 4400 bad frame (512
bytes at most; only `ping` and `sync`), 4401 the session ended, 4403 access lost (checked
again on every event), 1011 Redis unavailable.

**Reconnect guidance:** reconnect with exponential backoff (1 s, doubling to 30 s, with
jitter). After `subscribed`, compare `version` with the version of your last fetch and
refetch if it differs. On 4401 sign in again; on 4403 stop. If Redis is down, REST keeps
working: poll `GET /results/` sparingly until the socket reconnects. Render's free tier may
sleep, which drops sockets (CLAUDE.md).

### Administration (Phase 3, Admin only)

| Method | Path | Notes |
|---|---|---|
| GET | `/admin/surveys/{id}/participation/` | `respondents`, `withdrawn`, `revised` (each `{count, suppressed, minimum}`, withheld below five), snapshot time and reason, retention steps done, moderation counts by state. |
| GET | `/admin/participation-stats/` | The same for every published or removed survey, paginated, newest first; `?status=`. |
| GET | `/admin/submission-attempts/` | Refused attempts in the last `?days=` (1–90, default 7), optional `?survey=`: `by_reason[] {survey, reason, count}` and `top_sources[] {source, count}`. `source` is a keyed fingerprint of the client address; no account, IP or answer is stored. |
| GET | `/admin/text-moderation/` | Queue, oldest first. Filters `status, survey, question`. Items show `text` (raw, only while `PENDING`), `flags` (stored finding codes), `findings` (codes, severities, spans), `public_text`, `rejection_reason`, `created_on`, `decided_at`. No respondent or submission data. |
| GET | `/admin/text-moderation/{id}/` | |
| POST | `/admin/text-moderation/{id}/approve/` | `{public_text, confirm_deidentified: true, acknowledge_findings?, note?}` publishes the edited version. 400 `identifier_remains` while an email, phone, ID-like number, link or handle remains; 400 `findings_not_acknowledged` for softer findings; 409 if not pending or the survey cannot publish text. |
| POST | `/admin/text-moderation/{id}/reject/` | `{reason, note?}`; reasons `CONTAINS_IDENTIFIERS, CANNOT_DEIDENTIFY, HARMFUL, OFF_TOPIC, OTHER`. |
| GET | `/admin/maintenance-runs/` | Scheduled-maintenance log (counts only). Filters `task, status, dry_run, trigger`. |
| GET | `/admin/maintenance-runs/{id}/` | |
| GET | `/admin/surveys/` | New filter `?revocation_cancelled=true` (D-034). The detail now includes `revocation_cancellation` `{cancelled_at, reason, history[], exempt_from_inactive_draft_cleanup}`. |

Moderation decisions are audited (`text_moderation.approved` and `.rejected`, with the actor
and the note, never the text). Refused submissions are audited as `response.rejected`
without actor, IP or user agent. Accepted submissions, revisions and withdrawals are not
audited per person.

### Results access matrix

| Viewer | LIVE | AFTER_PARTICIPATION | AFTER_CLOSING |
|---|---|---|---|
| Visitor (audience `EVERYONE`) | while active and after | never | after closure |
| Eligible member (`EVERYONE` or `ELIGIBLE_MEMBERS`) | while active and after | after their own counted submission, also after closure (D-031). After the 30-day participation-record deletion through a results entitlement (D-036), until the end of the 4-year archive measured from closure. Surveys cleaned before activation have no entitlements | after closure |
| Ineligible member (`ELIGIBLE_MEMBERS`) | never | never | never |
| Members and visitors (`CREATORS_AND_ADMINS`) | never | never | never |
| Active creator of the organization | always once opened (oversight) | same | same |
| Administrator | always once opened, removed surveys too (oversight) | same | same |

Every cell is subject to the five-respondent threshold, and nothing is shown before a
survey opens. A creator whose assignment ended (revocation included) falls back to the
public rules. Withdrawn participants, re-registered accounts after account withdrawal, and
removed surveys never qualify through an entitlement.

### CSV import format

Header row (any order, case-insensitive). Required: `institutional_email, full_name,
member_type, college_code`. Optional: `institutional_id, year_level, status`.

```csv
institutional_email,full_name,member_type,college_code,year_level,institutional_id,status
alon.kalaw@cmu.edu.ph,Alon Kalaw,STUDENT,CAS,1,2024-0001,ACTIVE
diwa.lacson@cmu.edu.ph,Diwa Lacson,FACULTY,COE,,F-0003,ACTIVE
```

- UTF-8 (a BOM is fine), at most 1 MiB and 5,000 data rows (configurable), `.csv` name.
- The upsert is keyed by institutional email. Importing the same file twice reports every row as `unchanged`.
- Bad rows are skipped and reported as `{row, institutional_email, errors}`; good rows still apply unless `dry_run` is true.
- Cells starting with `=`, `+`, `-`, `@`, tab or CR are rejected (formula injection), and echoed values are prefixed with `'`.
- The response: `{dry_run, total_rows, created, updated, unchanged, rejected, errors[], errors_truncated}`.

## Management commands

| Command | Purpose |
|---|---|
| `migrate` | Apply schema migrations (idempotent). |
| `grant_administrator <email> --reason "..."` | Bootstrap the first administrator (audited, `source: cli`). |
| `provision_administrator <email> --reason "..." [--reset-password]` | Create (or reset the password of) an independent non-institutional administrator; hidden password prompt; idempotent; audited (D-047). |
| `seed_demo_data [--students N] [--faculty N] [--with-accounts --password P]` | Fictional demo colleges and records; with `--with-accounts`, also the `demo.admin`, `demo.creator` and `demo.participant` accounts, a demo organization and eight demo surveys (draft, scheduled, active, closed and removed; student-only, faculty-only, college- and year-level-restricted, multi-question, one with a cover), plus eight Phase 3 results surveys answered by twelve fictional `demo.respondentNN` accounts that cannot sign in (zero, three, five and nine respondents, revisions, withdrawals, a closed snapshot, moderated public text, private text, different timings and audiences). Surveys and their responses are created once and kept on later runs. Refuses production settings. |
| `retention_cleanup [--dry-run] [--task unverified-accounts\|expired-otps\|audit-events\|inactive-drafts\|raw-text-responses\|participation-records\|results-entitlements\|maintenance-runs\|all]` | D-013/D-026 retention. Idempotent, audited, never automatic at startup. `inactive-drafts` deletes drafts untouched for 12 months with their covers, **except drafts cancelled by revocation (D-034)**. `raw-text-responses` and `participation-records` act 30 days after a survey's end (the latter first writes D-036 results entitlements when enabled); `results-entitlements` deletes expired ones and those of removed surveys. A full run also reports (never deletes) archive-expired surveys and kept D-034 drafts. Shares the maintenance advisory lock. |
| `run_survey_lifecycle [--dry-run] [--loop SECONDS]` | Activates scheduled surveys whose start has passed and closes those whose end has passed (freezing their snapshot). Idempotent and safe to run concurrently. |
| `run_maintenance [--dry-run] [--task lifecycle\|retention\|all] [--force] [--loop SECONDS]` | D-030 scheduled maintenance: lifecycle on every run, retention when the last real run is older than `UNIVOX_MAINTENANCE_RETENTION_INTERVAL_SECONDS` (1 day). Each task runs under a PostgreSQL advisory lock (overlapping runs skip) and is logged in `MaintenanceRun`. Exit code 1 when a task failed. The Compose `scheduler` profile runs it with `--loop 60`. |
| `spectacular --validate --file openapi.yml` | Export the OpenAPI schema. |
