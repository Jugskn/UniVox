from django.db import transaction
from django.dispatch import receiver

from apps.surveys.models import Survey
from apps.surveys.signals import survey_transitioned

from .notify import results_may_have_changed, survey_changed


@receiver(survey_transitioned, sender=Survey, dispatch_uid="realtime-survey-transitioned")
def push_lifecycle_change(sender, survey, previous, current, **kwargs):
    survey_id = survey.pk

    def send():
        survey_changed(survey_id)
        results_may_have_changed(survey_id)

    transaction.on_commit(send)
