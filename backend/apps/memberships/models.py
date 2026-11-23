"""Administrator-managed membership records: the only source of eligibility (D-006)."""

import uuid

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.accounts.emails import validate_institutional_email

MAX_YEAR_LEVEL = 6


class MemberType(models.TextChoices):
    STUDENT = "STUDENT", "Student"
    FACULTY = "FACULTY", "Faculty"


class MembershipStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    INACTIVE = "INACTIVE", "Inactive"


class College(models.Model):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="college_name_ci_unique"),
            models.CheckConstraint(
                condition=Q(code__regex=r"^[A-Z0-9-]+$"), name="college_code_format"
            ),
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


class MembershipRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institutional_email = models.EmailField(
        max_length=254, unique=True, validators=[validate_institutional_email]
    )
    institutional_id = models.CharField(max_length=32, unique=True, null=True, blank=True)
    full_name = models.CharField(max_length=150)
    member_type = models.CharField(max_length=8, choices=MemberType.choices)
    college = models.ForeignKey(College, on_delete=models.PROTECT, related_name="members")
    year_level = models.PositiveSmallIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=8, choices=MembershipStatus.choices, default=MembershipStatus.ACTIVE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["institutional_email"]
        indexes = [models.Index(fields=["member_type", "college", "year_level", "status"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(institutional_email=Lower("institutional_email")),
                name="membership_email_lowercase",
            ),
            # Students carry a year level 1..6; faculty never do.
            models.CheckConstraint(
                condition=(
                    Q(
                        member_type=MemberType.STUDENT,
                        year_level__gte=1,
                        year_level__lte=MAX_YEAR_LEVEL,
                    )
                    | Q(member_type=MemberType.FACULTY, year_level__isnull=True)
                ),
                name="membership_year_level_by_type",
            ),
        ]

    def __str__(self):
        return self.institutional_email
