# UniVox — Decision Log

> Restored on 2026-11-23 from the Phase 0 decisions the project owner approved for planning.
> `CLAUDE.md` is the authoritative requirements file. If this log and `CLAUDE.md` disagree,
> `CLAUDE.md` wins until the owner approves an amendment.
> Status values: **Approved** (owner-approved in Phase 0), **Provisional** (approved as an
> academic MVP default, open to revision), **Pending** (not yet decided; must be resolved
> before the milestone named).

## D-001 Development environment — Approved
- Host: Windows 11, PowerShell, Docker Desktop on WSL2. Docker was verified with
  `docker run --rm hello-world`.
- Development runs locally first. No cloud provisioning, external accounts or deployment
  until the owner explicitly approves them.
- The backend runs in Docker (Python 3.13 image), so the host Python version (3.14) is not
  used for the application.

## D-002 Backend stack — Approved
- Python 3.13, Django 5.2 LTS, Django REST Framework, PostgreSQL 17.
- REST API, versioned (`/api/v1/`), with OpenAPI documentation.
- Docker Compose for reproducible local development.

## D-003 Frontend stack — Approved (Phase 5 only)
- React + TypeScript + Tailwind CSS.
- The only visual reference is `design-references/univox-interface.png` (present in the
  repo, 1536×1024). No frontend work happens before Phase 5.

## D-004 Hosting and CI/CD — Approved as a plan; not provisioned
- Frontend: Cloudflare Pages. Backend: Render (Dockerized Django/ASGI). Database: Neon
  PostgreSQL. Source: one GitHub monorepo.
- CI: GitHub Actions on a self-hosted runner (ITSD 85 requirement). A passing CI run is a
  required gate for production deploys; automatic deploys of untested pushes must be
  disabled. The provider-specific gating strategy is finalized before Phase 7.
- Fallback: if the Cloudflare proxy approach fails in later testing, the preferred
  alternative is free same-origin hosting on Render. Under `CLAUDE.md`, switching is still a
  host substitution, so it needs explicit owner approval at the time.
- Render's free tier may sleep when idle. Uninterrupted real-time updates on the free tier
  are not promised.
- No GitHub repository is created yet.

## D-005 Institutional identity — Approved
- Only email addresses ending exactly in `@cmu.edu.ph` may register (exact domain match after
  normalization; subdomains and look-alike domains are rejected).
- Member types: `STUDENT`, `FACULTY`.
- Registration: email OTP verification, then password-based login.
- Password recovery: OTP to the institutional email.
- Email is mocked in development (no real messages sent). A real OTP email provider is
  required before production and is chosen later (see D-020).
- OTP codes expire, are single-use and rate-limited, and are stored hashed, never in
  plain text.

## D-006 Membership eligibility — Approved
- Eligibility comes only from administrator-managed membership records: member type, college
  and year level. Self-declared attributes are never trusted for access control.
- Administrators maintain records by CSV import and by manual editing.
- Development uses only synthetic demonstration data.

## D-007 Organizations and creator access — Approved
- A verified member may request accreditation of an organization by submitting an
  accreditation reference number.
- Administrators approve or reject requests. Each decision records actor, timestamp and
  reason, and is audited.
- Only authorized representatives of accredited organizations may create surveys. Creator
  access is assigned, never self-granted.
- Organization membership and role history are kept.

## D-008 Survey publication — Approved
- Accredited creators publish without a separate survey-approval step.
- Administrators can remove surveys after publication, recording the reason, actor and
  timestamps (see `CLAUDE.md` › Moderation).

## D-009 Response privacy and submissions — Approved (implemented in Phase 3)
- Responses are anonymous to creators. Creators see only aggregates and participation status.
- Each eligible participant has at most one active submission per survey, enforced by
  database constraints and transactional backend logic.
- Revision is optional per survey and replaces the active answer atomically, without
  double-counting.

## D-010 Results — Approved (implemented in Phase 3)
- Exactly three timing modes: `LIVE`, `AFTER_PARTICIPATION`, `AFTER_CLOSING`. The mode cannot
  change after the first response.
- Result audience is configured separately. Timing and audience are both enforced on REST
  endpoints and push channels.
- Public text responses must be anonymized and moderated before display.

## D-011 Multilingual content and AI — Approved direction; implemented in Phase 4
- The interface is in English. Survey content may be in English, Filipino or Cebuano.
- The method to evaluate: a lightweight trained classifier combined with language-specific
  rules.
- Start with a small, manually reviewed labeled dataset, then expand. Report
  precision/recall/F1 where meaningful, along with limitations.
- Recommendations are advisory only. They warn but never block publication, and the
  platform never claims to guarantee neutrality.
- No paid or external AI API is assumed.

## D-012 Privacy architecture for withdrawal — Approved direction
- If a user withdraws while a survey is active, their answers are excluded from that
  survey's results.
- Withdrawal followed by re-registration must not allow a second participation in the same
  survey.
- The design keeps a **participation guard** (proof that a member already participated,
  keyed so it survives account deletion, e.g. a keyed hash of a stable institutional
  identifier) separate from a **respondent key** (an unlinkable pseudonym that ties
  answers together for revision and exclusion). Creators can never join the two.
- Phase 1 builds only the withdrawal and retention foundation. The guard and key mechanics
  that depend on submissions are completed in Phase 3.

## D-013 Retention — Provisional (academic MVP policy, not official CMU policy)

| Data | Default retention |
|---|---|
| Audit events | 12 months |
| Unverified accounts | 7 days |
| Expired OTP records | 24 hours after expiry |
| Participation records | 30 days after survey closure |
| Raw text responses | 30 days after closure |
| Reporter identity links | 90 days after report resolution |
| Inactive drafts | 12 months |
| Closed surveys | Archived for 4 years |
| Inactive membership records | Administrator-configurable; pending policy review |

- Cleanup runs only through explicit, idempotent management commands (with a dry-run
  option). The application never modifies data automatically at startup.
- Development uses synthetic data only.

## D-014 Work discipline — Approved
- Backend first. Stop after each milestone for owner review, and run tests before advancing.
- Ask before every commit. No push, repository creation or deployment without approval.
- No system-level software is installed without approval.
- Phase 1 excludes the frontend, the AI model, the survey response engine and cloud
  deployment.
- Git may be initialized locally only after M1.0 is authorized (see Note N-1).

## D-021 API authentication mechanism — Approved (2026-11-23)
- Django session cookie authentication with CSRF protection. The session cookie is
  `HttpOnly`, `SameSite=Lax`, and `Secure` in production. The CSRF cookie is readable by the
  SPA, which echoes it in the `X-CSRFToken` header.
- CSRF is enforced on **every** unsafe API request, including anonymous ones (OTP request,
  OTP verify, login, recovery), to prevent login CSRF.
- `GET /api/v1/auth/csrf` issues the CSRF cookie. Login rotates the session key (prevents
  session fixation). A password reset changes the session auth hash, which invalidates every
  existing session of that user.
- No bearer tokens are stored in browser JavaScript.
- Cookie scope: production assumes same-origin API calls through the planned Cloudflare Pages
  proxy (D-004). If the proxy approach fails, cross-site cookies (`SameSite=None`) are **not**
  adopted silently; it goes back to the owner, together with the D-004 fallback.

## Phase 1 implementation defaults (2026-11-23) — owner may revise
These are parameter choices within approved decisions, not new architecture. Each one is
configurable or easy to change.

- **OTP (D-005):** 6 digits, 10-minute expiry, 5 wrong guesses lock the code, 60 s resend
  cooldown, at most 5 codes per email per hour. Over-limit requests answer the same neutral
  202. Codes are stored as HMAC-SHA256 under `UNIVOX_OTP_HASH_KEY`. Verification issues a
  single-use, 15-minute ticket for the set-password step.
- **Registration:** an OTP request creates an *inactive, unverified* account row; it is
  removed after 7 days by the D-013 cleanup if never verified. A registration request for
  an existing account sends that address a notice instead of a code.
