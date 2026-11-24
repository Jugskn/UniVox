"""Text moderation (M3.10, D-026). Administrators review text answers of surveys that chose
``PUBLIC_AFTER_MODERATION``. Approval publishes the moderator's de-identified version,
never the raw text. Approval is refused while the deterministic screener still finds a
direct identifier in that version; softer findings must be explicitly acknowledged, and
the moderator must always confirm the text is de-identified. Nothing here claims the text
is anonymous: the screener is an aid, the decision is human.

The moderation item keeps no moderator identity; the audit event holds the actor and any
note for the 12-month audit retention (as for removal records, D-028).
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.audit.service import Actions, record_event
from apps.common.exceptions import BusinessRuleError, ConflictError
from apps.surveys.models import SurveyStatus, TextResponseVisibility

from . import screening
from .models import ModerationStatus, TextModerationItem


class ModerationConflict(ConflictError):
    default_code = "moderation_conflict"


def _locked(item_id) -> TextModerationItem:
    return (
        TextModerationItem.objects.select_for_update(of=("self",))
        .select_related("survey", "text_answer")
        .get(pk=item_id)
    )


def approve(
    *,
    actor,
    item_id,
    public_text: str,
    acknowledge_findings: bool,
    note: str = "",
    http_request=None,
) -> TextModerationItem:
    with transaction.atomic():
        item = _locked(item_id)
        if item.status != ModerationStatus.PENDING or item.text_answer is None:
            raise ModerationConflict("Only pending items with their text can be approved.")
        survey = item.survey
        if (
            survey.text_response_visibility != TextResponseVisibility.PUBLIC_AFTER_MODERATION
            or survey.status == SurveyStatus.REMOVED
        ):
            raise ModerationConflict("This survey does not allow public text.")
        text = (public_text or "").strip()
        if not text:
            raise BusinessRuleError("Provide the de-identified public text.")
        if len(text) > len(item.text_answer.body) + 200:
            raise BusinessRuleError("The public text must be an edited version of the answer.")
        if screening.has_high_risk(text):
            raise BusinessRuleError(
                "The public text still contains a direct identifier (email, phone, ID number, "
                "link or handle). Remove it, or reject the item.",
                code="identifier_remains",
                error_details={"findings": [f.as_dict() for f in screening.screen(text)]},
            )
        if screening.needs_acknowledgement(text) and not acknowledge_findings:
            raise BusinessRuleError(
                "Possible identifying details remain. Edit them out, or confirm with "
                "acknowledge_findings that they do not identify anyone.",
                code="findings_not_acknowledged",
                error_details={"findings": [f.as_dict() for f in screening.screen(text)]},
            )
        item.status = ModerationStatus.APPROVED
        item.public_text = text
        item.decided_at = timezone.now()
        item.save(update_fields=["status", "public_text", "decided_at"])
        record_event(
            Actions.TEXT_MODERATION_APPROVED,
            actor=actor,
            target=item,
            request=http_request,
            payload={
                "survey": str(survey.pk),
                "edited": text != item.text_answer.body,
                "findings_acknowledged": bool(acknowledge_findings),
                "note": note[:500],
            },
        )
        _notify(survey.pk)
    return item


def reject(*, actor, item_id, reason: str, note: str = "", http_request=None):
    with transaction.atomic():
        item = _locked(item_id)
        if item.status != ModerationStatus.PENDING:
            raise ModerationConflict("Only pending items can be rejected.")
        item.status = ModerationStatus.REJECTED
        item.rejection_reason = reason
        item.decided_at = timezone.now()
        item.save(update_fields=["status", "rejection_reason", "decided_at"])
        record_event(
            Actions.TEXT_MODERATION_REJECTED,
            actor=actor,
            target=item,
            request=http_request,
            payload={"survey": str(item.survey_id), "reason": reason, "note": note[:500]},
        )
    return item


def _notify(survey_id) -> None:
    from apps.realtime.notify import results_may_have_changed

    transaction.on_commit(lambda: results_may_have_changed(survey_id))
