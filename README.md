# UniVox

**A Web-Based Campus Survey and Polling Platform with Real-Time Results and Accredited
Organization Management.** *Your Campus. Your Voice.*

An ITSD 85 project for a single university. The work goes backend first, then frontend.

| Phase | Scope | Status |
|---|---|---|
| 0 | Requirements, architecture and decisions | Done (`docs/DECISIONS.md`) |
| 1 | Backend foundation: accounts/OTP, memberships, roles, audit, organizations, privacy | Accepted |
| 2 | Surveys: authoring, questions, covers, publication and lifecycle, discovery, eligibility, admin oversight | Accepted |
| 3 | Participation, anonymous responses, privacy-preserving results, text moderation, real-time updates, scheduled maintenance | Accepted for progression, with one qualification (`docs/CHECKLIST.md`) |
| **4** | **Web frontend (React) and backend integration: carousel, questionnaire, live results, creator and admin dashboards** | **Implemented and verified; owner acceptance pending** (`docs/CHECKLIST.md`, `docs/PHASE4_EVIDENCE.md`) |
| **5** | **GENES: AI survey generator (Gemini free tier) in the creator flow** | **Implemented, verified with mocked Gemini; live smoke test pending; owner acceptance pending** (`docs/CHECKLIST.md`, D-040) |
| **6** | **Integration, testing and hardening** | **Implemented; owner acceptance pending; live GENES unverified** (`docs/PHASE6_EVIDENCE.md`, D-041) |
| 7 | Deployment (HTTPS, CI/CD), final documentation | Not started |

Stack: Python 3.13, Django 5.2 LTS, Django REST Framework, Django Channels (Daphne),
PostgreSQL 17, Redis 8, Docker Compose.
Frontend: React 19 + TypeScript + Tailwind CSS 4 on Vite (`frontend/`, `docs/FRONTEND.md`).

## Repository layout

```
backend/            Django project (config/ settings, apps/ domain apps, tests/)
  apps/common       health checks, error contract, auth class, deny-by-default permissions
  apps/accounts     user model, OTP registration/recovery, login, profile, admin users
  apps/memberships  colleges, membership records, CSV import, demo data
  apps/audit        append-only audit log
  apps/organizations accreditation requests, organizations, creator assignments
  apps/privacy      retention policy and cleanup, account withdrawal, participation guard
  apps/surveys      surveys, questions, covers, lifecycle, discovery, eligibility, removal
  apps/responses    guards, submissions, answers, aggregation and suppression, results
                    access, text screening and moderation, response retention, demo data
  apps/realtime     WebSocket consumer, origin check, data-free notifications
  apps/maintenance  scheduled maintenance runner, advisory locks, run log
frontend/           React app (src/), Playwright tests (e2e/), OpenAPI snapshot (openapi/)
design-references/  univox-interface.png (the only visual reference)
docs/               DECISIONS.md, CHECKLIST.md, API.md, CI.md, FRONTEND.md,
                    PHASE1..4_EVIDENCE.md, evidence/phase4/ (screenshots)
docker-compose.e2e.yml  isolated backend for the browser tests
scripts/ci/         repository hygiene check
.github/workflows/  ci.yml (self-hosted runner; not active until a repo exists)
```

## Run the backend locally (Windows PowerShell)

Prerequisites: Docker Desktop with the WSL2 engine, running. Nothing else is installed on
the host; Python and PostgreSQL run in containers.

```powershell
cd D:\Development\UniVox

# 1. Optional: local overrides. The defaults in docker-compose.yml are dev-only placeholders.
Copy-Item .env.example .env      # then edit .env; never commit it

# 2. Build and start PostgreSQL 17 and Redis 8, run migrations once, start the API
docker compose up -d --build --wait

# 3. Check it is healthy
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready

# 4. Fictional demo data, with demo accounts (choose your own password)
docker compose exec api python manage.py seed_demo_data --with-accounts --password "Choose-A-Demo-Passw0rd"
```

Open the API docs at <http://127.0.0.1:8000/api/v1/schema/docs/>.

The demo accounts are `demo.admin@cmu.edu.ph` (Administrator), `demo.creator@cmu.edu.ph`
(creator for "UniVox Demo Society") and `demo.participant@cmu.edu.ph`. All demo names are
fictional. The same command adds eight synthetic demo surveys, one in each lifecycle
state, including restricted ones and one with a generated cover, and eight Phase 3
"Results demo" surveys answered by twelve fictional respondents (`demo.respondent01` to
`12`, which cannot sign in). Running it again keeps existing surveys and their responses.
It resets the three demo accounts' passwords to the one you pass.

