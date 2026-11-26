"""Accreditation and creator-assignment workflows. Every decision is audited."""

from __future__ import annotations

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.audit.service import Actions, record_event
from apps.common.exceptions import BusinessRuleError, ConflictError
from apps.memberships.eligibility import get_verified_attributes

from .models import (
    BLOCKING_REQUEST_STATUSES,
    AccreditationRequest,
    AccreditationRequestStatus,
    Organization,
    OrganizationRepresentative,
    OrganizationStatus,
    RepresentativeRole,
)


class SelfReviewForbidden(PermissionDenied):
    default_detail = "You cannot review your own accreditation request."
    default_code = "self_review_forbidden"


class SelfAssignmentForbidden(PermissionDenied):
    default_detail = "Creator access cannot be self-granted."
    default_code = "self_assignment_forbidden"


def _locked_pending(request_id) -> AccreditationRequest:
    req = AccreditationRequest.objects.select_for_update().get(pk=request_id)
    if req.status != AccreditationRequestStatus.PENDING:
        raise ConflictError(f"The request is already {req.status.lower()}.")
    return req


class AccreditationRequestExists(ConflictError):
    default_code = "accreditation_request_exists"


def _blocking_conflict(blocking: AccreditationRequest) -> AccreditationRequestExists:
    if blocking.status == AccreditationRequestStatus.PENDING:
        return AccreditationRequestExists(
            "You already have a pending accreditation request. Wait for the review, or "
            "withdraw it before submitting another."
        )
    return AccreditationRequestExists(
        "Your account already has an approved accreditation request, so another request "
        "is not permitted. Contact an administrator if your organization's situation changed."
    )


def submit_request(*, user, data: dict, http_request=None) -> AccreditationRequest:
    """D-050: one blocking (pending or approved) request per account, whatever the name or
    reference number. Rejected and withdrawn requests stay in history and do not block.
    The account row is locked so two simultaneous submissions are serialized; the partial
    unique constraint ``accreditation_one_blocking_per_account`` is the backstop."""
    User = get_user_model()
    try:
        with transaction.atomic():
            User.objects.select_for_update().only("pk").get(pk=user.pk)
            blocking = (
                AccreditationRequest.objects.filter(
                    requested_by=user, status__in=BLOCKING_REQUEST_STATUSES
                )
                .order_by("-submitted_at")
                .first()
            )
            if blocking is not None:
                raise _blocking_conflict(blocking)
            existing = Organization.objects.filter(name__iexact=data["proposed_name"]).first()
            if existing is not None and existing.is_accredited:
                raise BusinessRuleError("This organization is already accredited.")
            req = AccreditationRequest.objects.create(
                requested_by=user, organization=existing, **data
            )
            record_event(
                Actions.ACCREDITATION_REQUESTED,
                actor=user,
                target=req,
                request=http_request,
                payload={"reaccreditation": existing is not None},
            )
    except IntegrityError as exc:
        if "accreditation_one_blocking_per_account" in str(exc):
            raise AccreditationRequestExists(
                "You already have a pending or approved accreditation request."
            ) from exc
        raise ConflictError(
            "A pending request for this organization, or a live request with this "
            "reference number, already exists."
        ) from exc
    return req


def withdraw_request(*, user, request_id, http_request=None) -> AccreditationRequest:
    with transaction.atomic():
        req = _locked_pending(request_id)
        if req.requested_by_id != user.pk:
            raise PermissionDenied()
        req.status = AccreditationRequestStatus.WITHDRAWN
        req.withdrawn_at = timezone.now()
        req.save(update_fields=["status", "withdrawn_at"])
        record_event(Actions.ACCREDITATION_WITHDRAWN, actor=user, target=req, request=http_request)
    return req


def approve_request(
    *, reviewer, request_id, reason: str, http_request=None
) -> AccreditationRequest:
    with transaction.atomic():
        req = _locked_pending(request_id)
        if req.requested_by_id == reviewer.pk:
            raise SelfReviewForbidden()
        now = timezone.now()
        if req.organization_id:
            org = Organization.objects.select_for_update().get(pk=req.organization_id)
            if org.is_accredited:
                raise ConflictError("The organization is already accredited.")
            org.status = OrganizationStatus.ACCREDITED
            org.accreditation_reference = req.reference_number
            org.accredited_at = now
            org.revoked_at = None
            org.revoked_by = None
            org.revoked_reason = ""
            org.save()
        else:
            if Organization.objects.filter(name__iexact=req.proposed_name).exists():
                raise ConflictError("An organization with this name already exists.")
            org = Organization.objects.create(
                name=req.proposed_name,
                acronym=req.proposed_acronym,
                description=req.description,
                accreditation_reference=req.reference_number,
                accredited_at=now,
            )
            req.organization = org
        req.status = AccreditationRequestStatus.APPROVED
        req.reviewed_by = reviewer
        req.reviewed_at = now
        req.decision_reason = reason
        req.save()
        record_event(
            Actions.ACCREDITATION_APPROVED,
            actor=reviewer,
            target=req,
            request=http_request,
            payload={"organization_id": str(org.pk), "reason": reason},
        )
    return req


