"""Account withdrawal (M1.6, D-012)."""

import uuid

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import EmailOTP, User
from apps.audit.service import Actions, record_event
from apps.common.exceptions import BusinessRuleError

from .guard import participation_guard
from .models import AccountWithdrawal
from .signals import account_withdrawn

WITHDRAWN_DOMAIN = "withdrawn.invalid"


def withdraw_account(user: User, *, http_request=None) -> None:
    """Deactivate the account, remove its PII and keep only the participation guard.

    Kept: the anonymized user row (so foreign keys in history stay valid), audit events
    (which reference the account id only), and the administrator-managed membership record
    (institutional data, now unlinked).
    Removed: email, display name, password, sessions, OTPs, role grants.
    """
    from apps.organizations.models import (
        AccreditationRequest,
        AccreditationRequestStatus,
        OrganizationRepresentative,
    )
    from apps.organizations.services import end_assignment

    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if user.withdrawn_at is not None:
            raise BusinessRuleError("The account has already been withdrawn.")
        if user.is_administrator:
            admins = User.objects.select_for_update().filter(is_administrator=True).count()
            if admins <= 1:
                raise BusinessRuleError(
                    "The last administrator cannot withdraw. Grant the role to someone else first."
                )

        original_email = user.email
        guard = participation_guard(original_email)
        AccountWithdrawal.objects.create(participation_guard=guard)
        account_withdrawn.send(sender=User, user=user, participation_guard=guard)

        reps = OrganizationRepresentative.objects.active().filter(user=user).select_for_update()
        ended = 0
        for rep in reps:
            end_assignment(rep, actor=user, reason="Account withdrawn", http_request=http_request)
            ended += 1
        pending = AccreditationRequest.objects.filter(
            requested_by=user, status=AccreditationRequestStatus.PENDING
        ).update(status=AccreditationRequestStatus.WITHDRAWN, withdrawn_at=timezone.now())

        EmailOTP.objects.filter(email=original_email).delete()

        user.email = f"withdrawn-{uuid.uuid4().hex}@{WITHDRAWN_DOMAIN}"
        user.display_name = ""
        user.set_unusable_password()  # also ends every session (auth hash changes)
        user.is_active = False
        user.is_administrator = False
        user.is_staff = False
        user.is_superuser = False
        user.membership = None
        user.last_login = None
        user.withdrawn_at = timezone.now()
        user.save()

        record_event(
            Actions.ACCOUNT_WITHDRAWN,
            actor=user,
            target=user,
            request=http_request,
            payload={"assignments_ended": ended, "requests_withdrawn": pending},
        )
