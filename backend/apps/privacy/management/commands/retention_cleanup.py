"""Explicit, idempotent retention cleanup (D-013). Never runs automatically.

    python manage.py retention_cleanup --dry-run
    python manage.py retention_cleanup --task expired-otps

Running it twice gives the same result: the second run finds nothing to remove. A dry run
only counts. An audit event is written when a real run removes something.
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import EmailOTP, User
from apps.audit.models import AuditEvent
from apps.audit.service import Actions, record_event
from apps.privacy.retention import RetentionPolicy

TASKS = ("unverified-accounts", "expired-otps", "audit-events", "inactive-drafts")
# Survey-dependent rules from D-013 whose data arrives in Phase 3.
DEFERRED = (
    "participation records (30 days after close)",
    "raw text responses (30 days after close)",
    "reporter identity links (90 days after resolution)",
    "closed survey archive and removal records (4 years; needs Phase 3 response data)",
)


class Command(BaseCommand):
    help = "Apply the D-013 retention policy. Use --dry-run to preview."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count only; change nothing.")
        parser.add_argument(
            "--task", choices=(*TASKS, "all"), default="all", help="Run a single task."
        )

    def handle(self, *args, dry_run, task, **options):
        policy = RetentionPolicy.current()
        now = timezone.now()
        selected = TASKS if task == "all" else (task,)
        summary: dict[str, int] = {}

        with transaction.atomic():
            if "unverified-accounts" in selected:
                summary["unverified-accounts"] = self._unverified(
                    now - policy.unverified_accounts, dry_run
                )
            if "expired-otps" in selected:
                summary["expired-otps"] = self._otps(now - policy.expired_otps, dry_run)
            if "audit-events" in selected:
                summary["audit-events"] = self._audit(now - policy.audit_events, dry_run)
            if "inactive-drafts" in selected:
                summary["inactive-drafts"] = self._drafts(now - policy.inactive_drafts, dry_run)
            if not dry_run and any(summary.values()):
                record_event(
                    Actions.RETENTION_CLEANUP, payload={"removed": summary, "source": "cli"}
                )

        mode = "DRY RUN (nothing changed)" if dry_run else "Removed"
        self.stdout.write(f"Retention cleanup — {mode}:")
        for name, count in summary.items():
            self.stdout.write(f"  {name}: {count}")
        if task == "all":
            self.stdout.write("Not yet applicable (no response data until Phase 3):")
            for rule in DEFERRED:
                self.stdout.write(f"  {rule}")

    def _unverified(self, cutoff, dry_run) -> int:
        stale = User.objects.filter(
            email_verified_at__isnull=True, withdrawn_at__isnull=True, date_joined__lt=cutoff
        )
        count = stale.count()
        if not dry_run and count:
            emails = list(stale.values_list("email", flat=True))
            EmailOTP.objects.filter(email__in=emails).delete()
            stale.delete()
        return count

    def _otps(self, cutoff, dry_run) -> int:
        stale = EmailOTP.objects.filter(expires_at__lt=cutoff).filter(
            Q(ticket_expires_at__isnull=True) | Q(ticket_expires_at__lt=cutoff)
        )
        count = stale.count()
        if not dry_run and count:
            stale.delete()
        return count

    def _audit(self, cutoff, dry_run) -> int:
        if dry_run:
            return AuditEvent.objects.filter(occurred_at__lt=cutoff).count()
        return AuditEvent.objects.purge_before(cutoff)

    def _drafts(self, cutoff, dry_run) -> int:
        """Drafts untouched for the D-013 period. Never published, so nothing else refers
        to them; their cover files are deleted after the transaction commits."""
        from apps.surveys.covers import delete_cover
        from apps.surveys.models import Survey, SurveyStatus

        stale = Survey.objects.filter(status=SurveyStatus.DRAFT, updated_at__lt=cutoff)
        count = stale.count()
        if not dry_run and count:
            names = [n for n in stale.values_list("cover_image", flat=True) if n]
            stale.delete()
            transaction.on_commit(lambda: [delete_cover(n) for n in names])
        return count
