"""Participation eligibility (D-006, D-025). Phase 3 calls ``evaluate_participation``
before it accepts a submission.

Eligibility reads only the administrator-managed membership record, through
``get_verified_attributes``; nothing the user typed into a profile is consulted. Messages
describe the survey's rules, never another member's data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from django.db.models import Exists, OuterRef, Q, TextChoices
from django.utils import timezone

from apps.memberships.eligibility import VerifiedAttributes, get_verified_attributes
from apps.memberships.models import MemberType

from .models import SurveyEligibleCollege, SurveyStatus


class EligibilityStatus(TextChoices):
    ELIGIBLE = "ELIGIBLE", "Eligible to participate"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED", "Sign in to check eligibility"
    MEMBERSHIP_REQUIRED = "MEMBERSHIP_REQUIRED", "An active university membership is required"
    INELIGIBLE = "INELIGIBLE", "Not eligible under this survey's rules"


@dataclass(frozen=True)
class Reason:
    code: str
    message: str

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class EligibilityResult:
    status: str
    reasons: tuple[Reason, ...] = field(default_factory=tuple)

    @property
    def is_eligible(self) -> bool:
        return self.status == EligibilityStatus.ELIGIBLE

    def as_dict(self) -> dict:
        return {"status": self.status, "reasons": [r.as_dict() for r in self.reasons]}


@dataclass(frozen=True)
class ParticipationResult:
    """Eligibility plus whether the survey accepts responses right now."""

    eligibility: EligibilityResult
    accepting_responses: bool
    state_reason: Reason | None

    @property
    def can_participate(self) -> bool:
        return self.eligibility.is_eligible and self.accepting_responses

    def as_dict(self) -> dict:
        return {
            "can_participate": self.can_participate,
            "accepting_responses": self.accepting_responses,
            "state_reason": self.state_reason.as_dict() if self.state_reason else None,
            **self.eligibility.as_dict(),
        }


def _college_codes(survey) -> list[str]:
    # Uses the prefetch cache when the caller prefetched college_rules__college.
    return sorted(rule.college.code for rule in survey.college_rules.all())


def rules_summary(survey) -> dict:
    """The survey's eligibility rules, safe to show to anyone who can see the survey."""
    colleges = sorted(
        ({"code": r.college.code, "name": r.college.name} for r in survey.college_rules.all()),
        key=lambda c: c["code"],
    )
    member_types = [
        kind
        for kind, allowed in (
            (MemberType.STUDENT, survey.open_to_students),
            (MemberType.FACULTY, survey.open_to_faculty),
        )
        if allowed
    ]
    return {
        "member_types": member_types,
        "colleges": colleges,
        "year_levels": sorted(survey.eligible_year_levels),
        "label": _label(survey, [c["code"] for c in colleges]),
    }


def _label(survey, college_codes: list[str]) -> str:
    if survey.open_to_students and survey.open_to_faculty:
        who = "Students and faculty"
    elif survey.open_to_students:
        who = "Students"
    else:
        who = "Faculty"
    parts = [who]
    if college_codes:
        parts.append("of " + ", ".join(college_codes))
    else:
        parts.append("of every college")
    if survey.eligible_year_levels:
        years = ", ".join(str(y) for y in sorted(survey.eligible_year_levels))
        parts.append(f"(student year levels {years})")
    return " ".join(parts)


def evaluate_attributes(attrs: VerifiedAttributes | None, survey) -> EligibilityResult:
    if attrs is None:
        return EligibilityResult(
            EligibilityStatus.MEMBERSHIP_REQUIRED,
            (
                Reason(
                    "membership_required",
                    "Participation requires an active university membership record.",
                ),
            ),
        )
    reasons: list[Reason] = []
    if attrs.member_type == MemberType.STUDENT and not survey.open_to_students:
        reasons.append(Reason("member_type", "This survey is open to faculty only."))
    if attrs.member_type == MemberType.FACULTY and not survey.open_to_faculty:
        reasons.append(Reason("member_type", "This survey is open to students only."))
    codes = _college_codes(survey)
    if codes and attrs.college_code not in codes:
        reasons.append(
            Reason("college", f"This survey is open to members of {', '.join(codes)} only.")
        )
    if (
        attrs.member_type == MemberType.STUDENT
        and survey.eligible_year_levels
        and attrs.year_level not in survey.eligible_year_levels
    ):
        years = ", ".join(str(y) for y in sorted(survey.eligible_year_levels))
        reasons.append(Reason("year_level", f"This survey is open to year levels {years} only."))
    if reasons:
        return EligibilityResult(EligibilityStatus.INELIGIBLE, tuple(reasons))
    return EligibilityResult(EligibilityStatus.ELIGIBLE)


def evaluate_eligibility(user, survey, *, attrs: VerifiedAttributes | None = None):
    """Eligibility of ``user`` for ``survey``. Pass ``attrs`` to reuse a lookup in lists."""
    if user is None or not user.is_authenticated:
        return EligibilityResult(
            EligibilityStatus.AUTHENTICATION_REQUIRED,
            (Reason("authentication_required", "Sign in to check whether you can take part."),),
        )
    if attrs is None:
        attrs = get_verified_attributes(user)
    return evaluate_attributes(attrs, survey)


_STATE_REASONS = {
    SurveyStatus.DRAFT: Reason("not_published", "This survey has not been published."),
    SurveyStatus.SCHEDULED: Reason("not_open_yet", "This survey has not opened yet."),
    SurveyStatus.CLOSED: Reason("closed", "This survey is closed."),
    SurveyStatus.REMOVED: Reason("removed", "This survey was removed by an administrator."),
}


def evaluate_participation(
    user, survey, *, now: datetime | None = None, attrs: VerifiedAttributes | None = None
) -> ParticipationResult:
    """Can ``user`` submit to ``survey`` now? Phase 3 adds the one-submission guard."""
    state = survey.effective_status(now or timezone.now())
    return ParticipationResult(
        eligibility=evaluate_eligibility(user, survey, attrs=attrs),
        accepting_responses=state == SurveyStatus.ACTIVE,
        state_reason=_STATE_REASONS.get(state),
    )


def eligible_q(attrs: VerifiedAttributes | None) -> Q:
    """A queryset filter matching the surveys ``attrs`` is eligible for."""
    if attrs is None:
        return Q(pk__in=[])
    if attrs.member_type == MemberType.STUDENT:
        q = Q(open_to_students=True) & (
            Q(eligible_year_levels=[]) | Q(eligible_year_levels__contains=[attrs.year_level])
        )
    else:
        q = Q(open_to_faculty=True)
    any_rule = SurveyEligibleCollege.objects.filter(survey=OuterRef("pk"))
    matching = any_rule.filter(college__code=attrs.college_code)
    return q & (~Exists(any_rule) | Exists(matching))
