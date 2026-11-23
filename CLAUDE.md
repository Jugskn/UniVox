# UniVox — Authoritative Claude Code Project Instructions

## Project identity
UniVox: A Web-Based Campus Survey and Polling Platform with Real-Time Results and Accredited Organization Management.
Tagline: Your Campus. Your Voice.
Single-university, web-first ITSD 85 project. Workspace on user's Windows PC: `D:\Development\UniVox`. This file is the project's source of truth for agreed requirements. Do not assume code exists until inspected.

## Work discipline
- FIRST inspect repository, available documentation, design references, and environment. Never overwrite existing work without inspection.
- Work backend first, frontend afterward. Plan each phase and obtain user approval before implementing it. Never implement the whole app in one unattended pass.
- For every phase: state plan, affected files, migrations, security considerations, tests, and acceptance criteria; implement only approved scope; run tests; summarize evidence and outstanding risks; ask before moving on.
- Use PowerShell-compatible commands when giving commands to the user. Avoid destructive commands, unsafe database resets, and committing secrets. Do not silently choose paid APIs or services.
- Make feature commits only after verified milestones and user authorization; do not push/deploy without approval.
- Avoid invented requirements and unnecessary features. Document assumptions and ask when choices materially affect security, privacy, cost, or product behavior.
- Keep `docs/DECISIONS.md`, `docs/API.md`, and a milestone checklist current once documentation is authorized.

## Fixed stack
Frontend: React + TypeScript + Tailwind CSS. Backend: Python + Django REST Framework. Database: PostgreSQL. REST API with OpenAPI docs. Git/GitHub, Docker/Compose, GitHub Actions CI/CD, HTTPS deployment. Evaluate push-update technology (authenticated WebSockets via Django Channels vs server-sent events) and choose the simplest solution that actually delivers immediate updates while enforcing permissions. Do not silently substitute periodic polling. Evaluate a free, reproducible NLP solution for survey question analysis before committing to any model/provider. Cover images: optional; target persistent object storage, with a local development adapter. Email: mocked in development; real OTP before production.

## Visual contract — non-negotiable
Use ONLY `design-references/univox-interface.png` as the authoritative visual reference; inspect it before frontend work and ask the user to supply it if missing. Do not use the former UniPulse image or any other screenshot as a design reference. Do not claim pixel-perfect fidelity without visual comparison. Brand UniVox (not UniPulse); match the supplied UniVox reference for wordmark, logo treatment, and other visual details rather than inventing them. Participant experience: immersive dark-green glassmorphism over a blurred campus photograph; SINGLE main survey card in the center; adjacent survey previews on desktop; no feed, trending section, or extraneous scrollable homepage content. Desktop arrows and timeline/dots; mobile single main card with swipe and arrows. Optional survey cover image; otherwise elegant gradient card. Participant login lands on carousel with profile and My Responses. A multi-question survey opens a focused questionnaire, not a long homepage. Surveyor/admin: light dashboard surfaces, dark green sidebar/navigation, compact metrics, lists, actions, responsive mobile layouts. Compare screenshots at desktop and phone viewports, adjust spacing, proportions, color, typography and interactions. Keep accessible contrast and keyboard navigation.

## Roles and identity
1. Participant: verified university member. 2. Survey creator: authorized representative of an accredited organization, assigned creator access by administrator. 3. Administrator: manages memberships, organizations, role assignments, reports and platform oversight. Public visitors may browse surveys permitted for public visibility, but cannot submit responses. Institutional email OTP required for participant accounts. Administrator-managed membership attributes are authoritative for eligibility; do not trust self-declared college/year level for access control. Creator access is assigned, not self-granted. Creator can publish without prior survey approval. Maintain organization membership and role history as needed.

