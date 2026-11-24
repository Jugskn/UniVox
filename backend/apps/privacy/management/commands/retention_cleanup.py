"""Explicit, idempotent retention cleanup (D-013, D-026). Never runs automatically at startup.

    python manage.py retention_cleanup --dry-run
    python manage.py retention_cleanup --task raw-text-responses

Running it twice gives the same result: the second run finds nothing to remove. A dry run
only counts. An audit event is written when a real run removes something. It shares the
maintenance advisory lock with ``run_maintenance`` (D-030), so the two never overlap.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.maintenance.runner import run_task
from apps.privacy.cleanup import DEFERRED, TASKS, report_only


class Command(BaseCommand):
    help = "Apply the D-013 retention policy. Use --dry-run to preview."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count only; change nothing.")
        parser.add_argument(
            "--task", choices=(*TASKS, "all"), default="all", help="Run a single task."
        )

    def handle(self, *args, dry_run, task, **options):
        selected = TASKS if task == "all" else (task,)
        run = run_task("retention", dry_run=dry_run, trigger="cli", tasks=selected)
        if run.status == "SKIPPED":
            self.stdout.write("Another maintenance run holds the lock; nothing was done.")
            return
        mode = "DRY RUN (nothing changed)" if dry_run else "Removed"
        self.stdout.write(f"Retention cleanup — {mode}:")
        for name, count in run.summary.get("removed", {}).items():
            self.stdout.write(f"  {name}: {count}")
        if task == "all":
            self.stdout.write("Reported only (never deleted automatically):")
            for name, count in report_only(timezone.now()).items():
                self.stdout.write(f"  {name}: {count}")
            self.stdout.write("Not yet applicable:")
            for rule in DEFERRED:
                self.stdout.write(f"  {rule}")
