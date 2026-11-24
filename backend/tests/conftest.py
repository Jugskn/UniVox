import itertools
import re

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

PASSWORD = "Correct-Horse-Battery-42"
_seq = itertools.count(1)


@pytest.fixture(autouse=True)
def _clear_cache():
    """Throttle counters live in the cache (and, during a simulated Redis outage, in the
    fallback cache behind an open circuit breaker); isolate them per test."""
    from apps.common import resilient_cache

    def reset():
        cache.clear()
        resilient_cache._fallback.clear()
        resilient_cache.redis_breaker.reset()

    reset()
    yield
    reset()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}{next(_seq)}@cmu.edu.ph"


def last_code(email: str) -> str:
    for message in reversed(mail.outbox):
        if email in message.to:
            match = re.search(r"\b(\d{6})\b", message.body)
            if match:
                return match.group(1)
    raise AssertionError(f"no code mailed to {email}")


@pytest.fixture
def college(db):
    from apps.memberships.models import College

    return College.objects.get_or_create(
        code="CAS", defaults={"name": "College of Arts and Sciences"}
    )[0]


@pytest.fixture
def other_college(db):
    from apps.memberships.models import College

    return College.objects.get_or_create(code="COE", defaults={"name": "College of Engineering"})[0]


@pytest.fixture
def make_membership(db, college):
    from apps.memberships.models import MembershipRecord, MemberType

    def _make(email=None, member_type=MemberType.STUDENT, year_level=2, col=None, **extra):
        if member_type == MemberType.FACULTY:
            year_level = None
        return MembershipRecord.objects.create(
            institutional_email=email or unique_email("member"),
            full_name=extra.pop("full_name", "Test Member"),
            member_type=member_type,
            college=col or college,
            year_level=year_level,
            **extra,
        )

    return _make


@pytest.fixture
def make_user(db, make_membership):
    from apps.accounts.models import User

    def _make(email=None, *, verified=True, admin=False, membership=True, password=PASSWORD):
        email = email or unique_email()
        user = User.objects.create_user(
            email,
            password,
            is_active=verified,
            email_verified_at=timezone.now() if verified else None,
            is_administrator=admin,
        )
        if membership and verified:
            user.membership = make_membership(email=email)
            user.save(update_fields=["membership"])
        return user

    return _make


@pytest.fixture
def participant(make_user):
    return make_user()


@pytest.fixture
def admin_user(make_user):
    return make_user(admin=True)


@pytest.fixture
def client_for():
    def _client(user) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    return _client


@pytest.fixture(autouse=True)
def _isolated_media(settings, tmp_path):
    """Cover images go to a per-test directory, never to the developer's media folder."""
    storages = {**settings.STORAGES}
    storages["covers"] = {
        **storages["covers"],
        "OPTIONS": {**storages["covers"]["OPTIONS"], "location": str(tmp_path / "covers")},
    }
    settings.STORAGES = storages
    return tmp_path / "covers"


@pytest.fixture
def survey_env(make_user, client_for, other_college):
    """An administrator, an accredited organization with one creator, and clients."""
    from tests.survey_support import SurveyEnv

    return SurveyEnv.build(make_user, client_for)


@pytest.fixture
def results_env(survey_env):
    """The survey environment plus a published five-question survey (LIVE, EVERYONE)."""
    from tests.response_support import ResultsEnv, full_survey

    survey = full_survey(survey_env.org, survey_env.creator)
    return ResultsEnv(
        survey_env.admin, survey_env.creator, survey_env.org, survey, survey_env.make_user
    )
