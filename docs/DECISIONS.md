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

## D-027 proposed policy text — Pending owner approval
> If a member withdraws after a survey has closed, the survey's published aggregates are
> not recalculated, because they were already released, and small groups are protected by
> the D-029 threshold. The member's answers lose any link to the account immediately: the
> respondent key is not linked to the account. Raw text answers are still deleted on the
> normal 30-day schedule. The participation guard is kept so that a re-registered account
> cannot answer the same survey again if it is reopened.

Phase 3 implements whichever text the owner approves. Phase 1 provides only the
`account_withdrawn` hook.

## Pending decisions (not covered by the restored Phase 0 list)

| ID | Decision | Needed before |
|---|---|---|
| D-020 | Production OTP email provider (free tier, no payment method) | Phase 7 (dev uses a mock) |
| D-022 | Push transport (Django Channels WebSockets vs. SSE) and whether Redis is needed; the same choice decides the shared cache for production throttling (README, Known limitations) | Phase 3 |
| D-023 | Cover-image object storage provider and local adapter | Phase 2 |
| D-024 | Question-type details: multi-select, rating scale (recommended 1–5), required/optional rules, questionnaire UX | Phase 2 |
| D-025 | Ineligible-user discovery and result-audience option set | Phase 2 |
| D-026 | Fate of moderated public text in the 4-year archive, given raw text is deleted 30 days after closure | Phase 3 |
| D-027 | Effect of withdrawal *after* a survey closes (aggregates already published). Proposed text below; **not approved** | Phase 3 |
| D-028 | Keeping administrative removal records beyond the 12-month audit window for archived surveys | Phase 2 |
| D-029 | Minimum aggregation threshold for small groups | Phase 3 |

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