### Bootstrap a real administrator instead

Register through the API (the OTP email is mocked; see below), then:

```powershell
docker compose exec api python manage.py grant_administrator someone@cmu.edu.ph --reason "Initial administrator"
```

### Reading mocked email (OTP codes)

Development never sends email. Each message is written as a file to `docker-data\mail\`:

```powershell
Get-ChildItem docker-data\mail | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content
```

### Try the auth flow from PowerShell

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $s).csrf_token
$h = @{ "X-CSRFToken" = $csrf }
$body = @{ email = "demo.participant@cmu.edu.ph"; password = "Choose-A-Demo-Passw0rd" } | ConvertTo-Json
Invoke-RestMethod "$base/auth/login" -Method Post -Body $body -ContentType "application/json" -Headers $h -WebSession $s
Invoke-RestMethod "$base/auth/me" -WebSession $s
```

Login rotates the CSRF token: call `/auth/csrf` again before the next POST.

### Try survey authoring, publication and discovery (Phase 2)

Seed the demo data first (step 4 above). Then, in the same PowerShell window as the auth
flow, sign in as the creator:

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$c = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $c).csrf_token
$login = @{ email = "demo.creator@cmu.edu.ph"; password = "Choose-A-Demo-Passw0rd" } | ConvertTo-Json
$me = Invoke-RestMethod "$base/auth/login" -Method Post -Body $login -ContentType "application/json" -Headers @{ "X-CSRFToken" = $csrf } -WebSession $c
$org = $me.creator_organizations[0].id
function New-CsrfHeader { @{ "X-CSRFToken" = (Invoke-RestMethod "$base/auth/csrf" -WebSession $c).csrf_token } }

# 1. Create a draft (students only, results live to everyone)
$draft = @{ organization = $org; title = "Shuttle on Saturdays?"; open_to_faculty = $false; results_timing = "LIVE"; results_audience = "EVERYONE" } | ConvertTo-Json
$s = Invoke-RestMethod "$base/creator/surveys/" -Method Post -Body $draft -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $c

# 2. Add two questions, then put the rating first
$q1 = @{ prompt = "Would you ride on Saturdays?"; question_type = "SINGLE_CHOICE"; options = @(@{ label = "Yes" }, @{ label = "No" }) } | ConvertTo-Json -Depth 4
$a = Invoke-RestMethod "$base/creator/surveys/$($s.id)/questions/" -Method Post -Body $q1 -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $c
$q2 = @{ prompt = "Rate the current shuttle."; question_type = "RATING" } | ConvertTo-Json
$b = Invoke-RestMethod "$base/creator/surveys/$($s.id)/questions/" -Method Post -Body $q2 -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $c
$order = @{ question_ids = @($b.id, $a.id) } | ConvertTo-Json
Invoke-RestMethod "$base/creator/surveys/$($s.id)/questions/reorder/" -Method Post -Body $order -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $c

# 3. Optional cover: JPEG, PNG or WebP, at most 1.5 MiB, at least 320x180 (here .\cover.png).
#    Windows PowerShell 5.1 has no multipart -Form, so use .NET HttpClient with the same cookies.
Add-Type -AssemblyName System.Net.Http
$handler = New-Object System.Net.Http.HttpClientHandler
$handler.CookieContainer = $c.Cookies
$http = New-Object System.Net.Http.HttpClient($handler)
$http.DefaultRequestHeaders.Add("X-CSRFToken", (Invoke-RestMethod "$base/auth/csrf" -WebSession $c).csrf_token)
$form = New-Object System.Net.Http.MultipartFormDataContent
$image = New-Object System.Net.Http.ByteArrayContent(, [System.IO.File]::ReadAllBytes("$PWD\cover.png"))
$image.Headers.ContentType = "image/png"
$form.Add($image, "image", "cover.png")
[int]$http.PutAsync("$base/creator/surveys/$($s.id)/cover/", $form).Result.StatusCode   # 200

# 4. Check readiness, then publish (no future starts_at, so it opens now)
Invoke-RestMethod "$base/creator/surveys/$($s.id)/readiness/" -WebSession $c
Invoke-RestMethod "$base/creator/surveys/$($s.id)/publish/" -Method Post -Headers (New-CsrfHeader) -WebSession $c