## Survey creation and lifecycle
- Multiple questions per survey. Question types: single-select multiple choice, multi-select multiple choice, 1–5 rating initially (configurable only if approved), and free text. Define per-question required/optional behavior in architecture review.
- Creator can publish immediately or schedule start; close automatically at scheduled end or manually. State machine must cover draft, scheduled, active, closed/archived, and administratively removed; define clear transitions.
- Published/closed surveys remain archived and viewable subject to audience settings; do not accept new responses after closure/removal.
- Once responses exist, lock substantive fields: questions, options, eligibility, result visibility mode, audience/privacy promises and response-change policy. Permit only explicitly whitelisted non-substantive edits with audit log. Do not mutate historic responses.
- Optional cover image; otherwise styled gradient card. No cover image requirement.
- Creator selects eligibility using verified membership data: students/faculty, college, year level. Creator also chooses whether ineligible users can discover a restricted survey.
- Creator chooses whether respondents can revise submissions. Revision replaces previous active answer atomically, with no duplicate participant count. Preserve auditable revisions securely if required without exposing identities to creators.

## Results and privacy
- Exactly three result timing modes: LIVE (results while active), AFTER_PARTICIPATION (after authenticated eligible participant submits), AFTER_CLOSING (only after close). Mode chosen at creation, immutable after first response.
- Separately configure result audience; enforce BOTH timing and audience on REST endpoints and push channels. No leaking hidden counts, percentages, text responses or event payloads.
- For multi-question surveys support meaningful per-question summaries; optional compact overview, never fabricate a single combined percentage across unrelated questions. For ratings show distribution/mean; text needs separate moderated presentation.
- Creator sees aggregated results and participation status, but not identity-linked answers. Design response/participation tables and permissions to avoid easy re-identification. Creator may choose whether text responses are public or private; public text must be anonymized and moderated before display. No identity-linked exports. Aggregate CSV/PDF reports only.
- Live updates must be immediate push delivery with authenticated/authorized subscriptions and safe reconnect behavior. Small-group privacy protections where needed.
- One active submission per eligible user per survey, enforced in database constraints and transactional backend logic. Do not trust client-side checks.
- Voluntary surveys are not representative scientific samples by default. Election-related questions are preference polls, NOT official voting/election results. Clearly label survey methodology and response counts.

## Moderation
- Accredited creators publish directly. Administrators can review participant reports and remove surveys after publication; maintain reason, actor, timestamps, and audit history. Restrict and log administrative actions. Plan for handling public free-text content safely.

## AI / enabling technology
- Automated question quality analysis detects problematic wording (e.g., leading, ambiguous, double-barreled) and suggests neutral rewrites. Trigger on demand and again before publishing. Warn but do not block publication solely for flagged wording. Never claim the tool guarantees neutrality.
- Before selecting implementation, present a feasibility comparison of a zero-cost local/rule-based/NLP hybrid versus any external API, including language support, latency, evaluation method, licensing, deployment and fallback. Do not assume Claude Pro subscription provides production API credits.
- Evaluate on a labeled question set, documenting precision/recall/F1 where meaningful and limitations.

## Data and API standards
- Design normalized PostgreSQL schema including users, verified membership attributes, organizations, organization representatives/accreditations, surveys, questions, options, participation/submissions, answers, moderation reports, audit events, and question-analysis records. Define keys, foreign keys, constraints, indexes, uniqueness, deletion and retention rules.
- RESTful, versioned endpoints; explicit RBAC and object-level permissions; validated inputs; pagination/filtering/sorting for lists; consistent error contracts; OpenAPI documentation. At least two full CRUD resources (surveys and questions with lifecycle-safe restrictions), at least four related entities, at least eight functional screens, at least two authenticated roles.
- Protect against race conditions on vote submission/revision, replay, CSRF/CORS/token misuse, enumeration, OTP brute force, insecure upload, and unauthorized access. Secure OTP expiry, rate limiting and one-time use. Do not store credentials in repository.
- Separate public aggregate results from internal response and participation records. Consider minimum aggregation thresholds.


