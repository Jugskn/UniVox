"""Retention tasks (D-013, D-026, D-034) as plain functions, shared by the
``retention_cleanup`` command and the ``run_maintenance`` scheduler (D-030).

Every task is idempotent and counts only when ``dry_run`` is set. Nothing runs at startup.
"""

from __future__ import annotations

from datetime import datetime

from django.db import transaction
from django.db.models import Q

from apps.accounts.models import EmailOTP, User
from apps.audit.models import AuditEvent
from apps.audit.service import Actions, record_event

from .retention import RetentionPolicy

TASKS = (
    "unverified-accounts",
    "expired-otps",
    "audit-events",
    "inactive-drafts",
    "raw-text-responses",
    "participation-records",
    "results-entitlements",
    "maintenance-runs",
)
# D-013 rules that cannot run yet, listed by a full run.
DEFERRED = (
    "reporter identity links (90 days after resolution): no participant reports exist yet",
    "closed-survey archive (4 years): expired surveys are counted below, never deleted, "
    "until a deletion procedure is approved",
    "revocation-cancelled drafts (D-034): kept until a specific retention policy is approved",
)


def _unverified(cutoff, dry_run) -> int:
    stale = User.objects.filter(
        email_verified_at__isnull=True, withdrawn_at__isnull=True, date_joined__lt=cutoff
    )
    count = stale.count()
    if not dry_run and count:
        emails = list(stale.values_list("email", flat=True))
        EmailOTP.objects.filter(email__in=emails).delete()
        stale.delete()
    return count


def _otps(cutoff, dry_run) -> int:
    stale = EmailOTP.objects.filter(expires_at__lt=cutoff).filter(
        Q(ticket_expires_at__isnull=True) | Q(ticket_expires_at__lt=cutoff)
    )
    count = stale.count()
    if not dry_run and count:
        stale.delete()
    return count


def _audit(cutoff, dry_run) -> int:
    if dry_run:
        return AuditEvent.objects.filter(occurred_at__lt=cutoff).count()
    return AuditEvent.objects.purge_before(cutoff)


def _drafts(cutoff, dry_run) -> int:
    """Drafts untouched for the D-013 period. Never published, so nothing else refers to
    them; their cover files are deleted after the transaction commits. Drafts cancelled by
    an accreditation revocation are exempt (D-034)."""
    from apps.surveys.covers import delete_cover
    from apps.surveys.models import Survey, SurveyStatus

    stale = Survey.objects.filter(
        status=SurveyStatus.DRAFT, updated_at__lt=cutoff, revocation_cancelled_at__isnull=True
    )
    count = stale.count()
    if not dry_run and count:
        names = [n for n in stale.values_list("cover_image", flat=True) if n]
        stale.delete()
        transaction.on_commit(lambda: [delete_cover(n) for n in names])
    return count


def _maintenance_runs(cutoff, dry_run) -> int:
    from apps.maintenance.models import MaintenanceRun

    stale = MaintenanceRun.objects.filter(started_at__lt=cutoff)
    count = stale.count()
    if not dry_run and count:
        stale.delete()
    return count


def run_retention(*, tasks=TASKS, dry_run: bool, now: datetime, source: str = "cli") -> dict:
    """Run the selected tasks. Returns ``{task: count}``; audited when rows were removed."""
    from apps.responses import retention as responses

    policy = RetentionPolicy.current()
    summary: dict[str, int] = {}
    with transaction.atomic():
        if "unverified-accounts" in tasks:
            summary["unverified-accounts"] = _unverified(now - policy.unverified_accounts, dry_run)
        if "expired-otps" in tasks:
            summary["expired-otps"] = _otps(now - policy.expired_otps, dry_run)
        if "audit-events" in tasks:
            summary["audit-events"] = _audit(now - policy.audit_events, dry_run)
        if "inactive-drafts" in tasks:
            summary["inactive-drafts"] = _drafts(now - policy.inactive_drafts, dry_run)
    # Response tasks commit one survey at a time (each under its row lock).
    if "raw-text-responses" in tasks:
        summary["raw-text-responses"] = responses.raw_text(now, dry_run=dry_run)
    if "participation-records" in tasks:
        summary["participation-records"] = responses.participation_records(now, dry_run=dry_run)
    if "results-entitlements" in tasks:
        summary["results-entitlements"] = responses.results_entitlements(now, dry_run=dry_run)
    if "maintenance-runs" in tasks:
        summary["maintenance-runs"] = _maintenance_runs(now - policy.audit_events, dry_run)
    if not dry_run and any(summary.values()):
        record_event(Actions.RETENTION_CLEANUP, payload={"removed": summary, "source": source})
    return summary


def report_only(now: datetime) -> dict:
    from apps.responses import retention as responses
    from apps.surveys.models import Survey, SurveyStatus

    return {
        "archive-expired-surveys": responses.archive_expired(now),
        "revocation-cancelled-drafts-kept": Survey.objects.filter(
            status=SurveyStatus.DRAFT, revocation_cancelled_at__isnull=False
        ).count(),
    }
