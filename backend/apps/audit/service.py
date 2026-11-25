"""Single entry point for writing audit events."""

from __future__ import annotations

import hashlib
import hmac

from django.conf import settings

from .models import AuditEvent


class Actions:
    REGISTER_OTP_REQUESTED = "auth.register.otp_requested"
    REGISTER_COMPLETED = "auth.register.completed"
    RECOVERY_OTP_REQUESTED = "auth.recovery.otp_requested"
    RECOVERY_COMPLETED = "auth.recovery.completed"
    OTP_VERIFY_FAILED = "auth.otp.verify_failed"
    OTP_LOCKED = "auth.otp.locked"
    OTP_VERIFIED = "auth.otp.verified"
    LOGIN_SUCCEEDED = "auth.login.succeeded"
    LOGIN_FAILED = "auth.login.failed"
    LOGOUT = "auth.logout"
    PROFILE_UPDATED = "account.profile_updated"
    ACCOUNT_WITHDRAWN = "account.withdrawn"
    ADMIN_GRANTED = "role.administrator_granted"
    ADMIN_REVOKED = "role.administrator_revoked"
    ADMIN_PROVISIONED = "role.administrator_provisioned"
    ADMIN_PASSWORD_RESET = "account.administrator_password_reset"  # noqa: S105
    COLLEGE_CREATED = "college.created"
    COLLEGE_UPDATED = "college.updated"
    COLLEGE_DELETED = "college.deleted"
    MEMBERSHIP_CREATED = "membership.created"
    MEMBERSHIP_UPDATED = "membership.updated"
    MEMBERSHIP_DELETED = "membership.deleted"
    MEMBERSHIP_IMPORT_PREVIEWED = "membership.import_previewed"
    MEMBERSHIP_IMPORT_APPLIED = "membership.import_applied"
    ACCREDITATION_REQUESTED = "accreditation.requested"
    ACCREDITATION_WITHDRAWN = "accreditation.withdrawn"
    ACCREDITATION_APPROVED = "accreditation.approved"
    ACCREDITATION_REJECTED = "accreditation.rejected"
    ORGANIZATION_UPDATED = "organization.updated"
    ORGANIZATION_REVOKED = "organization.accreditation_revoked"
    REPRESENTATIVE_ASSIGNED = "representative.assigned"
    REPRESENTATIVE_ENDED = "representative.ended"
    RETENTION_CLEANUP = "retention.cleanup_run"
    SURVEY_CREATED = "survey.created"
    SURVEY_UPDATED = "survey.updated"
    SURVEY_DELETED = "survey.draft_deleted"
    SURVEY_COVER_SET = "survey.cover_set"
    SURVEY_COVER_REMOVED = "survey.cover_removed"
    SURVEY_QUESTION_CREATED = "survey.question_created"
    SURVEY_GENERATED = "survey.genes_generated"  # counts only, never the prompt
    SURVEY_QUESTION_UPDATED = "survey.question_updated"
    SURVEY_QUESTION_DELETED = "survey.question_deleted"
    SURVEY_QUESTIONS_REORDERED = "survey.questions_reordered"
    SURVEY_PUBLISHED = "survey.published"
    SURVEY_UNSCHEDULED = "survey.unscheduled"
    SURVEY_ACTIVATED = "survey.activated"
    SURVEY_CLOSED = "survey.closed"
    SURVEY_REMOVED = "survey.removed"
    # Phase 3. Accepted submissions, revisions and withdrawals are deliberately NOT
    # audited per person: recording who answered is what anonymity forbids.
    RESPONSE_REJECTED = "response.rejected"  # no actor, no IP; reason + source fingerprint
    TEXT_MODERATION_APPROVED = "text_moderation.approved"
    TEXT_MODERATION_REJECTED = "text_moderation.rejected"
    MAINTENANCE_FAILED = "maintenance.failed"


def email_fingerprint(email: str) -> str:
    """Keyed, truncated hash: lets investigators correlate events without storing emails."""
    digest = hmac.new(
        settings.SECRET_KEY.encode(), f"audit-email:{email}".encode(), hashlib.sha256
    ).hexdigest()
    return digest[:16]


def client_fingerprint(request) -> str:
    """Keyed, truncated hash of the client address (blank without a request). Lets
    administrators see repeated refused attempts from one source without storing the IP."""
    ip = _client_ip(getattr(request, "_request", request))
    if not ip:
        return ""
    digest = hmac.new(
        settings.SECRET_KEY.encode(), f"audit-client:{ip}".encode(), hashlib.sha256
    ).hexdigest()
    return digest[:16]


def _client_ip(request) -> str | None:
    if request is None:
        return None
    meta = getattr(request, "META", {})
    num_proxies = settings.REST_FRAMEWORK.get("NUM_PROXIES")
    forwarded = meta.get("HTTP_X_FORWARDED_FOR")
    if num_proxies and forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= num_proxies:
            return parts[-num_proxies]
    return meta.get("REMOTE_ADDR") or None


def record_event(
    action: str,
    *,
    actor=None,
    target=None,
    target_type: str = "",
    target_id: str = "",
    request=None,
    payload: dict | None = None,
) -> AuditEvent:
    if target is not None:
        target_type = target_type or target._meta.label_lower
        target_id = target_id or str(target.pk)
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    django_request = getattr(request, "_request", request)
    meta = getattr(django_request, "META", {}) if django_request is not None else {}
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        ip_address=_client_ip(django_request),
        user_agent=(meta.get("HTTP_USER_AGENT") or "")[:256],
        request_id=getattr(django_request, "request_id", "") or "",
        payload=payload or {},
    )
