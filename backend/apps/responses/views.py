"""Phase 3 endpoints: participation, own response, results, text, oversight, moderation."""

from __future__ import annotations

from datetime import timedelta

import django_filters
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.throttles import UserScopedThrottle
from apps.audit.models import AuditEvent
from apps.audit.service import Actions
from apps.common.exceptions import error_body
from apps.common.permissions import HasActiveMembership, IsAdministrator, IsVerifiedUser
from apps.common.resilient_cache import throttle_cache
from apps.maintenance.models import MaintenanceRun
from apps.surveys.access import IsActiveCreator, can_discover, is_survey_manager
from apps.surveys.eligibility import evaluate_participation
from apps.surveys.models import PUBLISHED_STATUSES, Question, Survey, SurveyStatus

from . import keys, moderation, services
from .aggregation import band
from .models import (
    AggregateSnapshot,
    ModerationStatus,
    Submission,
    SubmissionStatus,
    SurveyDataRetention,
    TextModerationItem,
)
from .results import private_text, public_text, results_for
from .serializers import (
    AdminParticipationSerializer,
    ApproveSerializer,
    AttemptSummarySerializer,
    MaintenanceRunSerializer,
    ModerationItemSerializer,
    OwnSubmissionSerializer,
    ParticipationSerializer,
    RejectSerializer,
    ResultsSerializer,
    SubmissionInputSerializer,
    TextExcerptSerializer,
    WithdrawInputSerializer,
    WithdrawResultSerializer,
)

PARTICIPANT_TAGS = ["responses"]
RESULTS_TAGS = ["results"]
CREATOR_TAGS = ["creator: results"]
ADMIN_TAGS = ["admin: responses"]

_QUESTION_PARAM = OpenApiParameter(
    "question", str, required=True, description="Id of a SHORT_TEXT or LONG_TEXT question."
)


class ResponsesIPThrottle(ScopedRateThrottle):
    scope_attr = "throttle_ip_scope"
    cache = throttle_cache

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ResponsesUserThrottle(UserScopedThrottle):
    scope_attr = "throttle_user_scope"