## Selected deployment architecture — HTTPS and CI/CD
- Frontend: Cloudflare Pages for the React static build and provider-managed HTTPS.
- Backend: Render, deploying a Dockerized Django REST Framework/ASGI service with provider-managed HTTPS; use WSS if WebSockets are selected.
- Database: Neon managed PostgreSQL. Never store cover images or other persistent uploads on Render's ephemeral filesystem.
- Source: one GitHub monorepo. CI/CD: GitHub Actions with a self-hosted runner as required by ITSD 85; do not assume a self-hosted runner is always online.
- A successful CI pipeline is a REQUIRED gate for production deployment. Configure deployment triggers so Cloudflare Pages and Render cannot automatically deploy untested pushes to production. Determine a feasible provider-specific gated deploy strategy during Phase 0.
- CI minimum: backend automated tests, frontend lint/typecheck/build, and relevant security/configuration checks. Maintain reproducible Docker/Compose local development and environment-specific configurations.
- Production frontend-to-backend calls MUST use HTTPS. Configure explicit CORS origins, CSRF protection appropriate to the authentication method, secure cookies/tokens, and trusted hosts. Keep secrets in host/CI secret stores, never Git.
- Plan safe migrations, health checks, error monitoring, and rollback or recovery procedures.
- Render's free service may sleep when idle, delaying API and live-result availability; document and test its limitations. Do not promise uninterrupted real-time updates on the free tier.
- Validate current free-plan quotas, account requirements, hosting compatibility, and whether additional services (such as Redis) would be necessary before committing to a live-update architecture. No payment methods, paid resources, external account changes, or deployment without explicit user approval.
- If any selected host cannot satisfy a hard requirement, report the gap and seek approval before substituting a service.
- Only visual source of truth: `design-references/univox-interface.png`. No UniPulse screenshot, invented trending/feed sections, or alternate UI themes.

## Tests and delivery
- Write automated tests alongside every feature, including roles, eligibility, lifecycle transitions, timing modes, audience restrictions, duplicate prevention, revisions, moderation, API permissions, and live-stream authorization.
- Require CI checks before merging. Provide Dockerized services, environment templates, migrations, health checks, deployment plan with HTTPS and CI/CD. Document free-tier and hosting limitations honestly.
- Produce system docs, API docs, user manual, and materials needed for ITSD 85 proposal, evaluation, and defense. Seek approval before making major architectural substitutions.

## Phase order (backend first)
0. Inspect, reconcile assumptions, propose architecture/schema/API/security/hosting/NLP options. NO CODING until user approves.
1. Backend foundation: Django/DRF, PostgreSQL, config, auth/OTP, membership and RBAC.
2. Backend survey domain: org authorization, lifecycle, questions/options, eligibility, reporting/moderation.
3. Backend response/results: transactional submissions/revisions, aggregate views, visibility/audience, push updates.
4. Backend AI analysis: feasibility-approved method, evaluation, integration.
5. Frontend: reference-matched participant carousel and focused questionnaire; surveyor and admin responsive dashboards.
6. Integration, E2E tests, security, accessibility, visual comparison.
7. Docker, CI/CD, public HTTPS deployment, docs, final evaluation.

## Decisions pending explicit review
- Whether multiple-choice supports both single and multiple selections (recommended yes).
- Default rating scale (recommended 1–5), required questions, and questionnaire navigation/submission UX.
- Public free-text moderation workflow and how public/private response content is released.
- Organization accreditation evidence, revocation, and role assignment workflow.
- Survey visibility for ineligible users and result audience configuration details.
- Storage provider, AI implementation, push transport, and OTP provider after feasibility review. Hosting providers are selected below, subject to free-tier feasibility and user approval for external provisioning.
- Retention, archival and deletion policy, including account withdrawal and user privacy rights.
- Availability of `design-references/univox-interface.png` inside repo.

## First-response instruction
When first invoked, read this file and inspect the directory. Do not create application files, install packages, run migrations or alter repo. Provide: (a) confirmed requirements; (b) conflicts/decisions needing user approval; (c) proposed schema and relationships; (d) API and RBAC outline; (e) technical feasibility recommendations for push, AI, image storage, OTP and hosting; (f) milestone plan and acceptance criteria. WAIT for approval.
