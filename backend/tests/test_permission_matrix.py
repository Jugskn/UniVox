"""M1.4/M2.9/M3.14 acceptance: every Phase 1, 2 and 3 endpoint x role.

Roles: anonymous, participant, creator, admin.

"Allowed" means the permission layer let the request through: the response is not a
permission denial (a 400 validation error or a 401 invalid_credentials from a failed login
still counts as reaching the endpoint). Denied means exactly 401 not_authenticated for
anonymous callers and 403 permission_denied for authenticated callers without the role.
A completeness check fails when a new API route is added without a row here.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

pytestmark = pytest.mark.django_db

ROLES = ("anonymous", "participant", "creator", "admin")

# Access levels -> roles that are allowed.
PUBLIC = set(ROLES)
VERIFIED = {"participant", "creator", "admin"}
MEMBER = {"participant", "creator", "admin"}  # verified + active membership record
CREATOR_OR_ADMIN = {"creator", "admin"}
CREATOR = {"creator"}  # an active creator of the survey's organization
ADMIN = {"admin"}


@dataclass(frozen=True)
class Endpoint:
    name: str  # URL name, for the completeness check
    method: str
    path: str  # may contain {placeholders} filled from the `objects` fixture
    allowed: frozenset
    data: dict | None = None
    format: str = "json"

    def __str__(self):
        return f"{self.method} {self.path}"


def ep(name, method, path, allowed, data=None, fmt="json"):
    return Endpoint(name, method, path, frozenset(allowed), data, fmt)


ENDPOINTS = [
    # health / schema
    ep("health-live", "get", "/api/v1/health/live", PUBLIC),
    ep("health-ready", "get", "/api/v1/health/ready", PUBLIC),
    ep("schema", "get", "/api/v1/schema/", PUBLIC),
    ep("schema-docs", "get", "/api/v1/schema/docs/", PUBLIC),
    # auth (anonymous flows are public; the request body decides the outcome)
    ep("auth-csrf", "get", "/api/v1/auth/csrf", PUBLIC),
    ep(
        "auth-register-otp",
        "post",
        "/api/v1/auth/register/request-otp",
        PUBLIC,
        {"email": "m@cmu.edu.ph"},
    ),
    ep(
        "auth-register-verify",
        "post",
        "/api/v1/auth/register/verify-otp",
        PUBLIC,
        {"email": "m@cmu.edu.ph", "code": "000000"},
    ),
    ep(
        "auth-register-complete",
        "post",
        "/api/v1/auth/register/complete",
        PUBLIC,
        {"ticket": "x", "password": "x"},
    ),
    ep(
        "auth-login",
        "post",
        "/api/v1/auth/login",
        PUBLIC,
        {"email": "m@cmu.edu.ph", "password": "bad"},
    ),
    ep("auth-logout", "post", "/api/v1/auth/logout", VERIFIED),
    ep(
        "auth-recovery-otp",
        "post",
        "/api/v1/auth/password-recovery/request-otp",
        PUBLIC,
        {"email": "m@cmu.edu.ph"},
    ),
    ep(
        "auth-recovery-verify",
        "post",
        "/api/v1/auth/password-recovery/verify-otp",
        PUBLIC,
        {"email": "m@cmu.edu.ph", "code": "000000"},
    ),
    ep(
        "auth-recovery-complete",
        "post",
        "/api/v1/auth/password-recovery/complete",
        PUBLIC,
        {"ticket": "x", "password": "x"},
    ),
    ep("auth-me", "get", "/api/v1/auth/me", VERIFIED),
    ep("auth-me", "patch", "/api/v1/auth/me", VERIFIED, {"display_name": "N"}),
    ep(
        "auth-withdraw",
        "post",
        "/api/v1/auth/withdraw",
        VERIFIED,
        {"password": "wrong", "confirm": "WITHDRAW"},
    ),
    # admin: colleges
    ep("admin-college-list", "get", "/api/v1/admin/colleges/", ADMIN),
    ep(
        "admin-college-list",
        "post",
        "/api/v1/admin/colleges/",
        ADMIN,
        {"code": "NEW", "name": "New College"},
    ),
    ep("admin-college-detail", "get", "/api/v1/admin/colleges/{college}/", ADMIN),
    ep(
        "admin-college-detail",
        "patch",
        "/api/v1/admin/colleges/{college}/",
        ADMIN,
        {"name": "Renamed"},
    ),
    ep(
        "admin-college-detail",
        "put",
        "/api/v1/admin/colleges/{college}/",
        ADMIN,
        {"code": "SPARE", "name": "Spare"},
    ),
    ep("admin-college-detail", "delete", "/api/v1/admin/colleges/{college}/", ADMIN),
    # admin: memberships
    ep("admin-membership-list", "get", "/api/v1/admin/memberships/", ADMIN),
    ep(
        "admin-membership-list",
        "post",
        "/api/v1/admin/memberships/",
        ADMIN,
        {
            "institutional_email": "fresh@cmu.edu.ph",
            "full_name": "F",
            "member_type": "FACULTY",
            "college": "CAS",
        },
    ),
    ep("admin-membership-detail", "get", "/api/v1/admin/memberships/{record}/", ADMIN),
    ep(
        "admin-membership-detail",
        "patch",
        "/api/v1/admin/memberships/{record}/",
        ADMIN,
        {"full_name": "Renamed"},
    ),
    ep(
        "admin-membership-detail",
        "put",
        "/api/v1/admin/memberships/{record}/",
        ADMIN,
        {
            "institutional_email": "spare@cmu.edu.ph",
            "full_name": "S",
            "member_type": "FACULTY",
            "college": "CAS",
        },
    ),
    ep("admin-membership-detail", "delete", "/api/v1/admin/memberships/{record}/", ADMIN),
    ep("admin-membership-stats", "get", "/api/v1/admin/memberships/stats/", ADMIN),
    ep(
        "admin-membership-import-template",
        "get",
        "/api/v1/admin/memberships/import-template/",
        ADMIN,
    ),
    ep(
        "admin-membership-import-csv",
        "post",
        "/api/v1/admin/memberships/import/",
        ADMIN,
        {},
        "multipart",
    ),
    # admin: users and roles
    ep("admin-user-list", "get", "/api/v1/admin/users/", ADMIN),
    ep("admin-user-detail", "get", "/api/v1/admin/users/{participant}/", ADMIN),
    ep(
        "admin-user-grant-administrator",
        "post",
        "/api/v1/admin/users/{participant}/grant-administrator/",
        ADMIN,
        {"reason": "r"},
    ),
    ep(
        "admin-user-revoke-administrator",
        "post",
        "/api/v1/admin/users/{participant}/revoke-administrator/",
        ADMIN,
        {"reason": "r"},
    ),
    # admin: audit
    ep("admin-audit-event-list", "get", "/api/v1/admin/audit-events/", ADMIN),
    ep("admin-audit-event-detail", "get", "/api/v1/admin/audit-events/{event}/", ADMIN),
    # organizations (members)
    ep("organization-list", "get", "/api/v1/organizations/", VERIFIED),
    ep("organization-detail", "get", "/api/v1/organizations/{org}/", VERIFIED),
    ep(
        "organization-representatives",
        "get",
        "/api/v1/organizations/{org}/representatives/",
        CREATOR_OR_ADMIN,
    ),
    ep("accreditation-request-list", "get", "/api/v1/accreditation-requests/", MEMBER),
    ep(
        "accreditation-request-list",
        "post",
        "/api/v1/accreditation-requests/",
        MEMBER,
        {"proposed_name": "Matrix Guild", "reference_number": "ACC-M"},
    ),
    ep("accreditation-request-detail", "get", "/api/v1/accreditation-requests/{pending}/", MEMBER),
    ep(
        "accreditation-request-withdraw",
        "post",
        "/api/v1/accreditation-requests/{pending}/withdraw/",
        MEMBER,
    ),
    # admin: accreditation, organizations, creator assignments
    ep("admin-accreditation-request-list", "get", "/api/v1/admin/accreditation-requests/", ADMIN),
    ep(
        "admin-accreditation-request-detail",
        "get",
        "/api/v1/admin/accreditation-requests/{pending}/",
        ADMIN,
    ),
    ep(
        "admin-accreditation-request-approve",
        "post",
        "/api/v1/admin/accreditation-requests/{pending}/approve/",
        ADMIN,
        {"reason": "ok"},
    ),
    ep(
        "admin-accreditation-request-reject",
        "post",
        "/api/v1/admin/accreditation-requests/{pending}/reject/",
        ADMIN,
        {"reason": "no"},
    ),
    ep("admin-organization-list", "get", "/api/v1/admin/organizations/", ADMIN),
    ep("admin-organization-detail", "get", "/api/v1/admin/organizations/{org}/", ADMIN),
    ep(
        "admin-organization-detail",
        "patch",
        "/api/v1/admin/organizations/{org}/",
        ADMIN,
        {"description": "d"},
    ),
    ep(
        "admin-organization-revoke-accreditation",
        "post",
        "/api/v1/admin/organizations/{org}/revoke-accreditation/",
        ADMIN,
        {"reason": "r"},
    ),
    ep(
        "admin-organization-representatives",
        "get",
        "/api/v1/admin/organizations/{org}/representatives/",
        ADMIN,
    ),
    ep(
        "admin-organization-representatives",
        "post",
        "/api/v1/admin/organizations/{org}/representatives/",
        ADMIN,
        {"user": "{participant}", "reason": "r"},
    ),
    ep("admin-representative-list", "get", "/api/v1/admin/representatives/", ADMIN),
    ep("admin-representative-detail", "get", "/api/v1/admin/representatives/{rep}/", ADMIN),
    ep(
        "admin-representative-end",
        "post",
        "/api/v1/admin/representatives/{rep}/end/",
        ADMIN,
        {"reason": "r"},
    ),
    # --- Phase 2: public discovery (drafts and removed surveys are 404 for everyone) ---
    ep("survey-list", "get", "/api/v1/surveys/", PUBLIC),
    ep("survey-detail", "get", "/api/v1/surveys/{live}/", PUBLIC),
    ep("survey-eligibility", "get", "/api/v1/surveys/{live}/eligibility/", PUBLIC),
    ep("survey-cover", "get", "/api/v1/surveys/{live}/cover/", PUBLIC),
    # --- Phase 2: creator workspace ---
    # Phase 4: college reference list for the survey builder
    ep("creator-college-list", "get", "/api/v1/creator/colleges/", CREATOR),
    # Phase 5 GENES: no API key in tests, so allowed callers get 503 (never a 401/403 denial).
    ep(
        "creator-survey-generate",
        "post",
        "/api/v1/creator/surveys/generate/",
        CREATOR,
        {
            "organization": "{org}",
            "prompt": "A survey about campus library services.",
            "question_count": 3,
        },
    ),
    ep("creator-survey-list", "get", "/api/v1/creator/surveys/", CREATOR),
    ep(
        "creator-survey-list",
        "post",
        "/api/v1/creator/surveys/",
        CREATOR,
        {"organization": "{org}", "title": "Matrix new"},
    ),
    ep("creator-survey-detail", "get", "/api/v1/creator/surveys/{draft}/", CREATOR),
    ep(
        "creator-survey-detail",
        "patch",
        "/api/v1/creator/surveys/{draft}/",
        CREATOR,
        {"title": "Renamed"},
    ),
    ep("creator-survey-detail", "delete", "/api/v1/creator/surveys/{draft}/", CREATOR),
    ep("creator-survey-readiness", "get", "/api/v1/creator/surveys/{draft}/readiness/", CREATOR),
    ep("creator-survey-preview", "get", "/api/v1/creator/surveys/{draft}/preview/", CREATOR),
    ep("creator-survey-publish", "post", "/api/v1/creator/surveys/{draft}/publish/", CREATOR),
    ep(
        "creator-survey-unschedule",
        "post",
        "/api/v1/creator/surveys/{draft}/unschedule/",
        CREATOR,
    ),
    ep("creator-survey-close", "post", "/api/v1/creator/surveys/{live}/close/", CREATOR),
    ep(
        "creator-survey-cover",
        "put",
        "/api/v1/creator/surveys/{draft}/cover/",
        CREATOR,
        {},
        "multipart",
    ),
    ep("creator-survey-cover", "delete", "/api/v1/creator/surveys/{draft}/cover/", CREATOR),
    ep("creator-question-list", "get", "/api/v1/creator/surveys/{draft}/questions/", CREATOR),
    ep(
        "creator-question-list",
        "post",
        "/api/v1/creator/surveys/{draft}/questions/",
        CREATOR,
        {"prompt": "P", "question_type": "RATING"},
    ),
    ep(
        "creator-question-detail",
        "get",
        "/api/v1/creator/surveys/{draft}/questions/{question}/",
        CREATOR,
    ),
    ep(
        "creator-question-detail",
        "patch",
        "/api/v1/creator/surveys/{draft}/questions/{question}/",
        CREATOR,
        {"prompt": "Changed"},
    ),
    ep(
        "creator-question-detail",
        "delete",
        "/api/v1/creator/surveys/{draft}/questions/{question}/",
        CREATOR,
    ),
    ep(
        "creator-question-reorder",
        "post",
        "/api/v1/creator/surveys/{draft}/questions/reorder/",
        CREATOR,
        {"question_ids": ["{question}"]},
    ),
    # --- Phase 2: administrative oversight ---
    ep("admin-survey-list", "get", "/api/v1/admin/surveys/", ADMIN),
    ep("admin-survey-detail", "get", "/api/v1/admin/surveys/{draft}/", ADMIN),
    ep(
        "admin-survey-remove",
        "post",
        "/api/v1/admin/surveys/{live}/remove/",
        ADMIN,
        {"reason_category": "SPAM", "note": "m"},
    ),
    ep("admin-survey-close", "post", "/api/v1/admin/surveys/{live}/close/", ADMIN),
    ep("admin-survey-removal-list", "get", "/api/v1/admin/survey-removals/", ADMIN),
    ep(
        "admin-survey-removal-detail",
        "get",
        "/api/v1/admin/survey-removals/{removal}/",
        ADMIN,
    ),
    # --- Phase 3: participation and own response ---
    ep("survey-participation", "get", "/api/v1/surveys/{live}/participation/", VERIFIED),
    ep("survey-response", "get", "/api/v1/surveys/{live}/response/", VERIFIED),
    ep("survey-response", "post", "/api/v1/surveys/{live}/response/", MEMBER, {"answers": []}),
    ep("survey-response", "put", "/api/v1/surveys/{live}/response/", MEMBER, {"answers": []}),
    ep(
        "survey-response-withdraw",
        "post",
        "/api/v1/surveys/{live}/response/withdraw/",
        VERIFIED,
        {"confirm": "WITHDRAW"},
    ),
    # --- Phase 3: results and text ---
    ep("survey-results", "get", "/api/v1/surveys/{live}/results/", PUBLIC),
    ep(
        "survey-text-responses",
        "get",
        "/api/v1/surveys/{text_survey}/text-responses/?question={text_question}",
        PUBLIC,
    ),
    ep("creator-survey-results", "get", "/api/v1/creator/surveys/{live}/results/", CREATOR),
    ep(
        "creator-survey-text-responses",
        "get",
        "/api/v1/creator/surveys/{text_survey}/text-responses/?question={text_question}",
        CREATOR,
    ),
    # --- Phase 3: administration ---
    ep("admin-survey-results", "get", "/api/v1/admin/surveys/{live}/results/", ADMIN),
    ep("admin-survey-participation", "get", "/api/v1/admin/surveys/{live}/participation/", ADMIN),
    ep("admin-participation-stats", "get", "/api/v1/admin/participation-stats/", ADMIN),
    ep("admin-submission-attempts", "get", "/api/v1/admin/submission-attempts/", ADMIN),
    ep("admin-text-moderation-list", "get", "/api/v1/admin/text-moderation/", ADMIN),
    ep(
        "admin-text-moderation-detail",
        "get",
        "/api/v1/admin/text-moderation/{moderation_item}/",
        ADMIN,
    ),
    ep(
        "admin-text-moderation-approve",
        "post",
        "/api/v1/admin/text-moderation/{moderation_item}/approve/",
        ADMIN,
        {"public_text": "Hello", "confirm_deidentified": True},
    ),
    ep(
        "admin-text-moderation-reject",
        "post",
        "/api/v1/admin/text-moderation/{moderation_item}/reject/",
        ADMIN,
        {"reason": "OTHER"},
    ),
    ep("admin-maintenance-run-list", "get", "/api/v1/admin/maintenance-runs/", ADMIN),
    ep(
        "admin-maintenance-run-detail",
        "get",
        "/api/v1/admin/maintenance-runs/{maintenance_run}/",
        ADMIN,
    ),
]


@pytest.fixture
def actors(make_user, client_for, api_client):
    from tests.matrix_support import make_creator

    participant = make_user()
    admin = make_user(admin=True)
    creator, organization = make_creator(make_user, admin)
    clients = {
        "anonymous": api_client,
        "participant": client_for(participant),
        "creator": client_for(creator),
        "admin": client_for(admin),
    }
    return clients, {
        "participant": participant,
        "admin": admin,
        "creator": creator,
        "organization": organization,
    }


@pytest.fixture
def objects(actors, college, make_membership):
    from apps.audit.service import record_event
    from apps.memberships.models import College
    from tests.matrix_support import extra_objects

    _, people = actors
    spare_college = College.objects.create(code="SPARE", name="Spare College")
    record = make_membership(email="spare@cmu.edu.ph", member_type="FACULTY")
    return {
        "college": spare_college.pk,
        "record": record.pk,
        "participant": people["participant"].pk,
        "event": record_event("matrix.seed").pk,
        **extra_objects(people),
    }


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=str)
@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(endpoint, role, actors, objects):
    clients, _ = actors
    client = clients[role]
    path = endpoint.path.format(**objects)
    data = {key: _fill(value, objects) for key, value in (endpoint.data or {}).items()}
    response = getattr(client, endpoint.method)(path, data, format=endpoint.format)
    code = _error_code(response)
    if role in endpoint.allowed:
        assert code not in DENIAL_CODES, (
            f"{role} should reach {endpoint}: got {response.status_code} {response.content[:200]}"
        )
    else:
        expected = (401, "not_authenticated") if role == "anonymous" else (403, "permission_denied")
        assert (response.status_code, code) == expected, (
            f"{role} must be denied on {endpoint}: got {response.status_code} {code}"
        )


DENIAL_CODES = {"not_authenticated", "permission_denied"}


def _fill(value, objects):
    if isinstance(value, str):
        return value.format(**objects)
    if isinstance(value, list):
        return [_fill(item, objects) for item in value]
    return value


def _error_code(response) -> str | None:
    if response.status_code < 400 or "json" not in response.get("Content-Type", ""):
        return None
    return response.json().get("error", {}).get("code")


def _url_names(patterns, prefix="") -> set[str]:
    names = set()
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            names |= _url_names(pattern.url_patterns, prefix + str(pattern.pattern))
        elif isinstance(pattern, URLPattern) and pattern.name:
            names.add(pattern.name)
    return names


# Token-authorised routes: not role-based (no session auth, AllowAny + bearer secret), so the
# 401/403 matrix does not apply. Every role without the token gets the same 404 (existence is
# hidden); only the bearer token grants access, regardless of the caller's session/role.
TOKEN_ENDPOINTS = {"maintenance-run": ("post", "/api/v1/maintenance/run/")}
MAINTENANCE_TOKEN = "m" * 40


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("name", TOKEN_ENDPOINTS)
def test_token_endpoint_denies_every_role_without_valid_token(name, role, actors, settings):
    settings.UNIVOX_MAINTENANCE_TOKEN = MAINTENANCE_TOKEN
    clients, _ = actors
    method, path = TOKEN_ENDPOINTS[name]
    call = getattr(clients[role], method)
    assert call(path).status_code == 404  # no token
    assert call(path, HTTP_AUTHORIZATION="Bearer wrong").status_code == 404
    assert call(path, HTTP_AUTHORIZATION=f"Basic {MAINTENANCE_TOKEN}").status_code == 404
    settings.UNIVOX_MAINTENANCE_TOKEN = ""  # endpoint disabled: even the "right" token is denied
    assert call(path, HTTP_AUTHORIZATION=f"Bearer {MAINTENANCE_TOKEN}").status_code == 404


@pytest.mark.parametrize("name", TOKEN_ENDPOINTS)
def test_token_endpoint_allows_valid_token_for_anonymous_caller(name, actors, settings):
    settings.UNIVOX_MAINTENANCE_TOKEN = MAINTENANCE_TOKEN
    clients, _ = actors
    method, path = TOKEN_ENDPOINTS[name]
    response = getattr(clients["anonymous"], method)(
        path, HTTP_AUTHORIZATION=f"Bearer {MAINTENANCE_TOKEN}"
    )
    assert response.status_code == 200


def test_matrix_covers_every_api_route():
    routed = _url_names(get_resolver().url_patterns)
    covered = {endpoint.name for endpoint in ENDPOINTS} | set(TOKEN_ENDPOINTS)
    assert routed - covered == set(), "API routes missing from the permission matrix"
    assert covered - routed == set(), "matrix rows for routes that do not exist"
