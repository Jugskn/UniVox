"""Apply due survey lifecycle transitions (scheduled activation and scheduled closure).

    python manage.py run_survey_lifecycle            # once
    python manage.py run_survey_lifecycle --dry-run  # count only
    python manage.py run_survey_lifecycle --loop 60  # development scheduler (Compose profile)

Idempotent: a second run finds nothing due. Safe to run concurrently (rows another runner
holds are skipped). Read endpoints also derive the effective state from the timestamps, so
a late run never shows an expired survey as open. Production scheduling: D-030 (Phase 7).
"""

import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.surveys.services import due_survey_ids, run_due_transitions


class Command(BaseCommand):
    help = "Activate scheduled surveys whose start passed and close those whose end passed."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Count only; change nothing.")
        parser.add_argument(
            "--loop",
            type=int,
            metavar="SECONDS",
            help="Repeat forever with this interval (development scheduler only).",
        )

    def handle(self, *args, dry_run, loop, **options):
        if loop is not None and loop < 5:
            loop = 5
        while True:
            self._once(dry_run)
            if loop is None:
                return
            time.sleep(loop)

    def _once(self, dry_run):
        now = timezone.now()
        if dry_run:
            activate, close = due_survey_ids(now)
            self.stdout.write(
                f"DRY RUN (nothing changed): due activations {len(activate)}, "
                f"due closures {len(close)}"
            )
            return
        summary = run_due_transitions(now)
        self.stdout.write(
            f"{now:%Y-%m-%d %H:%M:%S%z} activated {summary['activated']}, "
            f"closed {summary['closed']}"
        )