# 5. Discover it as a visitor (no session): status, eligibility and cover URL per card
(Invoke-RestMethod "$base/surveys/?search=shuttle").results | Select-Object title, status, accepting_responses
Invoke-RestMethod "$base/surveys/$($s.id)/eligibility/"     # AUTHENTICATION_REQUIRED for visitors
```

Sign in as `demo.participant@cmu.edu.ph` the same way to see `viewer_eligibility` change:
the demo participant is a year-3 student of CAS, so the engineering capstone survey shows as
`INELIGIBLE` (college), and the faculty-only survey is not listed at all. As
`demo.admin@cmu.edu.ph`, `GET $base/admin/surveys/` lists every survey, and
`POST $base/admin/surveys/{id}/remove/` with `{"reason_category": "OTHER", "note": "..."}`
removes one.

### Try participation and results (Phase 3)

Seed the demo data first (step 4 above). This signs in as the demo participant (a year-3
CAS student), answers the "Campus life check-in" survey, and reads its results:

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$p = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $p).csrf_token
$login = @{ email = "demo.participant@cmu.edu.ph"; password = "Choose-A-Demo-Passw0rd" } | ConvertTo-Json
Invoke-RestMethod "$base/auth/login" -Method Post -Body $login -ContentType "application/json" -Headers @{ "X-CSRFToken" = $csrf } -WebSession $p | Out-Null
function New-CsrfHeader { @{ "X-CSRFToken" = (Invoke-RestMethod "$base/auth/csrf" -WebSession $p).csrf_token } }

# 1. Find the survey and its questions
$card = (Invoke-RestMethod "$base/surveys/?search=campus%20life" -WebSession $p).results[0]
$survey = Invoke-RestMethod "$base/surveys/$($card.id)/" -WebSession $p
$q = $survey.questions

# 2. Submit: one option, one or more options, a rating, a short text (the long text is optional)
$answers = @{ answers = @(
  @{ question = $q[0].id; selected_options = @($q[0].options[0].id) },
  @{ question = $q[1].id; selected_options = @($q[1].options[0].id) },
  @{ question = $q[2].id; rating = 4 },
  @{ question = $q[3].id; text = "Hopeful" }
) } | ConvertTo-Json -Depth 5
Invoke-RestMethod "$base/surveys/$($card.id)/response/" -Method Post -Body $answers -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $p

# 3. A second submit is refused (409 already_submitted)
try { Invoke-RestMethod "$base/surveys/$($card.id)/response/" -Method Post -Body $answers -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $p } catch { $_.ErrorDetails.Message }

# 4. Your status, then the results (withheld until five people have answered)
Invoke-RestMethod "$base/surveys/$($card.id)/participation/" -WebSession $p
(Invoke-RestMethod "$base/surveys/$($card.id)/results/").respondents

# 5. A survey with results already above the threshold (fictional respondents)
$five = (Invoke-RestMethod "$base/surveys/?search=exactly%20five").results[0]
(Invoke-RestMethod "$base/surveys/$($five.id)/results/").questions | Select-Object prompt, suppressed, answered

# 6. Withdraw your response (final: you cannot answer this survey again)
$confirm = @{ confirm = "WITHDRAW" } | ConvertTo-Json
Invoke-RestMethod "$base/surveys/$($card.id)/response/withdraw/" -Method Post -Body $confirm -ContentType "application/json" -Headers (New-CsrfHeader) -WebSession $p
```

As `demo.creator@cmu.edu.ph`, `GET $base/creator/surveys/{id}/results/` shows the oversight
view of the organization's surveys (still withheld below five). As `demo.admin@cmu.edu.ph`,
`GET $base/admin/text-moderation/?status=PENDING` lists the moderation queue of the
"moderated public comments" demo, and `GET $base/admin/surveys/{id}/participation/` the
privacy-safe statistics. Live notifications: open
`ws://127.0.0.1:8000/ws/v1/surveys/{id}/results/` from an allowed origin (by default
`http://localhost:5173`); see `docs/API.md`, *Push updates*.

### Owner acceptance walkthrough (Phase 3)

Seed the demo data first (step 4 above), then paste this block into Windows PowerShell 5.1
(or PowerShell 7). It signs in as the demo participant and the demo creator (both eligible
members), and uses the "Results demo: below the privacy threshold" survey, which starts with
three fictional respondents. Expected output: withheld results at three and four
respondents, a refused duplicate, release at five with a pushed `results.changed`
(`suppressed: false`), a refused lower-case `withdraw`, the withdrawal taking the survey back
to four with a pushed `suppressed: true`, a refused second answer, and a revision count of 1.
Each step changes the demo data, so run it once per fresh seed. The demo participant's
answers stay in the survey until withdrawn.