- **Passwords:** Argon2 hashing; Django validators, minimum length 10.
- **Roles (M1.4):** Participant = verified account linked to an ACTIVE membership record.
  Survey creator = active assignment in an accredited organization. Administrator = platform
  flag, granted by another administrator or the `grant_administrator` CLI. The last
  administrator cannot be revoked and cannot withdraw.
- **Accreditation (D-007):** approval creates or re-accredits the organization but does
  **not** grant creator access; an administrator assigns creators separately. A reason is
  required for approve, reject, revoke, assign and end. Requesters see the decision and
  reason, not the reviewer's identity.
- **Membership records:** student year level 1–6; faculty records have none. A record's
  institutional email cannot change. Accounts link to records by exact normalized email.
- **Withdrawal (D-012):** the anonymized user row stays so history keeps valid foreign
  keys. Email, name, password, sessions, OTPs and role grants are removed, and the
  administrator-managed membership record is unlinked but kept. Audit events keep the
  account id only, within the 12-month audit retention. The participation guard is
  HMAC-SHA256 of the normalized email under `UNIVOX_PARTICIPATION_GUARD_KEY`. It is stored
  alone in `AccountWithdrawal`, with no account id.
- **Audit log:** append-only. The ORM refuses changes and a PostgreSQL trigger rejects
  UPDATE. DELETE exists only for the retention purge. Emails appear only as keyed
  fingerprints.

## D-023 Survey cover-image storage — Approved (2026-11-23)
- Development stores covers in a Docker-mounted local media directory
  (`docker-data/media`, mounted at `/app/var/media`), behind an interchangeable storage
  adapter so a future cloud object store can replace it.
- Uploads are validated (MIME type and actual image content), get safe generated file
  names, and have file-size limits and access controls.
- No paid cloud storage provider is configured.

## D-024 Survey question types — Approved (2026-11-23)
- Types: single choice, multiple choice, rating on a fixed integer scale from 1 to 5,
  short text, long text.
- Every question can be required or optional. Creators can reorder questions and options.
- Multiple-choice questions have configurable minimum and maximum selections, validated on
  the server.

## D-025 Discovery and result audiences — Approved (2026-11-23)
- Public surveys can be discovered by visitors and authenticated users, including users who
  are not eligible to participate. Eligibility information is shown without exposing
  private membership records.
- Result audiences: `EVERYONE`, `ELIGIBLE_MEMBERS`, `CREATORS_AND_ADMINS`.
- Result timing stays an independent dimension: `LIVE`, `AFTER_PARTICIPATION`,
  `AFTER_CLOSING`.
- Phase 3 enforces both audience and timing on the backend.

## D-027 Withdrawal after survey closure — Approved (2026-11-23)
*History:* proposed in Phase 1 as "D-027 proposed policy text — Pending owner approval";
approved on 2026-11-23 as follows.
- Published aggregate snapshots stay unchanged when a member withdraws after closure.
- Personal account associations are removed or severed according to the approved privacy
  policy.
- The participation guard is kept, to prevent duplicate participation if the survey is
  reopened.
- Raw text responses are still deleted under the approved 30-day retention policy.
- Phase 3 implements the response-related behaviour. Phase 2 only keeps the architecture
  compatible (see the Phase 2 defaults below).

The original proposed text, kept for the record:
> If a member withdraws after a survey has closed, the survey's published aggregates are
> not recalculated, because they were already released, and small groups are protected by
> the D-029 threshold. The member's answers lose any link to the account immediately: the
> respondent key is not linked to the account. Raw text answers are still deleted on the
> normal 30-day schedule. The participation guard is kept so that a re-registered account
> cannot answer the same survey again if it is reopened.

## D-028 Administrative removal records — Approved (2026-11-23)
- A minimal, non-personal removal record is kept for the four-year survey archive: survey
  id, removal timestamp and a non-identifying reason category.
- Audit events that identify administrators stay under the 12-month audit retention.
- There is no indefinite retention exception for administrator identities or personal
  information.

## D-031 AFTER_PARTICIPATION results after closure — Approved (2026-11-24)
*History:* Phase 2 implementation default, flagged as an open question; approved on
2026-11-24.
- Results configured as `AFTER_PARTICIPATION` stay restricted to participants after the
  survey closes. Closure alone does not unlock them for non-participants.
- The separately configured results audience and the privacy safeguards always apply.
- Authorized creators and administrators have oversight access to available aggregates
  (D-033), subject to small-group suppression and anonymity requirements.
- Implemented in the rule service `results_access`. The result engine itself is Phase 3.

## D-032 Surveys of a revoked organization — Approved (2026-11-24)
*History:* Phase 2 default "published surveys keep their schedule" (owner might prefer
automatic closure); replaced on 2026-11-24.
- Revoking accreditation closes the organization's active surveys
  (`close_kind = REVOKED`) and cancels its scheduled surveys, which return to `DRAFT`, so
  they cannot activate later.
- Survey metadata (including the planned schedule), existing removal records and audit
  history are kept. Every closure and cancellation is audited, and the revocation event
  records the counts.
- It runs in the same transaction as the revocation (atomic). Running it again changes
  nothing (idempotent).
- A revoked organization cannot create or publish surveys: creator assignments end, and
  readiness reports `organization_not_accredited`. Re-accreditation plus a new creator
  assignment allows publication again.
- Surveys are **not** marked `REMOVED`. Removal stays a separate administrative action.
- Due transitions are applied first. A survey whose start already passed is closed rather
  than cancelled; one whose end already passed is closed as scheduled.

## D-033 Creator and administrator aggregate access — Approved (2026-11-24)
*History:* Phase 2 implementation default; approved on 2026-11-24.
- Active creators of the owning organization and administrators may access the available
  aggregate results whatever the survey's public release timing.
- This never authorizes access to respondent identities, raw private responses,
  suppressed small-group results (D-029) or unmoderated public text.
- `results_access` marks such decisions `oversight=True`. The Phase 3 results engine must
  apply all of these protections to every decision, oversight included.
- Former creators (assignment ended, for example by revocation) lose oversight access.
  Administrators keep it, including for removed surveys.

