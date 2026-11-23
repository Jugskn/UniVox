"""Role fixtures for the permission matrix. Extended as milestones add roles and objects."""

from django.apps import apps


def make_creator(make_user, admin):
    """A verified member holding an active creator assignment (once M1.5 exists)."""
    creator = make_user()
    if not apps.is_installed("apps.organizations"):
        return creator, None
    from apps.organizations.models import Organization, OrganizationRepresentative

    organization = Organization.objects.create(
        name="Matrix Society", acronym="MS", accreditation_reference="ACC-MATRIX"
    )
    OrganizationRepresentative.objects.create(
        organization=organization, user=creator, assigned_by=admin
    )
    return creator, organization


def extra_objects(people) -> dict:
    return {}
