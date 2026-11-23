# UniVox API — Phases 1 and 2

Base path: `/api/v1/`. JSON, plus multipart for uploads and image bytes for cover images.
The machine-readable contract is the OpenAPI schema at `GET /api/v1/schema/` (Swagger UI
at `/api/v1/schema/docs/`); this page summarizes it. Phase 1 covers health, authentication,
membership records, roles, audit, organizations and privacy. Phase 2 adds survey authoring,
cover images, publication and lifecycle, public discovery and eligibility, and
administrative survey oversight. Responses, results and push updates arrive in Phase 3.

## Conventions

| Topic | Rule |
|---|---|
| Authentication | Django session cookie `univox_session` (HttpOnly, SameSite=Lax, Secure in production). Decision D-021. |
| CSRF | Every unsafe request (POST/PUT/PATCH/DELETE), **including anonymous ones** such as login, must send `X-CSRFToken` with the value of the `csrftoken` cookie. Get it from `GET /auth/csrf`. |
| Errors | `{"error": {"code": "...", "message": "...", "details": {...}}}`. `details` holds field errors for `validation_error` and `retry_after_seconds` for `throttled`. |
| Status codes | 400 `validation_error` / `business_rule_violation` / `survey_not_ready`, 401 `not_authenticated` / `invalid_credentials`, 403 `permission_denied` (or a specific code such as `self_review_forbidden`), 404 `not_found`, 405 `method_not_allowed`, 409 `conflict` / `survey_locked` / `invalid_transition`, 413 `payload_too_large` (body above `UNIVOX_MAX_REQUEST_BYTES`, about 2 MiB by default), 429 `throttled`, 503 readiness failure. |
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
| POST | `/auth/login` | Public | `{email, password}` → profile. Rotates the session. One generic 401 `invalid_credentials` for any failure; unverified accounts cannot log in. |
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
| POST | `/accreditation-requests/` | Member | `{proposed_name, proposed_acronym?, description?, reference_number}` → 201. 409 if a pending request for the name, or a live request with the reference number, exists. 400 if the organization is already accredited. A request naming a revoked organization re-accredits it. |
| GET | `/accreditation-requests/{id}/` | Member | Own requests only (others → 404). The reviewer's identity is not shown. |
| POST | `/accreditation-requests/{id}/withdraw/` | Member | Pending own requests only (409 otherwise). |

### Administration (`/admin/`, Admin only)

| Method | Path | Notes |
|---|---|---|
| GET, POST | `/admin/colleges/` | Filters `is_active`; search `code, name`; ordering `code, name`. |
| GET, PUT, PATCH, DELETE | `/admin/colleges/{id}/` | DELETE of a college in use → 409. |
| GET, POST | `/admin/memberships/` | Filters `member_type, status, year_level, college` (code), `linked`; search email, name, institutional id; ordering `institutional_email, full_name, member_type, year_level, created_at`. |
| GET, PUT, PATCH, DELETE | `/admin/memberships/{id}/` | The institutional email of a record cannot change. Students need `year_level` 1–6; faculty must have none. |
| POST | `/admin/memberships/import/` | multipart `file` (.csv) and `dry_run` (default **true**). See CSV import below. |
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
| GET | `/surveys/` | Published surveys the viewer may discover. `PUBLIC` surveys are listed to everyone, including ineligible members; `ELIGIBLE_ONLY` surveys only to eligible signed-in members. Default order **chronological** (`starts_at`, oldest first); `?ordering=` `starts_at, ends_at, published_at, title` (prefix `-` to reverse). Filters `organization` (uuid), `language` (`en, fil, ceb`), `status` (`SCHEDULED, ACTIVE, CLOSED`; repeatable). `?search=` title, description, organization name or acronym. Paginated. |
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

### Results configuration (enforced in Phase 3)

`results_timing` and `results_audience` are independent settings, locked at publication. The
rule service `apps.surveys.results_policy.results_access(user, survey, has_participated=…)`
grants access only when **both** pass. `AFTER_PARTICIPATION` stays participant-only after
closure (D-031). Active creators of the organization and administrators have oversight
access to available aggregates whatever the timing (D-033). Such decisions carry
`oversight: true` and never cover respondent identities, raw private responses,
suppressed small groups or unmoderated text. Nothing is shown before the survey opens,
and a removed survey's results are for administrators only. `may_release_text_response` releases a text answer
only when the survey opted in (`PUBLIC_AFTER_MODERATION`) **and** moderation approved it.
Phase 2 exposes no counts.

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
| `seed_demo_data [--students N] [--faculty N] [--with-accounts --password P]` | Fictional demo colleges and records; with `--with-accounts`, also the `demo.admin`, `demo.creator` and `demo.participant` accounts, a demo organization and eight demo surveys (draft, scheduled, active, closed and removed; student-only, faculty-only, college- and year-level-restricted, multi-question, one with a cover). Surveys are created once and kept on later runs. Refuses production settings. |
| `retention_cleanup [--dry-run] [--task unverified-accounts\|expired-otps\|audit-events\|inactive-drafts\|all]` | D-013 retention. Idempotent. Never runs automatically. `inactive-drafts` deletes drafts untouched for 12 months, with their covers. |
| `run_survey_lifecycle [--dry-run] [--loop SECONDS]` | Activates scheduled surveys whose start has passed and closes those whose end has passed. Idempotent and safe to run concurrently. `--loop` is the development scheduler (`docker compose --profile scheduler up -d`). Production scheduling: D-030. |
| `spectacular --validate --file openapi.yml` | Export the OpenAPI schema. |
