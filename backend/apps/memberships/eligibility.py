"""Verified membership attributes. Survey eligibility (Phase 2) must read only from here."""

from __future__ import annotations

from dataclasses import dataclass

from .models import MembershipStatus


@dataclass(frozen=True)
class VerifiedAttributes:
    member_type: str
    college_code: str
    year_level: int | None


def get_verified_attributes(user) -> VerifiedAttributes | None:
    """Attributes from the administrator-managed record linked to a verified account.

    Returns None when the account is unverified, inactive, unlinked or the record is
    inactive. No attribute stored on the user account is consulted.
    """
    if not (user and user.is_authenticated and user.is_active and user.email_verified_at):
        return None
    record = user.membership
    if record is None or record.status != MembershipStatus.ACTIVE:
        return None
    return VerifiedAttributes(
        member_type=record.member_type,
        college_code=record.college.code,
        year_level=record.year_level,
    )


def link_user_to_record(user) -> None:
    """Attach the membership record with the same institutional email, if any."""
    from .models import MembershipRecord

    record = MembershipRecord.objects.filter(institutional_email=user.email).first()
    if record is not None and user.membership_id != record.pk:
        user.membership = record
        user.save(update_fields=["membership"])


def link_record_to_user(record) -> None:
    """Attach a verified account with the record's email, if one exists."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    user = User.objects.filter(
        email=record.institutional_email, email_verified_at__isnull=False
    ).first()
    if user is not None and user.membership_id != record.pk:
        user.membership = record
        user.save(update_fields=["membership"])