```powershell
$base = "http://127.0.0.1:8000/api/v1"
$ws_base = "ws://127.0.0.1:8000/ws/v1"
$pw = "Choose-A-Demo-Passw0rd"   # the password you gave seed_demo_data

function New-UniVoxSession($email) {
  $s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
  $csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $s).csrf_token
  $body = @{ email = $email; password = $pw } | ConvertTo-Json
  Invoke-RestMethod "$base/auth/login" -Method Post -Body $body -ContentType "application/json" -Headers @{ "X-CSRFToken" = $csrf } -WebSession $s | Out-Null
  $s
}
function Invoke-UniVox($s, $method, $path, $body = $null) {
  $csrf = (Invoke-RestMethod "$base/auth/csrf" -WebSession $s).csrf_token
  $params = @{ Uri = "$base$path"; Method = $method; WebSession = $s; Headers = @{ "X-CSRFToken" = $csrf }; ContentType = "application/json" }
  if ($body -ne $null) { $params.Body = ($body | ConvertTo-Json -Depth 6) }
  try { Invoke-RestMethod @params } catch { "HTTP $([int]$_.Exception.Response.StatusCode): $($_.ErrorDetails.Message)" }
}
function New-Answers($surveyId) {
  $q = (Invoke-RestMethod "$base/surveys/$surveyId/").questions
  @{ answers = @(
    @{ question = $q[0].id; selected_options = @($q[0].options[0].id) },
    @{ question = $q[1].id; selected_options = @($q[1].options[0].id) },
    @{ question = $q[2].id; rating = 4 },
    @{ question = $q[3].id; text = "Hopeful" }
  ) }
}
function Receive-WsMessage($ws, [int]$seconds = 6) {
  $buffer = New-Object byte[] 4096
  $segment = New-Object System.ArraySegment[byte] -ArgumentList (, $buffer)
  $cts = New-Object System.Threading.CancellationTokenSource ([TimeSpan]::FromSeconds($seconds))
  try {
    $result = $ws.ReceiveAsync($segment, $cts.Token).GetAwaiter().GetResult()
    [System.Text.Encoding]::UTF8.GetString($buffer, 0, $result.Count)
  } catch { "(no message within $seconds s)" }
}
function Show-Results($surveyId) {
  $r = Invoke-RestMethod "$base/surveys/$surveyId/results/"
  "suppressed=$($r.suppressed) respondents=$($r.respondents.count)"
}

# A. Sign in: a student participant and the demo creator (also an eligible member)
$p = New-UniVoxSession "demo.participant@cmu.edu.ph"
$c = New-UniVoxSession "demo.creator@cmu.edu.ph"
$below = (Invoke-RestMethod "$base/surveys/?search=below%20the%20privacy").results[0].id
"A. start: $(Show-Results $below)"                      # 3 fictional respondents: withheld

# B. Subscribe anonymously to live notifications (allowed browser origin)
$ws = New-Object System.Net.WebSockets.ClientWebSocket
$ws.Options.SetRequestHeader("Origin", "http://localhost:5173")
$ws.ConnectAsync([Uri]"$ws_base/surveys/$below/results/", [Threading.CancellationToken]::None).GetAwaiter().GetResult() | Out-Null
"B. $(Receive-WsMessage $ws)"                            # subscribed, suppressed=true, no counts

# C. Submit (4th respondent): still withheld; a second submit is refused
$answers = New-Answers $below
"C. submit: $((Invoke-UniVox $p Post "/surveys/$below/response/" $answers).status)"
"C. duplicate: $(Invoke-UniVox $p Post "/surveys/$below/response/" $answers)"
"C. $(Show-Results $below)"

# D. The creator answers too (5th respondent): results are released and pushed
"D. submit: $((Invoke-UniVox $c Post "/surveys/$below/response/" $answers).status)"
"D. push: $(Receive-WsMessage $ws)"                      # results.changed, suppressed=false
"D. $(Show-Results $below)"

# E. Withdraw: the wrong word is refused; WITHDRAW takes the survey back to four
"E. wrong word: $(Invoke-UniVox $p Post "/surveys/$below/response/withdraw/" @{ confirm = "withdraw" })"
"E. withdraw: $((Invoke-UniVox $p Post "/surveys/$below/response/withdraw/" @{ confirm = "WITHDRAW" }).status)"
"E. push: $(Receive-WsMessage $ws)"                      # results.changed, suppressed=true
"E. $(Show-Results $below)"
"E. answer again: $(Invoke-UniVox $p Post "/surveys/$below/response/" $answers)"

# F. Revision on a survey that allows it
$above = (Invoke-RestMethod "$base/surveys/?search=revisions%20and").results[0].id
$first = New-Answers $above
Invoke-UniVox $p Post "/surveys/$above/response/" $first | Out-Null
$first.answers[2].rating = 1
"F. revision_count: $((Invoke-UniVox $p Put "/surveys/$above/response/" $first).revision_count)"
$ws.Dispose()
```

