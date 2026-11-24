"""Phase 4 (M4.13): college reference list for the survey builder's eligibility picker."""

from __future__ import annotations

import pytest
from django.utils import timezone

from apps.memberships.models import College
from apps.organizations.models import OrganizationRepresentative

pytestmark = pytest.mark.django_db

URL = "/api/v1/creator/colleges/"


def test_active_creator_gets_active_colleges_code_and_name_only(survey_env):
    College.objects.create(code="ZZOLD", name="Closed College", is_active=False)
    response = survey_env.client("creator").get(URL)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)  # not paginated
    codes = [item["code"] for item in body]
    assert "ZZOLD" not in codes
    assert codes == sorted(codes)
    assert all(set(item) == {"code", "name"} for item in body)
    assert set(codes) == set(College.objects.filter(is_active=True).values_list("code", flat=True))


@pytest.mark.parametrize("role", ["participant", "admin", "anonymous"])
def test_non_creators_are_refused(survey_env, role):
    response = survey_env.client(role).get(URL)
    assert response.status_code == (401 if role == "anonymous" else 403)


def test_former_creator_is_refused(survey_env, client_for):
    OrganizationRepresentative.objects.filter(user=survey_env.creator).update(end_at=timezone.now())
    response = client_for(survey_env.creator).get(URL)
    assert response.status_code == 403


def test_write_methods_are_not_allowed(survey_env):
    response = survey_env.client("creator").post(URL, {"code": "X", "name": "Y"}, format="json")
    assert response.status_code == 405
