"""Hooks into Phase 1 and Phase 2 events. Both run inside the sender's transaction."""

from django.dispatch import receiver

from apps.accounts.models import User
from apps.privacy.signals import account_withdrawn
from apps.surveys.models import Survey, SurveyStatus
from apps.surveys.signals import survey_transitioned

from .models import SnapshotReason
from .services import ensure_final_snapshot, handle_account_withdrawn


@receiver(survey_transitioned, sender=Survey, dispatch_uid="responses-freeze-snapshot")
def freeze_snapshot_on_close(sender, survey, previous, current, **kwargs):
    """D-027: aggregates are frozen when a survey stops accepting responses."""
    if previous == SurveyStatus.ACTIVE and current == SurveyStatus.CLOSED:
        ensure_final_snapshot(survey, SnapshotReason.CLOSED)
    elif previous == SurveyStatus.ACTIVE and current == SurveyStatus.REMOVED:
        ensure_final_snapshot(survey, SnapshotReason.REMOVED)


@receiver(account_withdrawn, sender=User, dispatch_uid="responses-account-withdrawn")
def withdraw_responses_with_account(sender, user, participation_guard, **kwargs):
    handle_account_withdrawn(user)