### Redis

Redis 8 runs in Compose (`redis` service, no host port, no persistence). It carries the
WebSocket channel layer and the shared throttle counters. If it stops, the REST API keeps
working: throttles fall back to per-process memory, notifications pause, and
`/api/v1/health/ready` reports `"redis": "down"` while staying 200. Check it with:

```powershell
docker compose exec redis redis-cli ping
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

### Scheduled maintenance (D-030)

Lifecycle transitions and retention run through explicit, idempotent commands. Run them
by hand, or start the opt-in scheduler worker (lifecycle every minute, retention once a
day, each under a PostgreSQL advisory lock so overlapping runs skip):

```powershell
docker compose exec api python manage.py run_maintenance --dry-run
docker compose exec api python manage.py run_maintenance
docker compose exec api python manage.py run_survey_lifecycle            # lifecycle only
docker compose exec api python manage.py retention_cleanup --dry-run     # retention only
docker compose --profile scheduler up -d        # background worker (stop: docker compose --profile scheduler stop scheduler)
```

Reads never depend on it: the API derives each survey's effective state from its start and
end times. In production any cron-compatible scheduler can run `run_maintenance` every
minute (D-030); the host is still open. Outcomes: `GET /api/v1/admin/maintenance-runs/`.

### Cover images

Covers are stored in `docker-data\media\covers\` (mounted at `/app/var/media`), so they
survive container restarts. They are served only through
`GET /api/v1/surveys/{id}/cover/`, which checks who may see the survey. Production needs an
object-storage backend instead (see `docs/API.md`, Cover images).

### Tests, lint and checks

```powershell
docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test api pytest --cov
docker compose run --rm --no-deps api ruff check .
docker compose run --rm --no-deps api ruff format --check .
docker compose run --rm api python manage.py makemigrations --check --dry-run
```

To run every CI step locally, see `docs/CI.md`.

### Everyday commands

```powershell
docker compose logs -f api                               # follow API logs
docker compose exec api python manage.py retention_cleanup --dry-run
docker compose stop                                      # stop; data is kept
docker compose up -d --wait                              # start again
```

Ports: API on `127.0.0.1:8000`. PostgreSQL on `127.0.0.1:55432`, because the native
PostgreSQL 17 Windows service already holds 5432. Both bind to localhost only. Change them
with `UNIVOX_API_HOST_PORT` and `UNIVOX_DB_HOST_PORT` in `.env`.

> `docker compose down -v` **deletes the local database volume**. Use `stop`/`down`
> without `-v` to keep your data.

### Regenerating the dependency lock files

Requirements are hash-pinned. After editing `backend/requirements*.in`, run this (uv is
on the host; nothing is installed system-wide):

```powershell
cd backend
uv pip compile requirements.in --generate-hashes --python-version 3.13 --python-platform linux -o requirements.txt
uv pip compile requirements-dev.in --generate-hashes --python-version 3.13 --python-platform linux -o requirements-dev.txt
```

## Run the web application (Phase 4)

Prerequisites: the backend running as above (`docker compose up -d --wait`, demo data
seeded with a password you chose) and Node.js 22.12+ (24 tested) on the host.

```powershell
cd D:\Development\UniVox\frontend
npm ci            # first time only: installs the exact locked versions
npm run dev       # serves http://localhost:5173
```

Open **<http://localhost:5173>** (use `localhost`, not `127.0.0.1`: the backend's CSRF,
CORS and WebSocket allow-lists name `http://localhost:5173`). The dev server forwards
`/api` and `/ws` to `http://127.0.0.1:8000`, so the browser sees a single origin, as in the
planned production setup. Architecture, routes and security notes: `docs/FRONTEND.md`.

Sign in with the demo accounts (password: the one you passed to `seed_demo_data`):

