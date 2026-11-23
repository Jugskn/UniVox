# UniVox API — Phase 1

Base path: `/api/v1/`. JSON only. The machine-readable contract is the OpenAPI schema at
`GET /api/v1/schema/` (Swagger UI at `/api/v1/schema/docs/`); this page summarizes it.
Phase 1 covers health, authentication, membership records, roles, audit, organizations and
privacy. Surveys arrive in Phase 2.

## Conventions

| Topic | Rule |
|---|---|
| Authentication | Django session cookie `univox_session` (HttpOnly, SameSite=Lax, Secure in production). Decision D-021. |
| CSRF | Every unsafe request (POST/PUT/PATCH/DELETE), **including anonymous ones** such as login, must send `X-CSRFToken` with the value of the `csrftoken` cookie. Get it from `GET /auth/csrf`. |
| Errors | `{"error": {"code": "...", "message": "...", "details": {...}}}`. `details` holds field errors for `validation_error` and `retry_after_seconds` for `throttled`. |
| Status codes | 400 `validation_error` / `business_rule_violation`, 401 `not_authenticated` / `invalid_credentials`, 403 `permission_denied` (or a specific code such as `self_review_forbidden`), 404 `not_found`, 405 `method_not_allowed`, 409 `conflict`, 413 `payload_too_large` (body above `UNIVOX_MAX_REQUEST_BYTES`, about 2 MiB by default), 429 `throttled`, 503 readiness failure. |
| Pagination | `?page=N&page_size=M` (default 20, max 100). Lists return `{count, next, previous, results}`. |
| Filtering | Exact-match filters as query parameters; `?search=` free text; `?ordering=field` or `-field`. Each list below names its filters. |
| IDs | UUIDs for users, membership records, organizations, requests and assignments. Integers for colleges and audit events. |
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
| POST | `/admin/organizations/{id}/revoke-accreditation/` | `{reason}` → status REVOKED; every active creator assignment ends (history kept). |
| GET | `/admin/organizations/{id}/representatives/` | Full assignment history of the organization. |
| POST | `/admin/organizations/{id}/representatives/` | `{user, reason}` → 201. Requires an accredited organization and a user with an active membership record. Self-assignment → 403 `self_assignment_forbidden`; a duplicate active assignment → 409. |
| GET | `/admin/representatives/` | All assignments. Filters `organization, user, role, active`. |
| GET | `/admin/representatives/{id}/` | |
| POST | `/admin/representatives/{id}/end/` | `{reason}`. Ending an ended assignment → 409. |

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
| `seed_demo_data [--students N] [--faculty N] [--with-accounts --password P]` | Fictional demo colleges and records; with `--with-accounts`, also `demo.admin`, `demo.creator` and `demo.participant` and a demo organization. Refuses production settings. |
| `retention_cleanup [--dry-run] [--task unverified-accounts\|expired-otps\|audit-events\|all]` | D-013 retention. Idempotent. Never runs automatically. |
| `spectacular --validate --file openapi.yml` | Export the OpenAPI schema. |