class _WriteThrottled:
    """Unsafe methods are throttled per account and per IP; reads are not."""

    throttle_user_scope = "responses_user"
    throttle_ip_scope = "responses_ip"

    def get_throttles(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return []
        return [ResponsesUserThrottle(), ResponsesIPThrottle()]


def _no_store(response):
    """Results change (and can become withheld) at any moment, and depend on who asks:
    never let a browser or proxy keep a copy."""
    response["Cache-Control"] = "no-store, private"
    response["Vary"] = "Cookie"
    return response


def _results_not_available(decision) -> Response:
    return _no_store(
        Response(
            error_body(
                "results_not_available",
                "Results are not available to you yet.",
                {"reason": decision.reason},
            ),
            status=status.HTTP_403_FORBIDDEN,
        )
    )


def _text_question(survey, request) -> Question:
    raw = request.query_params.get("question")
    question = None
    if raw:
        try:
            question = survey.questions.filter(pk=raw).first()
        except (ValueError, DjangoValidationError):
            question = None
    if question is None:
        raise ValidationError({"question": ["Give the id of a text question of this survey."]})
    if question.question_type not in ("SHORT_TEXT", "LONG_TEXT"):
        raise ValidationError({"question": ["This is not a text question."]})
    return question


def _participation_payload(user, survey) -> dict:
    submission = services.own_submission(survey, user)
    state = services.participation_state(user, survey)
    check = evaluate_participation(user, survey)
    linked = submission is not None and submission.status == SubmissionStatus.SUBMITTED
    return {
        "survey": str(survey.pk),
        "status": state,
        "submitted_at": submission.submitted_at if submission else None,
        "revised_at": submission.revised_at if submission else None,
        "revision_count": submission.revision_count if submission else 0,
        "can_submit": state == services.ParticipationStatus.NOT_PARTICIPATED
        and check.can_participate,
        "can_revise": linked and survey.allow_response_revision and check.can_participate,
        "can_withdraw": linked,
        "allow_response_revision": survey.allow_response_revision,
        "eligibility": check.as_dict(),
    }


# --- Participant ---------------------------------------------------------------------------


class ParticipationView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(responses=ParticipationSerializer, tags=PARTICIPANT_TAGS)
    def get(self, request, survey_id):
        """Your participation in this survey and what you can do next."""
        survey = services.visible_for_participation(request.user, survey_id)
        return Response(_participation_payload(request.user, survey))


class ResponseView(_WriteThrottled, APIView):
    """Your response to a survey: submit (POST), view (GET), revise (PUT)."""

    def get_permissions(self):
        if self.request.method in ("POST", "PUT"):
            return [HasActiveMembership()]
        return [IsVerifiedUser()]

    @extend_schema(
        responses={
            200: OwnSubmissionSerializer,
            404: OpenApiResponse(description="No active response"),
        },
        tags=PARTICIPANT_TAGS,
    )
    def get(self, request, survey_id):
        """Your own current answers (only while they are linked to your account)."""
        survey = services.visible_for_participation(request.user, survey_id)
        submission = services.own_submission(survey, request.user)
        if submission is None or submission.status != SubmissionStatus.SUBMITTED:
            raise services.NoSubmission()
        return Response(self._own(survey, submission))

    @extend_schema(
        request=SubmissionInputSerializer,
        parameters=[
            OpenApiParameter(
                "Idempotency-Key",
                str,
                OpenApiParameter.HEADER,
                required=False,
                description="8-128 characters [A-Za-z0-9_-]. A retry with the same key after "
                "a success returns 200 with the original response instead of 409.",
            )
        ],
        responses={201: ParticipationSerializer, 200: ParticipationSerializer},
        tags=PARTICIPANT_TAGS,
    )
    def post(self, request, survey_id):
        """Submit your answers. One response per member per survey (409 already_submitted)."""
        key = request.headers.get("Idempotency-Key", "")
        if key and not keys.IDEMPOTENCY_KEY_RE.match(key):
            raise ValidationError({"Idempotency-Key": ["8-128 characters of [A-Za-z0-9_-]."]})
        outcome = services.submit(
            user=request.user,
            survey_id=survey_id,
            payload=request.data,
            idempotency_key=key,
            http_request=request,
        )
        survey = outcome.submission.survey
        code = status.HTTP_201_CREATED if outcome.created else status.HTTP_200_OK
        return Response(_participation_payload(request.user, survey), status=code)

    @extend_schema(
        request=SubmissionInputSerializer, responses=ParticipationSerializer, tags=PARTICIPANT_TAGS
    )
    def put(self, request, survey_id):
        """Replace your whole response, if the survey allows revisions and is still open."""
        submission = services.revise(
            user=request.user, survey_id=survey_id, payload=request.data, http_request=request
        )
        return Response(_participation_payload(request.user, submission.survey))

    @staticmethod
    def _own(survey, submission) -> dict:
        return {
            "survey": str(survey.pk),
            "status": submission.status,
            "submitted_at": submission.submitted_at,
            "revised_at": submission.revised_at,
            "revision_count": submission.revision_count,
            "answers": services.own_answers(submission),
        }


class WithdrawView(_WriteThrottled, APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        request=WithdrawInputSerializer, responses=WithdrawResultSerializer, tags=PARTICIPANT_TAGS
    )
    def post(self, request, survey_id):
        """Withdraw your response. Final: you cannot answer this survey again. While the
        survey is open your answers stop counting; after it closed, released results stay
        as they were and your answers are deleted and unlinked (D-027)."""
        body = WithdrawInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        state = services.withdraw(user=request.user, survey_id=survey_id, http_request=request)
        return Response({"survey": str(survey_id), "status": state})


# --- Results ---------------------------------------------------------------------------------


def _published_survey(user, survey_id) -> Survey:
    survey = Survey.objects.filter(pk=survey_id, status__in=PUBLISHED_STATUSES).first()
    if survey is None:
        raise NotFound()
    if can_discover(user, survey) or services.can_oversee(user, survey):
        return survey
    if user.is_authenticated and services.participation_state(user, survey) != (
        services.ParticipationStatus.NOT_PARTICIPATED
    ):
        return survey
    raise NotFound()


class ResultsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses={
            200: ResultsSerializer,
            403: OpenApiResponse(description="results_not_available"),
        },
        tags=RESULTS_TAGS,
    )
    def get(self, request, survey_id):
        """Aggregated results, if the survey's timing and audience allow you to see them.
        Withheld below five respondents (D-029). No filters or breakdowns exist."""
        survey = _published_survey(request.user, survey_id)
        view = results_for(request.user, survey)
        if not view.decision.visible:
            return _results_not_available(view.decision)
        return _no_store(Response(view.document))


class _TextList(GenericAPIView):
    serializer_class = TextExcerptSerializer
    filter_backends: list = []

    def _page(self, rows, attribute, *, redact=False):
        from .screening import redact as redact_text

        page = self.paginate_queryset(rows)
        items = []
        for row in page:
            text = getattr(row, attribute)
            if redact:
                text, codes = redact_text(text)
                items.append({"text": text, "redacted": codes})
            else:
                items.append({"text": text})
        return _no_store(self.get_paginated_response(items))