| Account | Lands on |
|---|---|
| `demo.participant@cmu.edu.ph` (year-3 CAS student) | the carousel |
| `demo.creator@cmu.edu.ph` (creator for "UniVox Demo Society") | `/creator` |
| `demo.admin@cmu.edu.ph` (administrator) | `/admin` |

Frontend checks (all also run in CI, see `docs/CI.md`):

```powershell
npm run lint; npm run format:check; npm run typecheck; npm test; npm run build; npm audit
```

### Browser tests (Playwright, isolated backend)

The end-to-end tests change data, so they use a separate Compose project, `univox-e2e`
(API on `127.0.0.1:8100`, its own database volume and mail/media folders). Each run
**resets and reseeds only that project**; your development database is never touched.

```powershell
cd D:\Development\UniVox\frontend
npx playwright install chromium      # first time only (downloads the test browser)
npm run e2e                          # resets univox-e2e, starts it, runs the suite
# When finished, remove the isolated stack and its volume (only the e2e project):
cd ..
docker compose -p univox-e2e -f docker-compose.yml -f docker-compose.e2e.yml down -v
```

**Warning:** `npm run e2e` wipes `univox-e2e`. If you keep acceptance data there, run the suite
in a second isolated project instead (ports, folder and project name are all configurable):

```powershell
$env:E2E_PROJECT="univox-e2e-r4"; $env:UNIVOX_E2E_API_PORT="8200"; $env:UNIVOX_E2E_DB_PORT="55434"
$env:UNIVOX_E2E_FRONTEND_PORT="5175"; $env:UNIVOX_E2E_DATA="e2e-r4"
npm run e2e
```

## Owner acceptance walkthrough (Phase 4)

About 20 minutes. Start Docker and the frontend as above, seed the demo data (step 4 of
the backend section; it resets the three demo passwords), and open
<http://localhost:5173>. Use three browser profiles or private windows so each person has
its own session: **A** (visitor, later participant), **B** (creator), **C** (administrator).

1. **Public carousel (A, signed out).** One main survey card with neighbours on the
   sides, arrows, dots, keyboard Left/Right. "Results demo: exactly five respondents"
   previews live bars; "below the privacy threshold" says results are withheld. Browse:
   search "frozen", filter Closed, page through results.
2. **Survey detail (A).** Open "Results demo: below the privacy threshold". You see
   dates, who can answer, results rules, the privacy note, "Sign in to answer", and a
   withheld-results notice with "Live updates on". **Keep this window open** for step 5.
3. **Participant (new window D).** Sign in as `demo.participant@cmu.edu.ph`. Greeting
   "Hi, Demo!". Open "Engineering capstone readiness": **Not eligible** with the college
   reason. Open "Results demo: below the privacy threshold" → **Answer survey**: one
   question per screen, Next/Back, a review step, **Submit answers**. Survey 4 of 5
   respondents: window A still shows "withheld".
4. **Duplicate prevention (D).** Visit `/surveys/<that id>/answer` again and submit: "You
   have already answered this survey".
5. **Release at five (B, creator, also an eligible member).** Sign in as
   `demo.creator@cmu.edu.ph`, leave the dashboard with "Back to surveys", open the same
   survey and answer it. **Watch window A: results appear within seconds, without
   reloading**, showing 5 respondents.
6. **Withdrawal (D).** On the survey page choose **Withdraw my response**. Typing
   `withdraw` keeps the button disabled; `WITHDRAW` enables it. Confirm. **Window A removes
   the figures** and shows the withheld notice again. The panel now says you withdrew and
   cannot answer again.
7. **Revision (D).** Open "Results demo: revisions and a withdrawal", answer, then
   **Review and revise answers**, change the rating, **Save revision**: "revised 1 time".
   My Responses lists it.
8. **Reconnection (A).** In window A turn the network off (DevTools → Network → Offline):
   the indicator says you are offline and figures are hidden. Back online: it reconnects
   and the current results return.
9. **Creator (B).** `/creator`: metrics and recent surveys. **Create Survey** → title →
   **Create draft** → readiness lists "no questions" → **Add question** (single choice,
   two options) → Settings: Live results, Everyone → **Save settings** → **Publish** →
   **Publish now**. Questions are now locked. **Results** shows the withheld notice.
   **Close survey**. Open Analytics → "Results demo: private comments…" → **Show written
   answers (identifiers removed)**.
