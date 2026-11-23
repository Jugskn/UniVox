"""Role fixtures and objects for the permission matrix."""

from apps.organizations.models import (
    AccreditationRequest,
    Organization,
    OrganizationRepresentative,
)


def make_creator(make_user, admin):
    """A verified member holding an active creator assignment."""
    creator = make_user()
    organization = Organization.objects.create(
        name="Matrix Society", acronym="MS", accreditation_reference="ACC-MATRIX"
    )
    OrganizationRepresentative.objects.create(
        organization=organization, user=creator, assigned_by=admin
    )
    return creator, organization


def extra_objects(people) -> dict:
    """Objects owned by the participant, so every role sees the same ids."""
    pending = AccreditationRequest.objects.create(
        proposed_name="Pending Guild",
        reference_number="ACC-PENDING",
        requested_by=people["participant"],
    )
    rep = OrganizationRepresentative.objects.get(user=people["creator"])
    return {"org": people["organization"].pk, "pending": pending.pk, "rep": rep.pk}
