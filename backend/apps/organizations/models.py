"""Organizations, accreditation requests and creator assignments (D-007).

History is preserved: requests are never deleted, and a representative assignment is
ended (end_at, ended_by, end_reason) rather than removed.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone


class OrganizationStatus(models.TextChoices):
    ACCREDITED = "ACCREDITED", "Accredited"
    REVOKED = "REVOKED", "Accreditation revoked"


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150)
    acronym = models.CharField(max_length=20, blank=True, default="")
    description = models.TextField(max_length=2000, blank=True, default="")
    status = models.CharField(
        max_length=10, choices=OrganizationStatus.choices, default=OrganizationStatus.ACCREDITED
    )
    accreditation_reference = models.CharField(max_length=64)
    accredited_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    revoked_reason = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="organization_name_ci_unique"),
            models.CheckConstraint(
                condition=(
                    Q(status=OrganizationStatus.ACCREDITED, revoked_at__isnull=True)
                    | Q(status=OrganizationStatus.REVOKED, revoked_at__isnull=False)
                ),
                name="organization_revocation_consistent",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_accredited(self) -> bool:
        return self.status == OrganizationStatus.ACCREDITED


class AccreditationRequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pending review"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    WITHDRAWN = "WITHDRAWN", "Withdrawn by requester"


#: Statuses that stop the requester from submitting another request (D-050). An approved
#: request keeps blocking even after the organization's accreditation is revoked.
BLOCKING_REQUEST_STATUSES = (
    AccreditationRequestStatus.PENDING,
    AccreditationRequestStatus.APPROVED,
)


class AccreditationRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Set when the request re-accredits an existing organization, or once approved.
    organization = models.ForeignKey(
        Organization,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="accreditation_requests",
    )
    proposed_name = models.CharField(max_length=150)
    proposed_acronym = models.CharField(max_length=20, blank=True, default="")
    description = models.TextField(max_length=2000, blank=True, default="")
    reference_number = models.CharField(max_length=64)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="accreditation_requests"
    )
    status = models.CharField(
        max_length=10,
        choices=AccreditationRequestStatus.choices,
        default=AccreditationRequestStatus.PENDING,
    )
    submitted_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.CharField(max_length=500, blank=True, default="")
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["status", "submitted_at"])]
        constraints = [
            # D-050: at most one pending-or-approved request per account.
            models.UniqueConstraint(
                fields=["requested_by"],
                condition=Q(status__in=BLOCKING_REQUEST_STATUSES),
                name="accreditation_one_blocking_per_account",
            ),
            # One pending request per organization name.
            models.UniqueConstraint(
                Lower("proposed_name"),
                condition=Q(status=AccreditationRequestStatus.PENDING),
                name="accreditation_one_pending_per_name",
            ),
            # A reference number backs at most one live (pending or approved) request.
            models.UniqueConstraint(
                "reference_number",
                condition=Q(
                    status__in=[
                        AccreditationRequestStatus.PENDING,
                        AccreditationRequestStatus.APPROVED,
                    ]
                ),
                name="accreditation_reference_live_unique",
            ),
            # No self-approval, ever.
            models.CheckConstraint(
                condition=Q(reviewed_by__isnull=True) | ~Q(reviewed_by=F("requested_by")),
                name="accreditation_no_self_review",
            ),
            # Decided requests carry reviewer, time and reason; open ones carry none.
            models.CheckConstraint(
                condition=(
                    Q(
                        status__in=[
                            AccreditationRequestStatus.PENDING,
                            AccreditationRequestStatus.WITHDRAWN,
                        ],
                        reviewed_by__isnull=True,
                        reviewed_at__isnull=True,
                    )
                    | (
                        Q(
                            status__in=[
                                AccreditationRequestStatus.APPROVED,
                                AccreditationRequestStatus.REJECTED,
                            ],
                            reviewed_by__isnull=False,
                            reviewed_at__isnull=False,
                        )
                        & ~Q(decision_reason="")
                    )
                ),
                name="accreditation_decision_consistent",
            ),
        ]

    def __str__(self):
        return f"{self.proposed_name} ({self.status})"


class RepresentativeRole(models.TextChoices):
    CREATOR = "CREATOR", "Survey creator"


class RepresentativeQuerySet(models.QuerySet):
    def active(self):
        return self.filter(end_at__isnull=True)

    def active_creators(self):
        return self.active().filter(
            role=RepresentativeRole.CREATOR,
            organization__status=OrganizationStatus.ACCREDITED,
            user__is_active=True,
        )


class OrganizationRepresentative(models.Model):
    """An administrator-assigned role of a member within an organization, with history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="representatives"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="representative_roles"
    )
    role = models.CharField(
        max_length=10, choices=RepresentativeRole.choices, default=RepresentativeRole.CREATOR
    )
    start_at = models.DateTimeField(default=timezone.now)
    end_at = models.DateTimeField(null=True, blank=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    end_reason = models.CharField(max_length=500, blank=True, default="")

    objects = RepresentativeQuerySet.as_manager()

    class Meta:
        ordering = ["-start_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user", "role"],
                condition=Q(end_at__isnull=True),
                name="representative_one_active_per_role",
            ),
            models.CheckConstraint(
                condition=Q(end_at__isnull=True) | Q(end_at__gte=F("start_at")),
                name="representative_end_after_start",
            ),
            # Creator access is never self-granted.
            models.CheckConstraint(
                condition=~Q(assigned_by=F("user")), name="representative_not_self_assigned"
            ),
        ]

    def __str__(self):
        return f"{self.user_id} @ {self.organization_id} ({self.role})"

    @property
    def is_active(self) -> bool:
        return self.end_at is None