10. **Administrator (C).** Sign in as `demo.admin@cmu.edu.ph`. Dashboard metrics and
    activity. **Moderation** → Review: flagged text highlighted; approval needs the
    de-identification checkbox. **Surveys** → a survey → banded participation, results,
    **Remove survey** (category + note). **Memberships** (filters, Import CSV dry run),
    **Organizations** → UniVox Demo Society → assignments, **Accreditations**,
    **Reports & Logs** (participation, refused attempts, removals, audit log).
11. **Access control (D).** As the participant, open `/admin` and `/creator`: "You don't
    have access". Sign out from the account menu: the header shows **Login** again.
12. **Phones.** DevTools device toolbar (e.g. 390×844): carousel shows one card with
    arrows (swipe on a touch device), the menu button opens navigation, dashboards use a
    drawer, no sideways scrolling.
13. **Health.** `Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready` → ok;
    `git status` clean.

Steps 3–6 need a survey the demo participant has not answered yet. If you already ran the
Phase 3 walkthrough on your development database (the participant withdrew from "below the
privacy threshold" and cannot answer it again), use fresh data in the isolated stack
instead, which leaves your development database untouched:

```powershell
cd D:\Development\UniVox
$e2e = @("-p", "univox-e2e", "-f", "docker-compose.yml", "-f", "docker-compose.e2e.yml")
docker compose @e2e down -v                    # only the univox-e2e project and its volume
docker compose @e2e up -d --wait
docker compose @e2e exec api python manage.py seed_demo_data --with-accounts --password "Choose-A-Demo-Passw0rd"
cd frontend
$env:UNIVOX_DEV_API_TARGET = "http://127.0.0.1:8100"; $env:UNIVOX_DEV_PORT = "5174"
npm run dev                                     # then open http://localhost:5174
```

Afterwards: stop the dev server, run `Remove-Item Env:UNIVOX_DEV_API_TARGET, Env:UNIVOX_DEV_PORT`,
and `docker compose @e2e down -v` from the repository root.

## Configuration

Everything comes from environment variables (see `.env.example`). Settings modules:
`config.settings.dev` (default in Compose), `config.settings.test`, and
`config.settings.prod` (HTTPS-only cookies, HSTS, SSL redirect). It refuses to start with
weak, placeholder or reused keys, or with an empty or wildcard `DJANGO_ALLOWED_HOSTS`.

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django signing key. Required. |
| `UNIVOX_OTP_HASH_KEY` | HMAC key for stored OTP codes. Required. |
| `UNIVOX_PARTICIPATION_GUARD_KEY` | HMAC key for the participation guards (D-012). Required and long-lived: rotate only with `UNIVOX_PARTICIPATION_GUARD_KEY_PREVIOUS` set (see D-012 defaults). |
| `UNIVOX_RESPONDENT_KEY_SECRET` | Separate HMAC secret for the survey-specific respondent keys (Phase 3). Required; rotate only with `UNIVOX_RESPONDENT_KEY_SECRET_PREVIOUS`. |
| `REDIS_URL` | Redis for the WebSocket channel layer and the shared throttle cache (D-022). Compose sets `redis://redis:6379/0`. Unset: per-process memory (one process only). |
| `UNIVOX_WEBSOCKET_ALLOWED_ORIGINS` | Browser origins allowed to open WebSockets (default: `CSRF_TRUSTED_ORIGINS`). |
| `UNIVOX_RESULTS_MIN_RESPONDENTS`, `UNIVOX_RESULTS_NOTIFY_COALESCE_SECONDS` | Privacy threshold (5; may be raised, never lowered) and push coalescing (2 s). |
| `UNIVOX_THROTTLE_RESPONSES_USER`, `UNIVOX_THROTTLE_RESPONSES_IP` | Submission throttles (60/hour per account, 300/hour per IP). |
| `UNIVOX_REDIS_SOCKET_TIMEOUT_SECONDS`, `UNIVOX_REDIS_RETRY_SECONDS` | Redis connect timeout (1 s) and circuit-breaker pause after a failure (30 s). |
| `UNIVOX_MAINTENANCE_RETENTION_INTERVAL_SECONDS` | How often `run_maintenance` runs retention (1 day). |
| `UNIVOX_RESULTS_ENTITLEMENT_RETENTION_DAYS` | D-036 (approved): `AFTER_PARTICIPATION` results entitlements after participation records are deleted. **1461 (default and Compose)** = until the 4-year archive end measured from closure; every expiry is capped there. `0` disables new entitlements. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | GENES (D-040), backend only. Free-tier key from Google AI Studio in your local `.env` (never committed); unset = GENES reports "unavailable" and manual creation is unaffected. Model defaults to `gemini-3.5-flash-lite`. Also `UNIVOX_GENES_MAX_QUESTIONS` (25), `UNIVOX_GENES_TIMEOUT_SECONDS` (60, total including the retry), optional `UNIVOX_GENES_THINKING_LEVEL` (unset), `UNIVOX_THROTTLE_GENES_USER` (10/hour). Recreate the `api` container after changing `.env`. |
| `DATABASE_URL` | PostgreSQL URL (Compose builds it from `POSTGRES_*`). |
| `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Explicit comma-separated allow-lists. |
| `UNIVOX_RETENTION_*`, `UNIVOX_OTP_*`, `UNIVOX_THROTTLE_*`, `UNIVOX_CSV_IMPORT_*` | Policy knobs. Defaults follow D-013 and `docs/API.md`. |
| `UNIVOX_NUM_PROXIES` | Trusted reverse proxies in front of the API (for client IPs). |
| `UNIVOX_MAX_REQUEST_BYTES` | Request body cap, enforced before parsing (default about 2 MiB). |

## Known limitations (Phases 1 to 5)

- **GENES depends on Google's free tier**: small quotas, possible outages, and prompts may be
  used by Google to improve its products. Output can be wrong or leading; creators must review
  it. The live smoke test with the owner's key is not yet confirmed (`docs/CHECKLIST.md` M5.3).

- **Redis is a single local container.** Throttles and the channel layer are shared across
  processes only while it is up; during an outage throttles are per process again and push
  notifications pause (REST still works). Production Redis is not provisioned (Phase 7);
  `check --deploy` reports `univox.I002` when `REDIS_URL` is missing. OTP attempt and send
  limits live in PostgreSQL and are unaffected.
- **Live results are best effort.** Notifications carry no data and are dropped if Redis is
  unavailable; clients refetch on reconnect. Render's free tier may sleep, which drops
  sockets; uninterrupted real-time updates are not promised (CLAUDE.md).
- **The privacy threshold is a minimum safeguard.** Five respondents per survey and per
  question; no cell-level suppression; live results can reveal how the counts changed
  between two refreshes. See `docs/PHASE3_EVIDENCE.md`, risks.
- **Text screening is deterministic and incomplete.** It flags common identifiers in
  English, Filipino and Cebuano; a moderator still decides, and approval never claims
  anonymity.
  Private text shown to creators has identifiers redacted, but is not anonymous (D-038).
- **`AFTER_PARTICIPATION` access** lasts until the 4-year archive end through D-036
  entitlements; surveys whose participation records were deleted before activation have
  none, and nothing is restored for them.
- Real OTP email delivery is not implemented: development uses file-based mock email.
  The production provider is pending (D-020).
- The CI workflow exists but has never run on GitHub: there is no repository or runner yet.
- Login rate limiting counts all attempts, successful ones included, per email address.
- The `health/*` and `auth/*` routes have no trailing slash; router resources do.
- Cover images use local storage. Render's filesystem is ephemeral, so an object-storage
  backend must be chosen before production (`check --deploy` reports `univox.I001`).
- Scheduled work needs `run_maintenance` to run periodically: manual or the `scheduler`
  profile in development; a cron-compatible scheduler in production (D-030, host open).
  Until it runs, stored states lag, though every read already shows the effective state.
- Free-tier hosting limits (Render sleep, and so on) apply from Phase 7; see `CLAUDE.md`.
- **Frontend (Phase 4).** Browser tests run locally against the isolated `univox-e2e`
  stack, not yet in CI. "My Responses" lists only surveys you can still discover. No campus
  photograph is used (none authorized); the backdrop is an original gradient. Visual match
  to the reference is close but not pixel-perfect. See `docs/PHASE4_EVIDENCE.md`, section 8.

## Deployment (Phase 7)

The production plan (Cloudflare Pages + Render + Neon + Render Key Value, gated GitHub Actions
deploys, scheduled maintenance, backups, rollback) and the owner's step-by-step instructions are in
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md); verification evidence is in
[`docs/PHASE7_EVIDENCE.md`](docs/PHASE7_EVIDENCE.md). **The application is not deployed yet.** Templates:
`render.yaml`, `deploy/render.env.example`, `deploy/pages.env.example`. Production-only settings:
`UNIVOX_COVER_STORAGE_BACKEND`, `UNIVOX_MAINTENANCE_TOKEN`, `EMAIL_HOST*`, `UNIVOX_DB_PRIVATE_NETWORK`.
