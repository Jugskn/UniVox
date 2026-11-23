"""Fictional demo organization with an approved request and a creator assignment."""

from django.utils import timezone

from .models import (
    AccreditationRequest,
    AccreditationRequestStatus,
    Organization,
    OrganizationRepresentative,
)

DEMO_NAME = "UniVox Demo Society"
DEMO_REFERENCE = "DEMO-ACC-0001"


def seed_demo_organization(*, admin, creator) -> Organization:
    org, _ = Organization.objects.get_or_create(
        name=DEMO_NAME,
        defaults={
            "acronym": "UDS",
            "description": "A fictional organization for demonstrations.",
            "accreditation_reference": DEMO_REFERENCE,
        },
    )
    AccreditationRequest.objects.get_or_create(
        reference_number=DEMO_REFERENCE,
        status=AccreditationRequestStatus.APPROVED,
        defaults={
            "organization": org,
            "proposed_name": DEMO_NAME,
            "proposed_acronym": "UDS",
            "requested_by": creator,
            "reviewed_by": admin,
            "reviewed_at": timezone.now(),
            "decision_reason": "Demo data: fictional accreditation.",
        },
    )
    if (
        not OrganizationRepresentative.objects.active()
        .filter(organization=org, user=creator)
        .exists()
    ):
        OrganizationRepresentative.objects.create(organization=org, user=creator, assigned_by=admin)
    return org
