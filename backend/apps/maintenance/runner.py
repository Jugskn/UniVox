"""Scheduled maintenance runner (D-030). One entry point for the CLI commands and the
scheduled worker: it takes the task's advisory lock, runs it, and records the outcome in
``MaintenanceRun`` (counts only). A run that finds the lock taken is skipped, not queued,
and is not recorded (a second worker would otherwise log a row every minute)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from apps.audit.service import Actions, record_event

from .locks import advisory_lock
from .models import MaintenanceRun, MaintenanceTask, RunStatus

logger = logging.getLogger("univox.maintenance")


def _lifecycle(now: datetime, dry_run: bool) -> dict:
    from apps.surveys.services import due_survey_ids, run_due_transitions

    if dry_run:
        activate, close = due_survey_ids(now)
        return {"due_activations": len(activate), "due_closures": len(close)}
    return run_due_transitions(now)


def _retention(now: datetime, dry_run: bool, tasks, trigger: str) -> dict:
    from apps.privacy.cleanup import TASKS, report_only, run_retention

    removed = run_retention(tasks=tasks or TASKS, dry_run=dry_run, now=now, source=trigger)
    return {"removed": removed, "reported": report_only(now)}


def run_task(task: str, *, dry_run: bool, trigger: str, tasks=None, now=None) -> MaintenanceRun:
    now = now or timezone.now()
    with advisory_lock(f"maintenance:{task}") as acquired:
        if not acquired:
            logger.info("maintenance %s skipped: another run holds the lock", task)
            return MaintenanceRun(
                task=task, trigger=trigger, dry_run=dry_run, status=RunStatus.SKIPPED
            )
        run = MaintenanceRun.objects.create(task=task, trigger=trigger, dry_run=dry_run)
        try:
            if task == MaintenanceTask.LIFECYCLE:
                summary = _lifecycle(now, dry_run)
            else:
                summary = _retention(now, dry_run, tasks, trigger)
        except Exception as exc:
            logger.exception("maintenance %s failed", task)
            run.status = RunStatus.FAILED
            run.error_type = type(exc).__name__[:100]
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "error_type", "finished_at"])
            record_event(
                Actions.MAINTENANCE_FAILED,
                target=run,
                payload={"task": task, "error_type": run.error_type, "source": trigger},
            )
            return run
        run.status = RunStatus.SUCCEEDED
        run.summary = summary
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "summary", "finished_at"])
        logger.info("maintenance %s succeeded: %s", task, summary)
        return run


def retention_due(now=None) -> bool:
    """True when no real retention run succeeded within the configured interval."""
    now = now or timezone.now()
    interval = timedelta(seconds=settings.UNIVOX_MAINTENANCE["RETENTION_INTERVAL_SECONDS"])
    return not MaintenanceRun.objects.filter(
        task=MaintenanceTask.RETENTION,
        status=RunStatus.SUCCEEDED,
        dry_run=False,
        started_at__gt=now - interval,
    ).exists()