class PublicTextView(_TextList):
    permission_classes = [AllowAny]

    @extend_schema(parameters=[_QUESTION_PARAM], tags=RESULTS_TAGS)
    def get(self, request, survey_id):
        """Moderated, de-identified public text for one question (surveys that publish
        text only), with the same access rules as the results."""
        survey = _published_survey(request.user, survey_id)
        decision, items = public_text(request.user, survey, _text_question(survey, request))
        if items is None:
            return _results_not_available(decision)
        return self._page(items, "public_text")


# --- Creator oversight ------------------------------------------------------------------------


def _creator_survey(request, survey_id) -> Survey:
    survey = Survey.objects.filter(pk=survey_id).first()
    if survey is None or not is_survey_manager(request.user, survey):
        raise NotFound()
    return survey


class CreatorResultsView(APIView):
    permission_classes = [IsActiveCreator]

    @extend_schema(responses=ResultsSerializer, tags=CREATOR_TAGS)
    def get(self, request, survey_id):
        """Aggregates of your organization's survey whatever its public release timing
        (D-033), still withheld below five respondents (D-029). No identities."""
        survey = _creator_survey(request, survey_id)
        view = results_for(request.user, survey, oversight_only=True)
        if not view.decision.visible:
            return _results_not_available(view.decision)
        return _no_store(Response(view.document))


class CreatorTextView(_TextList):
    permission_classes = [IsActiveCreator]

    @extend_schema(parameters=[_QUESTION_PARAM], tags=CREATOR_TAGS)
    def get(self, request, survey_id):
        """Text answers to one question. PRIVATE surveys: the raw answers, unlinked from
        each other and from respondents, in random order, past the threshold. Surveys that
        publish text: only the moderated public versions."""
        survey = _creator_survey(request, survey_id)
        question = _text_question(survey, request)
        decision, rows = private_text(request.user, survey, question)
        if rows is not None:
            return self._page(rows, "body", redact=True)
        if decision.reason == "text_is_moderated_public":
            decision, items = public_text(request.user, survey, question)
            if items is not None:
                return self._page(items, "public_text")
        return _results_not_available(decision)


# --- Administration ---------------------------------------------------------------------------


def _admin_survey(survey_id) -> Survey:
    survey = Survey.objects.filter(pk=survey_id).first()
    if survey is None:
        raise NotFound()
    return survey


class AdminResultsView(APIView):
    permission_classes = [IsAdministrator]

    @extend_schema(responses=ResultsSerializer, tags=ADMIN_TAGS)
    def get(self, request, survey_id):
        """Oversight aggregates of any opened survey, removed ones included (D-033)."""
        survey = _admin_survey(survey_id)
        view = results_for(request.user, survey, oversight_only=True)
        if not view.decision.visible:
            return _results_not_available(view.decision)
        return _no_store(Response(view.document))


def participation_overview(survey) -> dict:
    submissions = Submission.objects.filter(survey=survey)
    counts = dict(submissions.values_list("status").annotate(n=Count("id")))
    revised = submissions.filter(status=SubmissionStatus.SUBMITTED, revision_count__gt=0).count()
    snapshot = AggregateSnapshot.objects.filter(survey=survey).first()
    retention = SurveyDataRetention.objects.filter(survey=survey).first()
    moderation_counts = dict(
        TextModerationItem.objects.filter(survey=survey)
        .values_list("status")
        .annotate(n=Count("id"))
    )
    return {
        "survey": str(survey.pk),
        "status": survey.effective_status(),
        "respondents": band(counts.get(SubmissionStatus.SUBMITTED, 0)),
        "withdrawn": band(counts.get(SubmissionStatus.WITHDRAWN, 0)),
        "revised": band(revised),
        "snapshot": {
            "computed_at": snapshot.computed_at,
            "reason": snapshot.reason,
            "respondents": band(snapshot.respondent_count),
        }
        if snapshot
        else None,
        "retention": {
            "raw_text_deleted_at": getattr(retention, "raw_text_deleted_at", None),
            "participation_records_deleted_at": getattr(
                retention, "participation_records_deleted_at", None
            ),
        },
        "moderation": {s: moderation_counts.get(s, 0) for s in ModerationStatus.values},
    }


