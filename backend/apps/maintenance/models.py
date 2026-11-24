"""Operational log of scheduled maintenance (D-030). Counts and outcomes only: no personal
data, no survey content. Kept for the 12-month audit retention (D-013)."""

from django.db import models
from django.utils import timezone


class MaintenanceTask(models.TextChoices):
    LIFECYCLE = "lifecycle", "Survey lifecycle transitions"
    RETENTION = "retention", "Retention cleanup"


class RunStatus(models.TextChoices):
    RUNNING = "RUNNING", "Running"
    SUCCEEDED = "SUCCEEDED", "Succeeded"
    FAILED = "FAILED", "Failed"
    SKIPPED = "SKIPPED", "Skipped: another run held the lock"


class MaintenanceRun(models.Model):
    task = models.CharField(max_length=16, choices=MaintenanceTask.choices)
    trigger = models.CharField(max_length=16, default="cli")  # cli | scheduler
    dry_run = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=RunStatus.choices, default=RunStatus.RUNNING)
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    # Exception class name only; tracebacks go to the process log.
    error_type = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["task", "status", "started_at"])]

    def __str__(self):
        return f"{self.task} {self.status} at {self.started_at:%Y-%m-%d %H:%M}"
