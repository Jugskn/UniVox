"""Result visibility (D-010, D-025). Phase 2 builds the rules; Phase 3 calls them from the
aggregate endpoints and push channels before releasing anything.

Two independent dimensions, both required for an ordinary viewer:
- audience: EVERYONE, ELIGIBLE_MEMBERS or CREATORS_AND_ADMINS;
- timing: LIVE, AFTER_PARTICIPATION or AFTER_CLOSING.

Active creators of the owning organization and administrators always pass (creators see
aggregates, never identity-linked answers). Small-group suppression (D-029) is applied on
top of a positive decision in Phase 3; nothing here computes or fabricates counts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.utils import timezone

from .access import is_administrator, is_survey_manager
from .eligibility import evaluate_eligibility
from .models import ResultsAudience, ResultsTiming, SurveyStatus, TextResponseVisibility


@dataclass(frozen=True)
class ResultsDecision:
    visible: bool
    reason: str  # machine-readable; never includes counts

    def __bool__(self) -> bool:
        return self.visible


def results_access(
    user, survey, *, has_participated: bool = False, now: datetime | None = None
) -> ResultsDecision:
    state = survey.effective_status(now or timezone.now())
    if state in (SurveyStatus.DRAFT, SurveyStatus.SCHEDULED):
        return ResultsDecision(False, "not_open")
    if state == SurveyStatus.REMOVED:
        if is_administrator(user):
            return ResultsDecision(True, "administrator")
        return ResultsDecision(False, "removed")
    if is_administrator(user) or is_survey_manager(user, survey):
        return ResultsDecision(True, "organization_or_administrator")

    audience = survey.results_audience
    if audience == ResultsAudience.CREATORS_AND_ADMINS:
        return ResultsDecision(False, "audience_restricted")
    if audience == ResultsAudience.ELIGIBLE_MEMBERS:
        if user is None or not user.is_authenticated:
            return ResultsDecision(False, "authentication_required")
        if not evaluate_eligibility(user, survey).is_eligible:
            return ResultsDecision(False, "audience_restricted")

    timing = survey.results_timing
    if timing == ResultsTiming.AFTER_CLOSING and state != SurveyStatus.CLOSED:
        return ResultsDecision(False, "after_closing")
    if timing == ResultsTiming.AFTER_PARTICIPATION:
        authenticated = user is not None and user.is_authenticated
        if not (authenticated and has_participated):
            return ResultsDecision(False, "after_participation")
    return ResultsDecision(True, "allowed")


def may_release_text_response(survey, *, moderation_approved: bool) -> bool:
    """A free-text answer is public only if the survey allows it AND moderation approved it."""
    return (
        survey.text_response_visibility == TextResponseVisibility.PUBLIC_AFTER_MODERATION
        and moderation_approved
        and survey.status != SurveyStatus.REMOVED
    )
