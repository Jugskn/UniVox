"""Who can see and manage which survey. Shared by the REST views and, later, push channels."""

from __future__ import annotations

from django.db.models import Q
from rest_framework.permissions import BasePermission

from apps.memberships.eligibility import get_verified_attributes
from apps.organizations.models import OrganizationRepresentative

from .eligibility import eligible_q
from .models import PUBLISHED_STATUSES, Discoverability, Survey


def _is_verified(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and user.email_verified_at)


def creator_organization_ids(user) -> set:
    """Organizations ``user`` is an active creator for (accredited organizations only)."""
    if not _is_verified(user):
        return set()
    return set(
        OrganizationRepresentative.objects.active_creators()
        .filter(user=user)
        .values_list("organization_id", flat=True)
    )


def is_survey_manager(user, survey) -> bool:
    """An active creator of the survey's organization."""
    return survey.organization_id in creator_organization_ids(user)


def is_administrator(user) -> bool:
    return _is_verified(user) and user.is_administrator


def discoverable_surveys(user):
    """Surveys public discovery may show to ``user`` (D-025).

    Never drafts or removed surveys. ``PUBLIC`` surveys are listed to everyone, including
    visitors and ineligible members; ``ELIGIBLE_ONLY`` surveys only to eligible members.
    """
    visible = Q(discoverability=Discoverability.PUBLIC)
    if _is_verified(user):
        attrs = get_verified_attributes(user)
        if attrs is not None:
            visible |= Q(discoverability=Discoverability.ELIGIBLE_ONLY) & eligible_q(attrs)
    return Survey.objects.filter(status__in=PUBLISHED_STATUSES).filter(visible)


def can_discover(user, survey) -> bool:
    return discoverable_surveys(user).filter(pk=survey.pk).exists()


def can_view_cover(user, survey) -> bool:
    return (
        is_administrator(user)
        or is_survey_manager(user, survey)
        or (survey.status in PUBLISHED_STATUSES and can_discover(user, survey))
    )


class IsActiveCreator(BasePermission):
    """A verified account with at least one active creator assignment."""

    message = "Creator access for an accredited organization is required."

    def has_permission(self, request, view):
        return bool(creator_organization_ids(request.user))

    def has_object_permission(self, request, view, obj):
        survey = obj if isinstance(obj, Survey) else obj.survey
        return is_survey_manager(request.user, survey)
