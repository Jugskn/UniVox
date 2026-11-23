"""Append-only audit log.

Rows are immutable: the model refuses updates and deletes, the queryset refuses bulk
update/delete, and a PostgreSQL trigger rejects UPDATE (see migration 0002). The only
deletion path is the retention command, via ``AuditEvent.objects.purge_before``.
"""

from django.conf import settings
from django.db import models


class AuditImmutableError(Exception):
    pass


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AuditImmutableError("Audit events are append-only.")

    def delete(self):
        raise AuditImmutableError("Audit events cannot be deleted through the ORM.")

    def purge_before(self, cutoff) -> int:
        """Retention-only deletion (D-013). Returns the number of rows removed."""
        doomed = AuditEvent.objects.filter(occurred_at__lt=cutoff)
        return doomed._raw_delete(doomed.db)


class AuditEvent(models.Model):
    occurred_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # No database FK constraint: events must outlive the accounts they mention and must
    # never be rewritten (an ON DELETE SET NULL would be an UPDATE).
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="+",
    )
    action = models.CharField(max_length=64, db_index=True)
    target_type = models.CharField(max_length=64, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=256, blank=True, default="")
    request_id = models.CharField(max_length=64, blank=True, default="")
    # Minimal-PII payload: identifiers, counts, reasons. Never passwords, OTPs or emails.
    payload = models.JSONField(default=dict, blank=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [models.Index(fields=["target_type", "target_id"])]

    def __str__(self):
        return f"{self.occurred_at:%Y-%m-%d %H:%M:%S} {self.action}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AuditImmutableError("Audit events are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditImmutableError("Audit events cannot be deleted.")
