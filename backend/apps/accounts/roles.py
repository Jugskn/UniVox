"""Role model (M1.4).

- PARTICIPANT: a verified account linked to an ACTIVE membership record.
- SURVEY_CREATOR: an active representative assignment for an accredited organization
  (scoped per organization; assigned by an administrator, never self-granted).
- ADMINISTRATOR: the platform role, granted by another administrator or the CLI bootstrap.
"""

from __future__ import annotations

from apps.memberships.eligibility import get_verified_attributes


class Role:
    PARTICIPANT = "PARTICIPANT"
    SURVEY_CREATOR = "SURVEY_CREATOR"
    ADMINISTRATOR = "ADMINISTRATOR"


def creator_organizations(user) -> list:
    from django.apps import apps

    if not apps.is_installed("apps.organizations"):
        return []
    from apps.organizations.models import OrganizationRepresentative

    return list(
        OrganizationRepresentative.objects.active_creators()
        .filter(user=user)
        .select_related("organization")
    )


def role_summary(user) -> dict:
    roles = []
    if get_verified_attributes(user) is not None:
        roles.append(Role.PARTICIPANT)
    assignments = creator_organizations(user) if user.is_verified and user.is_active else []
    if assignments:
        roles.append(Role.SURVEY_CREATOR)
    if user.is_administrator:
        roles.append(Role.ADMINISTRATOR)
    return {
        "roles": roles,
        "creator_organizations": [
            {"id": str(a.organization_id), "name": a.organization.name, "since": a.start_at}
            for a in assignments
        ],
    }