## D-022 Push transport and shared cache — Approved (2026-11-24)
*History:* pending since Phase 0 ("Django Channels WebSockets vs. SSE, and whether Redis is
needed; the same choice decides the shared cache for production throttling"). Approved on
2026-11-24 as follows.
- Real-time result updates use **Django Channels WebSockets**.
- **Redis** is the shared channel layer and the shared cache for production-relevant
  authentication and API throttling. Locally it runs in Docker Compose and is configured
  through environment variables (`REDIS_URL`). No cloud infrastructure is provisioned.
- WebSocket connections authenticate with the existing session cookie (D-021), validate the
  `Origin` header against an explicit allow-list, and are authorized per survey. Unauthorized
  viewers cannot subscribe to results.
- Individual answers and respondent identities are never broadcast. Event payloads are
  bounded. Clients reconnect and resynchronize; Redis outages degrade gracefully and are
  documented, together with the future production configuration.

## D-026 Archived text responses — Approved (2026-11-24)
*History:* pending since Phase 2 ("fate of moderated public text in the 4-year archive, given
raw text is deleted 30 days after closure"). Approved on 2026-11-24 as follows.
- Raw text responses are deleted **30 days after survey closure**.
- Only explicitly approved, de-identified public text is retained, and only when the survey's
  settings and the applicable privacy policy permit it.
- Private text never becomes public. Public text needs moderation approval.
- Moderation identifies and removes personal identifiers and potentially identifying
  contextual details. De-identification is never claimed to guarantee absolute anonymity.
  If safe de-identification cannot be established, the text is neither published nor
  archived.
- Consent, withdrawal and retention rules are respected. Retention operations are idempotent
  and auditable. Raw text is never retained indefinitely.

## D-029 Minimum aggregation threshold — Approved (2026-11-24)
*History:* pending since Phase 0. Approved on 2026-11-24 as follows.
- Aggregates are released only when at least **five distinct valid respondents** contribute.
  The threshold applies to public, eligible-member, creator and administrator views alike.
- Count distinct valid respondents, not answers. Withdrawn and invalid submissions are
  excluded. Revisions never increase respondent counts.
- Unsafe subgroup breakdowns are suppressed. Inference through filters, percentages, totals,
  metadata or complementary calculations is prevented. Privacy is re-evaluated after
  revisions and withdrawals. When disclosure safety is uncertain, suppress.
- The threshold is a minimum safeguard, not a guarantee of anonymity.

## D-030 Production scheduling — Approved (2026-11-24)
*History:* pending since Phase 2 ("production scheduler for survey lifecycle transitions").
Approved on 2026-11-24 as follows.
- Scheduled work runs as **idempotent Django management commands** started by a dedicated
  scheduled worker or a cron-compatible mechanism. The production host is still open.
- The existing local scheduler stays. Phase 3 extends scheduled maintenance.
- Concurrent runs must not conflict; repeated runs are safe; runs are logged; frequencies and
  recovery are documented.

## D-034 Drafts cancelled by accreditation revocation — Approved (2026-11-24)
*History:* new on 2026-11-24 (the identifier D-034 was the next free one).
- Surveys returned to `DRAFT` because their organization's accreditation was revoked
  (D-032) keep a durable cancellation marker with the reason, and their original schedule
  (published, start and end times) is preserved.
- Ordinary inactive-draft cleanup (D-013, 12 months) never deletes them **until a specific
  retention policy is approved**. No final retention duration is set.
- Administrators can see the marker.

## D-035 Participation-guard identifier — Approved (2026-11-24)
*History:* the Phase 3 report described the guard as derived from the email, while D-012
speaks of "a stable institutional identifier"; the owner asked for verification.
- **Finding:** the authoritative stable identifier is the **normalized institutional email
  of the membership record**. It is required, unique, verified by OTP, and cannot change
  (Phase 1 defaults, D-005, D-006). The university ID (`institutional_id`) is optional, so
  it cannot be the only identifier. The email-based guard therefore matches the approved
  architecture and stays.
- **Correction:** when the linked record has a university ID, a second guard keyed on the
  normalized ID (whitespace removed, upper case) is stored too, under the same guard key with
  its own domain separator. Either guard blocks a second submission, so replacing a record
  with one under a new email but the same ID no longer allows answering again.
- **Compatibility:** guards written before D-035 hold only the email guard and keep working
  unchanged. Nothing is migrated, regenerated or deleted. The existing rotation support
  (`*_PREVIOUS`) covers both kinds.

## D-036 AFTER_PARTICIPATION results entitlements — Approved (2026-11-24), retention period approved the same day
*History:* Phase 3 removed participants' access to `AFTER_PARTICIPATION` results 30 days
after closure, when participation records are deleted. D-031 sets no such expiry.
- When participation records are deleted (30 days after a survey's end, D-013, unchanged),
  each counted respondent of an `AFTER_PARTICIPATION` survey gets a **results entitlement**:
  `HMAC(UNIVOX_RESPONDENT_KEY_SECRET, "results-entitlement" + respondent key)`, written just
  before that key is erased. Stored: survey id, the keyed value, the day it was written,
  and an expiry. It holds no answers, no text, no account id, and no link to a submission.
  It is not the guard and is never returned by the API.
- It only satisfies the "after participation" timing. Audience, the five-respondent
  threshold and removal rules apply as before. Account withdrawal deletes it. Removed
  surveys and expired rows are purged by the `results-entitlements` retention task.
- **Retention period — Approved (2026-11-24):** until the end of the four-year
  closed-survey archive, **measured from survey closure** (`Survey.archive_until`: closure
  + 4 calendar years; a 29 February closure ends on 28 February when the target year has
  none). `UNIVOX_RESULTS_ENTITLEMENT_RETENTION_DAYS = 1461` (the default, also set in
  Compose and `.env.example`) is never shorter than four calendar years, and every expiry
  is capped at the archive end, so the effective expiry is exactly the archive end. It is
  never counted from the day the entitlement is written. Without a recorded closure no
  entitlement is written. `0` disables new entitlements.
  *History:* first recorded as "approved in principle; retention period pending" with the
  setting disabled (0).
- **Historical surveys:** surveys whose participation records were deleted before
  activation have no respondent keys left, so no entitlement can be created for them and
  nothing is restored. Their participants no longer see `AFTER_PARTICIPATION` results;
  creators and administrators keep oversight.

## D-037 Public text moderation — Approved (2026-11-24)
- Only administrators approve or reject text intended for public display. Survey creators
  cannot moderate, not even their own surveys.
- Only an approved, de-identified copy is shown. Pending and rejected text is never public.
  Moderation respects visibility, results access, withdrawal and retention, and is audited
  without the text. *(Implemented in Phase 3 and verified; no code change.)*

## D-038 Private text responses — Approved (2026-11-24)
- Only currently assigned creators of the owning organization read private text, subject
  to the results rules. Administrators, former creators, other organizations and the public
  cannot.
- The five-respondent threshold applies per question. After closure, the texts still held
  must also number at least five.
- No identities, HMAC values, ids, timestamps or links between questions are returned.
  Direct identifiers and likely names in the text are replaced by placeholders
  (`[removed: email]`, and so on), and each item lists what was removed.
- Private text is **not** guaranteed anonymous: authors may describe themselves in ways no
  screener catches. The 30-day raw-text retention and withdrawal apply.

## D-039 Withdrawal confirmation — Approved (2026-11-24)
- Withdrawing a survey response requires the exact word `WITHDRAW` (case-sensitive, no
  extra spaces). Otherwise the request is refused with an explanation that withdrawal is
  permanent and that the member cannot answer the survey again. Withdrawal stays
  idempotent; the active and closed rules (D-027) and snapshots are unchanged. Withdrawals
  are not audited per person.

D-034 was **reaffirmed on 2026-11-24** (twice, the second time with the D-036 retention
approval): revocation-cancelled drafts are kept, with marker,
reason and original schedule, until a final retention period is approved. Neither
`retention_cleanup` nor `run_maintenance` deletes them.

## Phase 2 implementation defaults (2026-11-23) — owner may revise
These are parameter choices inside approved decisions, not new architecture.

- **Lifecycle:** `DRAFT → SCHEDULED | ACTIVE` (publish), `SCHEDULED → ACTIVE` (scheduler at
  `starts_at`), `SCHEDULED → DRAFT` (creator cancels the schedule; no responses can exist
  yet), `ACTIVE → CLOSED` (scheduler at `ends_at`, or manual close by a creator or an
  administrator), and `SCHEDULED | ACTIVE | CLOSED → REMOVED` (administrator only).
  `REMOVED` is terminal. **Reopening a closed survey and restoring a removed one are
  deferred** until their behaviour is specified (Phase 3 participation guards and
  aggregate snapshots). Only drafts can be deleted.
- **Locking:** Phase 2 locks substantive fields at publication, which is stricter than
  "once responses exist". After publication only `description`, the cover image, its alt
  text and `ends_at` (while scheduled or active, and still in the future) can change, and
  each change is audited.
- **Discovery:** `PUBLIC` surveys are listed to everyone; `ELIGIBLE_ONLY` surveys are
  listed only to signed-in members who are eligible, and return 404 to everyone else.
  Drafts and removed surveys never appear in discovery. Scheduled surveys show metadata
  and question count, but not their questions, until they open.
- **Results access (service only, enforced in Phase 3):** active creators of the owning
  organization and administrators may always see aggregates (CLAUDE.md: creators see
  aggregated results). Other viewers need both the audience and the timing rule.
  `AFTER_PARTICIPATION` is applied strictly: closing the survey does not open results to
  non-participants. **Approved as D-031 and D-033 (2026-11-24).**
- **Text responses:** private by default. `PUBLIC_AFTER_MODERATION` releases a text answer
  only once Phase 3 moderation approves it.
- **Scheduler:** `manage.py run_survey_lifecycle` applies due activations and closures and
  is idempotent. In development it runs by hand or in the opt-in Compose `scheduler`
  profile. Production scheduling is chosen in Phase 7. Read endpoints also compute the
  effective state from the timestamps, so a late scheduler never shows an expired survey
  as open.
- **Covers:** JPEG, PNG or WebP; at most 1.5 MiB (below the 2 MiB request cap); from
  320×180 up to 4096×4096 pixels; one frame. Covers are re-encoded, which strips EXIF and
  other metadata, and are served only through an access-checked API endpoint.
- **Limits:** 50 questions per survey, 2–20 options per choice question; prompt 500
  characters, option label 200; short text answers 1–500 characters (default 200), long
  text answers 1–5000 (default 2000).
- **Revoked organizations:** a survey cannot be created or published for an organization
  that is not accredited. Surveys published before a revocation keep their schedule;
  revocation ends every creator assignment, so only administrators can then close or remove
  them. **Superseded by D-032 (2026-11-24):** revocation now closes active surveys and
  cancels scheduled ones.

## Phase 3 implementation defaults (2026-11-24) — owner may revise
These are parameter and design choices made inside the approved decisions (D-009, D-010,
D-012, D-013, D-022, D-026, D-027, D-029, D-030, D-031, D-033). The items once marked
"(review)" were resolved on 2026-11-24 by D-036 to D-039.

- **Identifiers (D-012, D-035).** Survey guard = HMAC-SHA256(`UNIVOX_PARTICIPATION_GUARD_KEY`,
  survey id + normalized institutional email), plus a university-ID guard when the record
  has an ID (D-035); stored alone with the survey id and the *day*, never joined to answers. Respondent key = HMAC-SHA256(`UNIVOX_RESPONDENT_KEY_SECRET`,
  a new separate secret, survey id + a random per-account salt). Neither is ever returned
  by the API, logged or broadcast. Production refuses weak or reused values for both.
- **Key rotation and recovery.** Set the old value as `*_PREVIOUS` while rotating; lookups
  accept both, new rows use the current key. Rotating the guard key without `*_PREVIOUS`
  would let members answer *active* surveys again; rotating the respondent secret without it
  makes current answers unreachable for view, revision and withdrawal (the guard still blocks
  a second answer). If a key is lost, close every active survey before issuing a new one.
- **Account withdrawal.** Active surveys: the member's responses are withdrawn (answers
  deleted). Closed or removed surveys: the snapshot is frozen and the link severed; answers
  stay anonymous and raw text follows the 30-day rule (D-027). Approved public text from the
  member is withdrawn everywhere (D-026, respect withdrawal). The salt is erased; guards stay.
- **Response withdrawal** (one survey) is final: the guard stays, so the member cannot answer
  again. Answers and raw text are deleted at once, while active or after closure. After
  closure the frozen snapshot keeps the released results unchanged (D-027) and the link is
  severed. A confirmation (`"WITHDRAW"`) is required (approved as D-039).
- **Revision** needs `allow_response_revision`, an open survey and current eligibility; it
  replaces the whole questionnaire. Only a revision number and a day are recorded; earlier
  answers are not kept (data minimization). No post-closure revisions.
- **Duplicate prevention.** The survey row lock (`select_for_update`, the same lock every
  lifecycle transition takes) serializes a member's requests; unique constraints on
  (survey, guard) and (survey, respondent key) are the database backstop. `Idempotency-Key`
  lets a client retry a submit safely (200 with the original result instead of 409).
- **Audit.** Accepted submissions, revisions and withdrawals are deliberately **not** audited
  per person. Refused attempts are audited without actor, IP or user agent: survey, reason
  code and a keyed 16-hex fingerprint of the client address.
- **Threshold (D-029)** applies to the survey (distinct counted respondents) and to each
  question (respondents who answered it). Below five, no counts, percentages, means, totals
  or answered counts are released to anyone; the respondent total shows as withheld. There
  are no filters or subgroup breakdowns: submissions store no membership attributes, so
  breakdowns cannot be computed. Per-option counts are shown once a question passes the
  threshold (no cell-level suppression). Administrative counts (withdrawn, revised) are
  banded the same way.
- **Snapshots (D-027).** Frozen when a survey stops accepting responses (closure, scheduled
  end, revocation closure, removal while active), and before any withdrawal or retention step
  touches a survey whose end passed. Closed-survey results always come from the snapshot.
- **Text release.** Public text: only for `PUBLIC_AFTER_MODERATION` surveys, only the
  moderator's de-identified copy, only to viewers allowed to see results, and only when the
  survey and the question pass the threshold. **Administrators moderate**; creators do not
  moderate their own surveys' text (approved as D-037). Creators read text only of `PRIVATE`
  surveys, threshold-gated, shuffled, without ids or times, with identifiers redacted
  (approved and extended as D-038). Administrators never read private raw text (D-033); they
  read raw text only in the moderation queue.
- **Moderation.** States PENDING, APPROVED, REJECTED, WITHDRAWN, EXPIRED. Approval requires
  `confirm_deidentified`; it is refused while the deterministic screener finds a direct
  identifier (email, phone, ID-like number, link, handle) in the public version, and softer
  findings (self-identification, a titled name, contextual details) must be acknowledged.
  The screener is an aid, not a de-identification guarantee. Moderator identity and notes are
  kept only in the 12-month audit log.
- **Retention (D-013, D-026).** 30 days after a survey's end: raw text deleted, pending
  moderation expires, approved public text kept (except for removed surveys, where it
  expires); participation guards, withdrawn shells and revision metadata deleted, and all
  remaining answers severed from respondent keys. `AFTER_PARTICIPATION` access after that
  point is handled by D-036 (results entitlements; disabled until its retention period is
  approved). Counted
  anonymous answers and snapshots stay with the closed-survey archive. Archive deletion after
  4 years is **reported, not performed**, until a procedure is approved.
- **Push (D-022).** WebSocket path `/ws/v1/surveys/{id}/results/`. Notifications carry no
  data: `results.changed` with an opaque keyed version that changes only when the released
  (suppressed) document changes, and `survey.changed`. Every event re-checks the session and
  access; lost access closes the socket (4403/4401). Per-connection coalescing (2 s default).
  Redis outage: notifications are dropped and logged, throttles fall back to per-process
  memory, `/health/ready` reports `redis: down` and stays 200.
- **Scheduling (D-030).** `run_maintenance` runs lifecycle every invocation and retention at
  most daily, each under a PostgreSQL advisory lock; runs are logged in `MaintenanceRun`
  (12-month retention). The Compose `scheduler` profile now runs `run_maintenance --loop 60`.
- **ASGI server.** Daphne replaces Gunicorn (HTTP and WebSockets in one process) in the
  production image; `runserver` serves ASGI in development.

## Phase 4 implementation defaults (2026-11-24) — owner may revise
Choices made inside approved decisions (D-003, D-021, D-022, D-025, D-029, D-031, D-033,
D-036 to D-039) while building the frontend. No business policy was changed.

- **Stack (D-003).** React 19 + TypeScript (strict) + Tailwind CSS 4 on Vite 8, React Router
  7, TanStack Query 5, react-hook-form + zod, lucide icons. TypeScript stays on 5.9 because
  the OpenAPI type generator and typescript-eslint do not support 6/7 yet. ESLint stays on
  9 because `eslint-plugin-jsx-a11y` does not support ESLint 10; it is a development tool
  only. npm with an exact-pinned lockfile.
- **No chart library.** Results are horizontal bars drawn with CSS, each with its label and
  value as visible text, plus a table alternative. No tooltips or hidden attributes carry
  figures, so suppressed values cannot leak through a chart widget.
- **Same-origin in development (D-021).** The browser uses only `http://localhost:5173`;
  Vite proxies `/api` and `/ws` to Django. Cookies, CSRF and the WebSocket Origin check
  behave as with the planned production proxy. `localhost` and `127.0.0.1` are not mixed.
- **Session handling.** Nothing renders until `GET /auth/me` answers. Login, logout, any 401
  and any change of roles, organizations or membership drop every cached server response;
  query keys also carry the account id.
- **Results state (D-022, D-029).** Figures live in component memory only, never in the query
  cache or browser storage. A push notice with `suppressed` not `false`, a lost connection,
  4401 or 4403 clears them before revalidating over REST. Responses carry a sequence number
  so an older answer can never restore withheld figures. While disconnected, REST is
  re-checked every 30 s (the API's "sparingly"); offline, figures stay hidden.
- **Questionnaire.** One question per step and a review step; nothing is saved before submit
  (no draft-answer storage). `Idempotency-Key` per questionnaire visit, reused on retry.
- **My Responses.** Built from `viewer_participation` on the survey list. Surveys the member
  can no longer discover are not listed; no new identity-linked history was added.
- **Creator colleges list.** New read-only `GET /api/v1/creator/colleges/` (active creators;
  code and name of active colleges) because creators set eligibility by college code and the
  list existed only under `/admin/`. Tests and a permission-matrix row added.
- **Photos and branding.** No university photos or logos. The backdrop is an original
  gradient; the mark and wordmark are original SVG/CSS following the reference.
- **Browser tests** run against an isolated Compose project (`univox-e2e`, API on 8100, its
  own volume, media and mail folders, higher throttles, no notice coalescing), reset and
  reseeded per run. The development database is never touched.

## D-040 GENES (GenerateSurveys) replaces the question-quality assistant - Approved (2026-11-24)
- Phase 5 is an AI survey generator: an active creator of an accredited organization describes
  a survey (prompt, question count, language, audience wording) and receives an unsaved draft
  with title, description and ordered questions of the five existing types.
- Provider: Google Gemini API, **free tier only**, REST `generateContent` with a JSON response
  schema (no SDK, so no new dependency). Default model `gemini-3.5-flash-lite`, configurable
  with `GEMINI_MODEL`. `GEMINI_API_KEY` is read by the backend only. No paid fallback.
- Output is untrusted: validated strictly server-side; the creator's text is passed as quoted
  subject matter. Only the prompt, language, audience wording and count go to Google; no
  responses, identities, memberships or existing survey data.
- Nothing is created, overwritten or published by generation. "Use this draft" creates a new
  draft through the ordinary endpoints; the audience text never sets eligibility.
- Cost control: per-account throttle `genes_user` (10/hour), bounded sizes, one retry on
  transient server errors only (never on quota errors), tests always mocked, test settings blank
  the key.
- Free-tier prompts may be used by Google to improve its products; the UI tells creators not to
  enter personal or confidential information. Revisit before production.
- Future, optional: question-quality analysis and single-question regeneration.
- Phase 4 is approved for progression; manual acceptance and refinements move to Phase 6.

## D-041 Phase 6 authorization and acceptance status - Approved (2026-11-24)
- Phases 0-3 accepted for progression. Phase 4 implemented and approved for progression;
  final manual acceptance and remaining refinements are deferred to Phase 6.
- Phase 5 GENES approved for progression **with a qualification**: implementation and mocked
  tests pass, but **successful live survey generation is unverified**. Latest owner browser
  test (model `gemini-3.5-flash-lite`, 60 s deadline): upstream HTTP 503 UNAVAILABLE, mapped to
  HTTP 502 after 13.85 s. Live GENES must not be claimed as passed. The Question-Quality
  Assistant stays an optional future enhancement, outside Phase 6.
- Phase 6 (integration, testing, debugging, hardening) is authorized to run continuously,
  including necessary fixes and verified local commits. No push, deployment, paid service,
  live Gemini request, database/volume deletion or Phase 7 work.
- Phase 6 test environment: Compose project `univox-e2e-p6` (API 8300, DB 55436, frontend
  5176, media/mail under `docker-data/p6-*`), with `GEMINI_API_KEY` forced empty.

## Pending decisions (not covered by the restored Phase 0 list)

| ID | Decision | Needed before |
|---|---|---|
| D-020 | Production OTP email provider (free tier, no payment method). Mailjet API, see D-046 | Deployment (code ready; verified sender needed) |
| — | Final retention period for drafts cancelled by revocation (D-034) | Before such drafts may be cleaned up |
| — | Reopening a closed survey and restoring a removed one (deferred since Phase 2) | Before either is built |

D-023, D-024, D-025, D-027 and D-028 were approved on 2026-11-23, and D-022, D-026, D-029,
D-030 and D-034 on 2026-11-24 (sections above). The superseded "pending" rows for D-022,
D-026, D-029 and D-030 are kept in their *History* lines.

## Notes
- **N-1 (2026-11-23):** A `.git` directory already exists from an earlier session: branch
  `main`, no commits, with local `core.autocrlf=false` and `core.eol=lf`. `.gitignore`,
  `.gitattributes` and `.editorconfig` also exist, untracked. They have not been changed or
  removed. The owner decides in M1.0 whether to keep them.
  **Resolved 2026-11-23:** the owner kept the existing `.git` and config files. The first commit
  includes `CLAUDE.md`, `docs/` and `design-references/univox-interface.png`. Local commits at
  verified milestones are authorized; no remote repository is created or pushed.
- **N-2:** A native PostgreSQL 17 Windows service listens on host port 5432. The Compose
  database must use a different host port or no host binding.
- **N-3:** Phase ordering: `CLAUDE.md` lists "org authorization" under Phase 2. The approved
  Phase 1 plan brings organizations, accreditation requests and creator assignments forward
  into M1.5. Survey-level organization authorization stays in Phase 2.
- **N-4 (2026-11-24): phase numbering.** `CLAUDE.md` lists AI analysis as Phase 4 and the
  frontend as Phase 5. On 2026-11-24 the owner authorized "Phase 4: complete frontend
  development and backend integration" and named the AI assistant as a later phase. The
  owner's instruction is followed: Phase 4 = frontend and integration, Phase 5 = AI analysis.
  Content and scope of both phases are unchanged; only the order is swapped. D-003's
  "Phase 5 only" and D-011's "implemented in Phase 4" refer to the original numbering.
  Phase 3 was recorded as owner-accepted for progression with one qualification (see
  `docs/CHECKLIST.md`).
- **N-5 (2026-11-24): Phase 5 scope.** The owner replaced the planned question-quality
  assistant with GENES (D-040). References above to "Phase 5 = AI analysis" now mean GENES;
  the quality assistant is an optional future enhancement.

## D-042 Phase 7 authorization and acceptance status - Approved (2026-11-25)
- Phases 0-3 accepted. Phase 4 approved for progression. Phase 6 approved for progression.
- **Phase 5 GENES live generation verified by the owner on 2026-11-25** with the existing Gemini
  configuration (`gemini-3.5-flash-lite`): relevant title, description and exactly three questions
  (rating, multiple choice, long text). The owner also confirmed saving the generated draft, editing it
  in the builder, adding the other question types, uploading a cover, survey settings and interactive
  preview. This supersedes the qualification in D-041 for generation itself; regeneration and error
  paths are still part of the deployed acceptance run.
- Remaining manual acceptance is **deferred and consolidated** into the deployed environment
  (`docs/DEPLOYMENT.md` section 10). No deferred test is claimed as passed.
- The AI Question-Quality Assistant stays out of scope.
- Phase 7 preparation is authorized to run locally with verified local commits. **Not authorized:**
  creating remote repositories, pushing, provisioning cloud resources, paid services, live Gemini
  requests, deleting databases or volumes, or deploying.
- CI gate (D-004 finalised): Render `autoDeploy: false` and Cloudflare Pages direct upload (no Git
  integration), so neither host can deploy on its own. `.github/workflows/deploy.yml` runs only after the
  CI workflow succeeded on `main`, for that exact commit, in a `production` environment with owner approval.
- Housekeeping: the stopped one-shot container `univox-e2e-p6-migrate-1` had inherited a Gemini key and was
  removed (container only; all volumes untouched). The owner's live dev stack keeps its key on purpose.

## D-043 Same-origin hosting through a Pages Functions proxy - Proposed (2026-11-25, awaiting owner)
- Problem: Cloudflare Pages and Render are different sites, so session cookies would be third-party.
- Decision: `frontend/functions/` proxies `/api/v1/*` and `/ws/v1/*` to `BACKEND_ORIGIN` (HTTPS only).
  Cookies stay first-party `SameSite=Lax`; CSRF and WebSocket Origin checks use the Pages origin; the
  frontend keeps relative URLs. Forwarded-IP headers are rebuilt from `CF-Connecting-IP`.
- Alternatives rejected: `SameSite=None` cross-site cookies (blocked by Safari/ITP, weaker CSRF
  posture); a custom domain with a shared parent (costs money).
- Cost/limits: Functions share the Workers Free quota of 100,000 requests/day. WebSocket pass-through
  is unverified until the deployed test. Spoofable per-IP throttles when the Render host is called directly.

## D-044 Persistent cover storage in PostgreSQL - Proposed (2026-11-25, awaiting owner)
- Render's disk is ephemeral; Cloudflare R2, S3 and similar need a payment method or a new dependency.
- Decision: `DatabaseStorage` behind the existing `STORAGES["covers"]` adapter (table `StoredFile`),
  selected by `UNIVOX_COVER_STORAGE_BACKEND`. Covers are re-encoded and capped (1.5 MiB), share Neon's 1 GB
  and its backups, and are still served only by the access-checked view. Switching to an object store later
  needs only a different backend setting (and a copy of existing blobs).

## D-045 Maintenance trigger without a host scheduler - Proposed (2026-11-25, awaiting owner)
- Render free has no cron or workers. `POST /api/v1/maintenance/run/` (bearer token, constant-time compare,
  404 on any failure, disabled when unset, throttled) runs the existing idempotent, advisory-locked tasks.
  A GitHub-hosted scheduled workflow calls it every 30 minutes; cron-job.org or a local run are fallbacks.
- No keep-alive pinging (burns free hours). Neon compute budget is documented in `docs/DEPLOYMENT.md` section 7.

## D-042 amendment: deploy gate without environment reviewers (2026-11-25)
- GitHub Free private repositories do not support required reviewers or branch protection. The "production
  environment with owner approval" in D-042 is withdrawn. The gate is now an owner-triggered `workflow_dispatch`
  taking a full commit SHA; the workflow verifies the SHA is on `main` with a successful CI push run, deploys that
  SHA to Render (`ref`) and Pages, and confirms the backend reports the same commit. No automatic deployment anywhere.

## D-043 amendment: unspoofable client IP (2026-11-25)
- The proxy remains. Render appends to a client-supplied `X-Forwarded-For`, so the earlier `NUM_PROXIES=2` scheme was
  bypassable by calling the Render host directly. Now the Pages Function sends the client IP only together with a shared
  secret (`PROXY_SECRET` / `UNIVOX_PROXY_SECRET`); the backend middleware trusts that address only with the right
  secret and otherwise keys on the last `X-Forwarded-For` entry (the one Render added). `UNIVOX_NUM_PROXIES=1`.
  Verification on the deployed service is in the acceptance checklist.

## D-045 amendment: hourly maintenance, corrected Neon budget (2026-11-25)
- Schedule is hourly (`7 * * * *`). Budget (assumptions: 0.25 CU minimum, 5 min suspend delay, ~30 s of work per call):
  ~17 CU-hours/month for maintenance, ~47 with an example 4 h/day of use, against 100 CU-hours; an always-on Neon would use 180.
  The earlier 30-minute estimate (~75) was a miscalculation (~33 by the same method).

## D-046 Production email through Mailjet's HTTPS API - Approved by owner instruction (2026-11-25; Mailjet replaces Brevo)
- Render Free blocks outbound SMTP (ports 25, 465, 587), so SMTP is withdrawn. Production email uses the Mailjet Send API v3.1
  (`https://api.mailjet.com/v3.1/send`; `apps.common.mailjet_email.MailjetEmailBackend`, stdlib, no new dependency). HTTP Basic
  auth from backend-only `MAILJET_API_KEY` and `MAILJET_SECRET_KEY`; sender via `DEFAULT_FROM_EMAIL`. 10 s timeout; https-only;
  redirects refused; both the HTTP status (200) and each per-message `Status == "success"` are validated; no credential,
  code, address or content in logs; neutral 202 unchanged. Development keeps the file-based mock; tests mock the HTTP layer.
- Brevo was replaced because it cannot authenticate free-mail senders and no domain purchase is authorized.
- **Owner verification (2026-11-25):** Mailjet Free account created; dedicated Gmail sender verified; standalone Send API v3.1
  call authenticated; a real test email reached the owner's CMU mailbox **in spam**; dashboard shows 200/day and 6,000/month.
- **Accepted limitation:** a Gmail sender (no owned domain, so no own SPF/DKIM/DMARC alignment) can land in spam. This is an
  accepted prototype limitation, not guaranteed inbox delivery. The verification screens tell users to check spam/junk.
- **Unverified until deployment:** standalone Mailjet delivery succeeded, but application-integrated delivery (the Render
  backend sending OTP mail through this backend class) has not been exercised. D-020 stays open until that test passes.

## D-047 Independent administrator account - Approved by owner instruction (2026-11-25)
- **Need:** a platform administrator (`univox.platform@gmail.com`) who is not a CMU member, so administration does not depend on a personal institutional mailbox.
- **Mechanism:** the existing `User` model, `/auth/login` endpoint, session cookie and `/admin` dashboard are reused. No migration, no new table, no separate login page.
- **The exception is the stored flag, not an email list.** `LoginView` accepts a non-`@cmu.edu.ph` address only when the account has `is_administrator = true` (plus the existing active + verified checks). Any other account outside the domain gets the same generic 401 as a wrong password. Revoking the flag removes the exception immediately.
- **Creation is CLI only:** `manage.py provision_administrator <email> --reason "..."`. Hidden double password prompt, Django password validators and hasher, created active and pre-verified (no OTP, no email), no membership record, no organization role, `is_staff`/`is_superuser` false. Never run at startup or deploy; no default or hardcoded credential.
- **Safe re-runs:** an existing independent administrator is left untouched (no prompt, no reset). An existing ordinary account with that email is refused, never escalated. Institutional addresses are refused (use `grant_administrator`). Audit events `role.administrator_provisioned` and `account.administrator_password_reset` carry reason and source only, never a credential.
- **Password reset:** `provision_administrator <email> --reason "..." --reset-password` (same prompts) for an existing active administrator. It changes the password hash, which ends every session for that account. Public password recovery is unchanged and still institutional-only, so it cannot reach this account; neither can public registration, whose serializers keep the exact-domain check.
- **No participant or creator power:** the role grants no membership, so `get_verified_attributes` is empty and eligibility-gated actions stay closed. Creator access still needs an organization assignment.
- **Residual risk:** this account has no OTP/second factor; its security is the password, login throttling (10/hour per email, 20/hour per IP), CSRF and the audit trail. Use a long unique password. The `@gmail.com` mailbox is not used by the system, so its compromise gives no reset path.

## D-048 Cold-start recovery in the frontend - Approved by owner instruction (2026-11-26)
- **Problem:** after overnight idle the homepage showed "We couldn't load this — Request failed." Diagnostics afterwards were all healthy and a refresh fixed it; a Render Free cold start is the likely (not log-verified) cause. Two retries over ~3 s could not outlast a ~1 min wake-up, and a failed `/auth/me` was treated as "visitor".
- **Decision:** client-side recovery only (₱0; no keep-alive pings, no paid tier). Transient failures (network, read timeout, 502/503/504/52x, `upstream_unavailable`) of GET reads retry with jittered bounded backoff inside one shared ~100 s window (per-attempt timeout 30 s, clipped to the window), then stop with a manual Try again. `/auth/me` is the single start-up probe gating all routes, with a branded "Getting UniVox ready…" screen. Transient failures never clear the session or redirect to login. State-changing requests are never timed out or replayed. Details: `docs/FRONTEND.md` "Cold-start recovery".
- **Limits:** a wake-up longer than ~100 s needs one manual retry; a mutation sent while the backend sleeps fails once with a "starting up" message and must be resubmitted by the user.

## D-049 Carousel motion refinements - Approved by owner instruction (2026-11-26)
- Interaction-only refinement of M4.23, no redesign or new dependency: phone track keeps native scroll-snap and adds per-frame scale/opacity by distance from centre (DOM writes in `requestAnimationFrame`); desktop gains pointer drag (mouse/touch/pen) with follow, flick, spring-back and click suppression, plus a slide-in on change; dots animate. Reduced motion turns interpolation and transitions off. Data fetching and subscriptions stay active-card-only. Details: `docs/FRONTEND.md` "Survey carousel".
- **Limits:** mouse dragging is not added to the phone-width track (touch, trackpad and the dots/keys work there); flick momentum on phones is the browser's own snap physics (one card per flick).

## D-050 One blocking accreditation request per account - Approved by owner instruction (2026-11-26)
- **Rule:** an account may hold at most one PENDING or APPROVED accreditation request, whatever organization name or reference number it enters. REJECTED and WITHDRAWN requests stay in history and do not block. An APPROVED request keeps blocking even after the organization's accreditation is revoked or creator access ends; revocation is never reinterpreted as rejection or withdrawal. Re-accreditation of a revoked organization is therefore requested from a different officer's account.
- **Enforcement:** `submit_request` locks the requester's account row (`SELECT ... FOR UPDATE`) and checks for a blocking request inside the transaction; partial unique constraint `accreditation_one_blocking_per_account` (migration `organizations.0002`) is the backstop. 409 `accreditation_request_exists` with an actionable message.
- **Withdrawal (existing, reused):** owner-only, PENDING only, row-locked so it cannot race an approval/rejection; keeps the request with `withdrawn_at` and an `accreditation.withdrawn` audit event; the UI now asks for confirmation.
- **Throttling:** submissions only, 5 attempts per rolling hour per account and 30 per IP (both configurable), so submit-withdraw-resubmit cycling is bounded without a permanent ban. The reference number remains supporting evidence checked by an administrator, never proof.
- **Migration safety:** `organizations.0002` first runs a read-only check. If any account already holds two blocking requests, it stops with the request ids and changes nothing (the transaction rolls back; Render keeps the previous release). Remediation is an administrator decision (reject or let the requester withdraw the extra pending request). Two APPROVED requests for one account have no API remedy and need an owner decision. Pre-deploy check (Neon SQL, read-only): `SELECT requested_by_id, count(*) FROM organizations_accreditationrequest WHERE status IN ('PENDING','APPROVED') GROUP BY 1 HAVING count(*) > 1;`

## D-051 Additive roster imports with reviewed updates - Approved by owner instruction (2026-11-26)
- **Reused, not rebuilt:** membership records stay administrator-owned and independent of accounts (D-006). Recognition is already automatic by institutional email: `link_user_to_record` runs when an account completes email verification, and `link_record_to_user` when a record is created for an already verified account. Unverified sign-ups are never linked, and `get_verified_attributes` (the only eligibility source) requires a verified, active account and an ACTIVE record. No linking field or approval step was added.
- **Import is additive:** new rows are created, identical rows skipped, nothing absent from the file is touched (no full-roster replacement, no deactivation by omission). An initial roster of 500 plus a supplemental college roster of 15 new members gives 515 records; re-importing either file creates nothing.
- **Updates are reviewed:** rows that differ from a stored record are shown with field-level `from → to` and applied only when the administrator ticks "apply updates" at confirmation. A blank status keeps the stored status, so an inactive member is reactivated only by an explicit ACTIVE cell that the administrator reviewed. A changed university ID is a conflict, never applied by import (edit the record by hand).
- **Preview/confirm:** the preview writes nothing; confirmation re-sends the file, which is re-validated against the current database and pinned to the preview's SHA-256. Invalid and conflicting rows are skipped and listed, never applied. The whole apply runs in one transaction; a unique-key race aborts it (409) with nothing saved.
- **Visibility:** roster stats from one aggregate query; per-record registration status (registered / awaiting email verification / account inactive / not registered), with an unverified sign-up never shown as registered; registration filter; CSV template with synthetic rows; recent-import history read from the existing audit log (counts, outcome, file hash; never file contents or personal data; uploads are not retained).
- **Out of scope (by instruction):** student membership-verification requests, self-assigned attributes, representative import accounts, external CMU integration. Students missing from the roster go to their college representative, who sends a supplemental CSV to the administrator outside UniVox.
- **Limits:** 1 MiB / 5,000 rows per file (existing); each row costs a few queries, so very large files on Neon Free take noticeably longer; split rosters by college if needed.

## D-052 Automatic deployment after green CI - Accepted by owner (2026-12-01); production verification pending
- **Requirement:** the instructor requires automatic deployment after successful checks on `main`.
- **Decision:** `deploy.yml` gains a `workflow_run` trigger on CI `completed`. The job runs only when the CI run
  concluded `success`, its event was `push`, its branch is `main` and its head repository is this repository. It
  deploys `workflow_run.head_sha`. All existing gates are unchanged (SHA on `main`, a successful CI push run for
  exactly that SHA queried from the API, Render deploy-hook `ref`, release SHA confirmed via `/health/live`, Pages
  built from the same checkout, public readiness smoke test). Manual `workflow_dispatch` is kept for recovery/rollback.
- **Ordering:** CI on main cancels older in-progress runs (successes arrive in push order); one deploy at a time
  (`concurrency: deploy-production`, joined only by runs that may deploy; a skipped run gets its own group so it
  cannot cancel a queued deploy); an automatic run is skipped if the live release already contains the commit,
  and refuses (asks for a manual run) if the live release cannot be read and the commit is no longer the tip of main.
- **Runners:** CI stays on the self-hosted Windows runner (ITSD 85). Deploy stays on `ubuntu-latest` as before (private
  repo, GitHub Free 2,000 min/month: about 2 min per deploy plus about 720 min/month for hourly Maintenance).
- **Limits:** if the self-hosted runner is offline, CI waits in the queue and nothing deploys (by design). No branch
  protection on a private Free repository: direct pushes to `main` are possible, but they still deploy only after CI passes.

## D-053 Cold-start reliability - Accepted by owner (2026-12-01); production cold-start verification pending
- **Evidence:** `docs/INFRA_REFINEMENT_PROGRESS.md` (findings F4–F10). Confirmed defects: database connection errors
  became a structured 500 that the frontend treated as permanent; the start-up gate stopped after ~100 s with no
  automatic continuation; every wake ran a full `migrate` that exits the container on a database error; there was no
  database connect timeout; upstream non-JSON 5xx were passed through. Production root cause is **not** confirmed
  (no Render/Neon logs yet).
- **Backend:** `start.sh` runs `migrate --check` first and a full `migrate` only when something is unapplied (or the
  check fails), with up to 4 attempts 5/10/15 s apart; migrations still apply on every deploy that adds them.
  `connect_timeout` 15 s (`DJANGO_DB_CONNECT_TIMEOUT`). `OperationalError`/`InterfaceError` in API views become
  503 `database_unavailable` with `Retry-After: 5` (no driver details leak); other errors remain 500 `server_error`.
- **Proxy:** non-JSON upstream 5xx become 503 `upstream_unavailable`; all 5xx `no-store`; no replay of any request.
- **Frontend:** `database_unavailable` and 2xx HTML are transient; bounded automatic resume after the D-048 window
  (one probe every 20 s while visible, 5 min, also on visible/online); copy "Services may take a moment to become
  available after a period of inactivity." Mutations are still never replayed; only a real 401 signs out.
- **Not done (by instruction):** keep-alive/scheduled traffic, paid tiers, host changes, production env changes.

## D-054 GENES configuration handling, allowances and cooldowns - Implemented (2026-12-04, post-evaluation refinement; production verification pending)
- **Evidence:** production answered 503 `genes_unavailable` "not configured correctly", which the code at release
  `1ac515f` produced only when the provider rejected a non-empty key or request with HTTP 400, 401 or 403. The same
  code, request and model returned HTTP 200 with the development key, so the difference lies in the production
  environment (key value, `GEMINI_*`/`UNIVOX_GENES_*` overrides or an account precondition). It is **not confirmed**
  until the Render log line `GENES provider returned HTTP ...` and variable names are checked.
- **Second defect, reproduced:** the response schema did not require `options`, so a choice question could arrive
  without choices and fail validation. `options` is now required and the prompt states the rule for each type.
- **Configuration:** stray spaces/quotes and a `models/` prefix are removed; an empty, placeholder or non-ASCII key,
  a malformed model name or an unknown thinking level is refused without calling the provider. Logs carry the
  provider status, error reason and model, never the key, prompt or response text. For `FAILED_PRECONDITION` and
  `PERMISSION_DENIED` only, a sanitised copy of Google's message is logged (added 2026-12-04 after production
  logged `FAILED_PRECONDITION` without a reason; location, billing and project causes share that status).
- **Rate limiting** (replaces the 10/hour of D-040, which also counted rejected and failed requests):
  request throttle 40/hour per account; 10 successful drafts per hour; 5 provider failures that cost a call
  (invalid output, timeout, provider fault) per 10 minutes; one generation per account at a time (atomic cache
  lock). A rejected configuration, unavailable model or exhausted quota counts against nobody and pauses provider
  calls for everyone for the cooldown (5 min; 1 min for an unexplained HTTP 400; provider retry delay for quota,
  1-60 min). The pause is keyed to a fingerprint of the configuration, so a corrected setting applies at once.
  Counters live in the throttle cache (D-022): per process if Redis is unavailable.
- **Unchanged:** model `gemini-3.5-flash-lite`, free tier, one bounded retry on provider 5xx/network errors (D-040),
  no model fallback, nothing saved until the creator accepts the draft.
- **Evaluation record:** the completed GENES evaluation and its recorded results describe the system before this
  change and are not restated.

## D-055 Newest-first carousel and circular phone carousel - Implemented (2026-12-04, post-evaluation refinement)
- **Order:** the home carousel asks for `ordering=-published_at` (an existing API option), so the most recently
  published survey is centred on load; equal timestamps are ordered by id. Statuses (`ACTIVE`, `SCHEDULED`) and
  discovery, eligibility and removal rules are unchanged: a published scheduled survey is listed, marked as
  upcoming, as before. A refresh keeps the survey the visitor is looking at.
- **Phones (supersedes the native scroll-snap track of D-049):** native scrolling cannot wrap without cloned cards
  and scroll-position jumps. The phone carousel now positions one DOM node per survey with transforms, wrapping in
  both directions, and shares the desktop's pointer gestures (`touch-action: pan-y pinch-zoom`, so vertical
  scrolling and zoom stay native). Visible arrows return beside the dots. Neighbours are inert; only the current
  card requests results or subscribes. With exactly two surveys one side peeks at rest.
- **Phone layout pass:** fields are 16 px below 768 px (no zoom on focus), dialogs fit and scroll within the
  viewport, the dashboard drawer has a close button, Escape and focus handling, stacked admin tables name each
  value, and long text wraps. Desktop layout and the visual identity are unchanged.

## D-056 Responsive layout rules and Create Survey workspace - Implemented (2026-12-05, post-evaluation refinement; not deployed)
- **Release finding:** D-054 and D-055 were never in production. Pull request 1 stayed open; its green CI run was a
  pull-request run, which by design does not deploy (D-052). Production reported release `1ac515f`.
- **Shared rules:** admin and creator tables switch between table and stacked rows by the width of their own box
  (container queries, 56rem and 48rem), so the dashboard sidebar is counted; at 1024 px the membership table had
  crushed email addresses and cut off Delete. Stacked rows use aligned two- or four-column fields. Metrics are two
  per row on phones; toolbar filters sit two per line; dashboard content is capped at 96rem.
- **Create Survey:** a setup bar (organization and start method); manual creation beside a short next-steps list;
  GENES as brief on the left and loading, placeholder or draft preview on the right from 1024 px, stacked below.
  The disclaimer is compact and keeps the accuracy, privacy and nothing-saved statements. Functions, validation,
  cooldowns and API calls are unchanged; the draft is still edited in the builder.
- **Phones:** survey lists are horizontal rows; long titles are clamped on the carousel card (full on the detail
  page) and no longer overlap its labels; the carousel keeps its dots on one scrolling line and adds a position count;
  detail, questionnaire, account, builder and dialogs are tighter. The settings save bar is pinned only while there
  are unsaved changes.
- **Not changed:** backend, API, data, eligibility, results rules, GENES configuration, visual identity.
- **Verification limits:** Chromium emulation only; no physical iOS or Android device.

## D-057 GENES dual provider with automatic failover - Implemented (2026-12-05, post-evaluation refinement; not deployed)
- **Cause:** production Gemini answers HTTP 400 `FAILED_PRECONDITION: User location is not supported for the API use`.
  Gemini is kept; GroqCloud's free plan is added as an independent alternative. No hosting change, VPN or proxy,
  no billing, no new dependency. Supersedes the single-provider parts of D-040 and D-054.
- **Groq:** `openai/gpt-oss-20b`, OpenAI-compatible chat completions, strict JSON-schema output, `reasoning_effort=low`.
  The output ceiling follows the question count (1800 + 220 per question, at most 6000) because of the
  8,000 tokens-per-minute limit observed on the owner's account.
- **Order:** `UNIVOX_GENES_PROVIDER_ORDER`, default `gemini,groq`; production `groq,gemini`. A provider without a key
  is skipped.
- **Failover:** on location, configuration, authentication, permission, model, quota or size rejections, outages,
  network faults, timeouts and unusable output. Never for invalid input, authorization, application limits or a
  safety refusal. At most providers + 1 HTTP calls per generation within 60 s; a provider with another waiting gets at
  most 35 s. Only the last usable provider is retried, once, on 5xx or network faults. No completed request is replayed.
- **Refusals:** strict output leaves no free-text refusal, so the shared schema has a `declined` flag; it, Groq
  `content_filter`/`refusal`, and Gemini safety block or finish reasons give 422 `genes_refused`.
- **Cooldowns, per provider and configuration fingerprint:** configuration, permission or model 5 min (unexplained
  HTTP 400 1 min); quota: provider delay (Groq 10 s-1 h, default 1 min; Gemini 1 min-1 h, default 5 min); three
  outage-like faults in a row 1 min. After a cooldown one request probes the provider while others skip it.
- **Accounting:** D-054 account limits unchanged. One generation counts once: a draft after failover is one success;
  a generation without a draft counts one failure if any attempt cost a call without output (invalid, timeout, fault,
  refusal); configuration and quota rejections count for nobody.
- **Shared instructions (both providers):** now also require answer options in the survey language, state the
  multiple-choice selection bounds (Groq returned `min_selections: 0`, which validation rejects) and describe
  `declined`. Validation rules are unchanged.
- **Privacy:** the UI says descriptions may be processed by Google Gemini or Groq. Audit events record the provider
  and model that produced a draft.
- **Evaluation record:** the completed GENES evaluation was run with Gemini under the earlier instructions. It is not
  restated and says nothing about Groq. Groq verification is separate: `docs/GENES_DUAL_PROVIDER_EVIDENCE.md`.

## D-058 Compact authentication pages - Implemented (2026-12-05, final refinement; not deployed)
- **Change:** sign-in, registration and password recovery use one centered form. The brand panel, long introduction
  and feature cards are removed; each step keeps a one-line subtitle, the instructions it needs and links to the
  other authentication pages. The sign-in field is labelled "Email address" (independent administrators may use an
  address outside the institutional domain); registration and recovery keep "University email".
- **Unchanged:** authentication logic, eligibility, administrator accounts, OTP rules, sessions and backend security.
- **Also:** the OpenAPI summary of `POST creator/surveys/generate/` had been attached to the creator colleges
  endpoint by a misplaced decorator; both summaries are corrected and the exported schema regenerated.
