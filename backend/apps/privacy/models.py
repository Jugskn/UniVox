from django.db import models
from django.utils import timezone


class AccountWithdrawal(models.Model):
    """Minimal record that a member withdrew. No email, name or account id is kept: only
    the keyed participation guard, so a re-registered account can be matched (D-012)."""

    participation_guard = models.CharField(max_length=64, db_index=True)
    withdrawn_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-withdrawn_at"]

    def __str__(self):
        return f"withdrawal {self.pk} at {self.withdrawn_at:%Y-%m-%d}"