class AdminParticipationView(APIView):
    permission_classes = [IsAdministrator]

    @extend_schema(responses=AdminParticipationSerializer, tags=ADMIN_TAGS)
    def get(self, request, survey_id):
        """Privacy-safe participation statistics: counts below five are withheld."""
        return Response(participation_overview(_admin_survey(survey_id)))


class AdminParticipationStatsView(GenericAPIView):
    """Activity across published surveys, newest first, with withheld small counts."""

    permission_classes = [IsAdministrator]
    serializer_class = AdminParticipationSerializer
    filter_backends: list = []

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, required=False, description="Stored survey state.")
        ],
        tags=ADMIN_TAGS,
    )
    def get(self, request):
        surveys = Survey.objects.filter(
            status__in=[*PUBLISHED_STATUSES, SurveyStatus.REMOVED]
        ).order_by("-published_at", "id")
        wanted = request.query_params.get("status")
        if wanted:
            surveys = surveys.filter(status=wanted)
        page = self.paginate_queryset(surveys)
        rows = [{**participation_overview(s), "title": s.title} for s in page]
        return self.get_paginated_response(rows)


class ModerationFilter(django_filters.FilterSet):
    class Meta:
        model = TextModerationItem
        fields = ["status", "survey", "question"]


class AdminTextModerationViewSet(viewsets.ReadOnlyModelViewSet):
    """Moderation queue for text answers of surveys that publish text (D-026). Oldest first."""

    permission_classes = [IsAdministrator]
    serializer_class = ModerationItemSerializer
    filterset_class = ModerationFilter
    ordering_fields = ["created_on", "decided_at"]
    ordering = ["created_on", "id"]

    def get_queryset(self):
        return TextModerationItem.objects.select_related("survey", "question", "text_answer")

    @extend_schema(request=ApproveSerializer, responses=ModerationItemSerializer, tags=ADMIN_TAGS)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Publish your de-identified version of a pending answer."""
        body = ApproveSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = moderation.approve(
            actor=request.user,
            item_id=self.get_object().pk,
            public_text=body.validated_data["public_text"],
            acknowledge_findings=body.validated_data["acknowledge_findings"],
            note=body.validated_data["note"],
            http_request=request,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=item.pk)).data)

    @extend_schema(request=RejectSerializer, responses=ModerationItemSerializer, tags=ADMIN_TAGS)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """Reject a pending answer: it is never published."""
        body = RejectSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = moderation.reject(
            actor=request.user,
            item_id=self.get_object().pk,
            reason=body.validated_data["reason"],
            note=body.validated_data["note"],
            http_request=request,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=item.pk)).data)


class AdminMaintenanceRunViewSet(viewsets.ReadOnlyModelViewSet):
    """Outcomes of scheduled maintenance (D-030): counts only."""

    queryset = MaintenanceRun.objects.all()
    serializer_class = MaintenanceRunSerializer
    permission_classes = [IsAdministrator]
    filterset_fields = ["task", "status", "dry_run", "trigger"]
    ordering_fields = ["started_at"]
    ordering = ["-started_at", "-id"]


class AdminSubmissionAttemptsView(APIView):
    permission_classes = [IsAdministrator]

    @extend_schema(
        parameters=[
            OpenApiParameter("days", int, required=False, description="Look-back, 1-90 (7)."),
            OpenApiParameter("survey", str, required=False),
        ],
        responses=AttemptSummarySerializer,
        tags=ADMIN_TAGS,
    )
    def get(self, request):
        """Refused submission attempts by reason and by source fingerprint. Holds no
        account, IP address or answer: only survey ids, reason codes and keyed client
        fingerprints, to spot automated or repeated abuse."""
        try:
            days = min(max(int(request.query_params.get("days", 7)), 1), 90)
        except ValueError as exc:
            raise ValidationError({"days": ["A whole number from 1 to 90."]}) from exc
        since = timezone.now() - timedelta(days=days)
        events = AuditEvent.objects.filter(action=Actions.RESPONSE_REJECTED, occurred_at__gte=since)
        survey = request.query_params.get("survey")
        if survey:
            events = events.filter(target_id=survey)
        by_reason = [
            {"survey": row["target_id"], "reason": row["payload__reason"], "count": row["n"]}
            for row in events.values("target_id", "payload__reason")
            .annotate(n=Count("id"))
            .order_by("-n")[:200]
        ]
        top_sources = [
            {"source": row["payload__source"], "count": row["n"]}
            for row in events.exclude(payload__source="")
            .values("payload__source")
            .annotate(n=Count("id"))
            .order_by("-n")[:20]
        ]
        return Response({"since": since, "by_reason": by_reason, "top_sources": top_sources})