def reject_request(*, reviewer, request_id, reason: str, http_request=None) -> AccreditationRequest:
    with transaction.atomic():
        req = _locked_pending(request_id)
        if req.requested_by_id == reviewer.pk:
            raise SelfReviewForbidden()
        req.status = AccreditationRequestStatus.REJECTED
        req.reviewed_by = reviewer
        req.reviewed_at = timezone.now()
        req.decision_reason = reason
        req.save()
        record_event(
            Actions.ACCREDITATION_REJECTED,
            actor=reviewer,
            target=req,
            request=http_request,
            payload={"reason": reason},
        )
    return req


def end_assignment(rep: OrganizationRepresentative, *, actor, reason: str, http_request=None):
    rep.end_at = timezone.now()
    rep.ended_by = actor
    rep.end_reason = reason
    rep.save(update_fields=["end_at", "ended_by", "end_reason"])
    record_event(
        Actions.REPRESENTATIVE_ENDED,
        actor=actor,
        target=rep,
        request=http_request,
        payload={
            "organization_id": str(rep.organization_id),
            "user_id": str(rep.user_id),
            "reason": reason,
        },
    )


def revoke_accreditation(*, actor, organization_id, reason: str, http_request=None):
    with transaction.atomic():
        org = Organization.objects.select_for_update().get(pk=organization_id)
        if not org.is_accredited:
            raise ConflictError("The organization's accreditation is already revoked.")
        org.status = OrganizationStatus.REVOKED
        org.revoked_at = timezone.now()
        org.revoked_by = actor
        org.revoked_reason = reason
        org.save()
        # Revoking accreditation ends every creator assignment (history is kept).
        active = list(org.representatives.active().select_for_update())
        for rep in active:
            end_assignment(
                rep,
                actor=actor,
                reason=f"Accreditation revoked: {reason}",
                http_request=http_request,
            )
        # D-032: close active surveys and cancel scheduled ones in the same transaction.
        surveys = {"closed": 0, "unscheduled": 0}
        if apps.is_installed("apps.surveys"):
            from apps.surveys.services import handle_organization_revoked

            surveys = handle_organization_revoked(
                organization=org, actor=actor, http_request=http_request
            )
        record_event(
            Actions.ORGANIZATION_REVOKED,
            actor=actor,
            target=org,
            request=http_request,
            payload={
                "reason": reason,
                "assignments_ended": len(active),
                "surveys_closed": surveys["closed"],
                "surveys_unscheduled": surveys["unscheduled"],
            },
        )
    return org


def assign_creator(*, actor, organization_id, user, reason: str, http_request=None):
    if user.pk == actor.pk:
        raise SelfAssignmentForbidden()
    with transaction.atomic():
        org = Organization.objects.select_for_update().get(pk=organization_id)
        if not org.is_accredited:
            raise BusinessRuleError("Creator access requires an accredited organization.")
        if get_verified_attributes(user) is None:
            raise BusinessRuleError(
                "The user needs a verified account with an active membership record."
            )
        if org.representatives.active().filter(user=user, role=RepresentativeRole.CREATOR).exists():
            raise ConflictError("The user already has creator access for this organization.")
        rep = OrganizationRepresentative.objects.create(
            organization=org, user=user, role=RepresentativeRole.CREATOR, assigned_by=actor
        )
        record_event(
            Actions.REPRESENTATIVE_ASSIGNED,
            actor=actor,
            target=rep,
            request=http_request,
            payload={"organization_id": str(org.pk), "user_id": str(user.pk), "reason": reason},
        )
    return rep


def end_creator(*, actor, representative_id, reason: str, http_request=None):
    with transaction.atomic():
        rep = OrganizationRepresentative.objects.select_for_update().get(pk=representative_id)
        if not rep.is_active:
            raise ConflictError("The assignment has already ended.")
        end_assignment(rep, actor=actor, reason=reason, http_request=http_request)
    return rep
