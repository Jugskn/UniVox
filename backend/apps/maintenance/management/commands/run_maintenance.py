"""Scheduled maintenance (D-030): lifecycle transitions and retention.

    python manage.py run_maintenance                 # lifecycle now; retention if due
    python manage.py run_maintenance --dry-run       # count only
    python manage.py run_maintenance --task retention --force
    python manage.py run_maintenance --loop 60       # the scheduled worker

Suggested frequencies: lifecycle every minute (reads never depend on it, but closures,
snapshots and notifications happen when it runs); retention once a day
(``UNIVOX_MAINTENANCE_RETENTION_INTERVAL_SECONDS``). Cron-compatible: run it every minute
from cron, a platform scheduler or a CI schedule; overlapping runs skip on the advisory
lock. Recovery: a failed run is logged (``MaintenanceRun``, audit ``maintenance.failed``)
and the next run simply tries again, because every task is idempotent.
"""

import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from django.utils import timezone

from apps.maintenance.models import MaintenanceTask, RunStatus
from apps.maintenance.runner import retention_due, run_task


class Command(BaseCommand):
    help = "Run survey lifecycle transitions and, when due, retention cleanup."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count only; change nothing.")
        parser.add_argument("--task", choices=("lifecycle", "retention", "all"), default="all")
        parser.add_argument(
            "--force", action="store_true", help="Run retention even if it ran recently."
        )
        parser.add_argument(
            "--loop", type=int, metavar="SECONDS", help="Repeat forever with this interval."
        )

    def handle(self, *args, dry_run, task, force, loop, **options):
        if loop is not None:
            loop = max(loop, 5)
        while True:
            failed = self._once(
                dry_run=dry_run, task=task, force=force, trigger=("scheduler" if loop else "cli")
            )
            if loop is None:
                if failed:
                    raise CommandError("A maintenance task failed; see the log.")
                return
            close_old_connections()
            time.sleep(loop)

    def _once(self, *, dry_run, task, force, trigger) -> bool:
        failed = False
        stamp = f"{timezone.now():%Y-%m-%d %H:%M:%S%z}"
        if task in ("lifecycle", "all"):
            run = run_task(MaintenanceTask.LIFECYCLE, dry_run=dry_run, trigger=trigger)
            self.stdout.write(f"{stamp} lifecycle {run.status} {run.summary}")
            failed |= run.status == RunStatus.FAILED
        if task in ("retention", "all") and (force or dry_run or retention_due()):
            run = run_task(MaintenanceTask.RETENTION, dry_run=dry_run, trigger=trigger)
            self.stdout.write(f"{stamp} retention {run.status} {run.summary}")
            failed |= run.status == RunStatus.FAILED
        return failed
