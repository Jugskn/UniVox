import django_filters
from django.db.models import Count, Prefetch
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.throttles import UserScopedThrottle
from apps.audit.service import Actions, record_event
from apps.common.permissions import IsAdministrator
from apps.memberships.eligibility import get_verified_attributes
from apps.memberships.models import College

from . import covers, genes, genes_limits, services
from .access import IsActiveCreator, can_view_cover, creator_organization_ids, discoverable_surveys
from .eligibility import evaluate_participation
from .models import METHODOLOGY_NOTE, PUBLISHED_STATUSES, Question, Survey, SurveyRemoval
from .serializers import (
    AdminSurveySerializer,
    CoverUploadSerializer,
    CreatorSurveySerializer,
    GeneratedSurveySerializer,
    GenerateSurveySerializer,
    PreviewSerializer,
    PublicSurveyDetailSerializer,
    PublicSurveySerializer,
    QuestionReadSerializer,
    QuestionSerializer,
    ReadinessSerializer,
    RemoveSurveySerializer,
    ReorderSerializer,
    SurveyRemovalSerializer,
    ViewerEligibilitySerializer,
)

PUBLIC_TAGS = ["surveys"]
CREATOR_TAGS = ["creator: surveys"]
QUESTION_TAGS = ["creator: questions"]
ADMIN_TAGS = ["admin: surveys"]


def _with_relations(qs):
    return qs.select_related("organization", "removal").prefetch_related(
        "college_rules__college",
        Prefetch("questions", queryset=Question.objects.prefetch_related("options")),
    )


# --- Creator reference data (Phase 4, M4.13) ---------------------------------------------


class CreatorCollegeSerializer(serializers.ModelSerializer):
    class Meta:
        model = College
        fields = ["code", "name"]


@extend_schema(tags=CREATOR_TAGS, summary="Draft a survey with GENES (nothing is saved)")
class GenerateSurveyView(generics.GenericAPIView):
    """GENES: draft a survey with AI. Returns an unsaved draft; nothing is created."""

    serializer_class = GenerateSurveySerializer
    permission_classes = [IsActiveCreator]
    throttle_classes = [UserScopedThrottle]
    throttle_scope = "genes_user"

    @extend_schema(
        request=GenerateSurveySerializer,
        responses=GeneratedSurveySerializer,
        tags=CREATOR_TAGS,
    )
    def post(self, request):
        body = self.get_serializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        result = genes_limits.guarded_generate(
            request.user.pk,
            genes.GenerationRequest(
                prompt=data["prompt"],
                question_count=data["question_count"],
                language=data["language"],
                audience=data["audience"],
            ),
        )
        record_event(
            Actions.SURVEY_GENERATED,
            actor=request.user,
            target=data["organization"],
            request=request,
            payload={
                "question_count": len(result.draft["questions"]),
                "provider": result.provider,
                "model": result.model,
            },
        )
        response = Response(GeneratedSurveySerializer(result.draft).data)
        response["Cache-Control"] = "no-store"
        return response


@extend_schema(tags=CREATOR_TAGS, summary="Active colleges for survey eligibility rules")
class CreatorCollegeListView(generics.ListAPIView):
    """Code and name of every active college, for the survey builder's eligibility picker.

    Creators set ``eligible_colleges`` by code, but the college list was only exposed under
    ``/admin/``. Read-only reference data: no membership records and no counts. Active
    creators only (administrators use ``/admin/colleges/``). Not paginated.
    """

    permission_classes = [IsActiveCreator]
    serializer_class = CreatorCollegeSerializer
    pagination_class = None
    filter_backends = []

    def get_queryset(self):
        return College.objects.filter(is_active=True).order_by("code")


# --- Public discovery -------------------------------------------------------------------


class PublicSurveyFilter(django_filters.FilterSet):
    status = django_filters.MultipleChoiceFilter(
        choices=[(s.value, s.label) for s in PUBLISHED_STATUSES],
        help_text="Stored lifecycle state (the scheduler keeps it current).",
    )

    class Meta:
        model = Survey
        fields = ["organization", "language", "status"]


@extend_schema_view(
    list=extend_schema(
        tags=PUBLIC_TAGS,
        summary="Discover surveys",
        description="Published surveys the viewer may discover (D-025), oldest start first. "
        "Visitors see PUBLIC surveys; signed-in members also see ELIGIBLE_ONLY surveys "
        "they are eligible for. Drafts and removed surveys never appear.",
    ),
    retrieve=extend_schema(tags=PUBLIC_TAGS, responses=PublicSurveyDetailSerializer),
)
class SurveyViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    serializer_class = PublicSurveySerializer
    filterset_class = PublicSurveyFilter
    search_fields = ["title", "description", "organization__name", "organization__acronym"]
    ordering_fields = ["starts_at", "ends_at", "published_at", "title"]
    ordering = ["starts_at", "id"]

    def filter_queryset(self, queryset):
        # A final unique key, so equal timestamps (and page boundaries) order the same way
        # every time, whichever ?ordering= was asked for.
        queryset = super().filter_queryset(queryset)
        order = queryset.query.order_by
        return queryset if "id" in order else queryset.order_by(*order, "id")

    def get_queryset(self):
        return _with_relations(discoverable_surveys(self.request.user)).annotate(
            question_total=Count("questions", distinct=True)
        )

    def get_serializer_class(self):
        return PublicSurveyDetailSerializer if self.action == "retrieve" else PublicSurveySerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        context["viewer_attrs"] = get_verified_attributes(user) if user.is_authenticated else None
        return context

    def _with_participation(self, surveys) -> dict:
        from apps.responses.services import participation_states

        return {
            **self.get_serializer_context(),
            "participation": participation_states(self.request.user, surveys),
        }

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        context = self._with_participation(page)
        return self.get_paginated_response(
            self.get_serializer(page, many=True, context=context).data
        )

    def retrieve(self, request, *args, **kwargs):
        survey = self.get_object()
        context = self._with_participation([survey])
        return Response(self.get_serializer(survey, context=context).data)

    @extend_schema(responses=ViewerEligibilitySerializer, tags=PUBLIC_TAGS)
    @action(detail=True, methods=["get"])
    def eligibility(self, request, pk=None):
        """Can the viewer take part? Visitors get AUTHENTICATION_REQUIRED, never INELIGIBLE."""
        survey = self.get_object()
        return Response(evaluate_participation(request.user, survey).as_dict())

    @extend_schema(
        tags=PUBLIC_TAGS,
        responses={(200, "image/*"): OpenApiTypes.BINARY, 404: OpenApiResponse()},
        parameters=[OpenApiParameter("v", str, description="Cache-busting token from cover.url")],
    )
    @action(detail=True, methods=["get"], url_path="cover", url_name="cover")
    def cover(self, request, pk=None):
        """The cover image, if the viewer may see the survey (drafts: its creators only)."""
        survey = Survey.objects.filter(pk=pk).select_related("organization").first()
        if survey is None or not survey.cover_image or not can_view_cover(request.user, survey):
            raise NotFound()
        if not covers.is_safe_name(survey.cover_image):
            raise NotFound()
        try:
            handle = covers.cover_storage().open(survey.cover_image, "rb")
        except FileNotFoundError as exc:
            raise NotFound() from exc
        response = FileResponse(handle, content_type=survey.cover_content_type)
        response["Content-Disposition"] = "inline"
        response["Cache-Control"] = "private, max-age=300"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        response["X-Content-Type-Options"] = "nosniff"
        return response


# --- Creator workspace --------------------------------------------------------------------


class CreatorSurveyFilter(django_filters.FilterSet):
    class Meta:
        model = Survey
        fields = ["organization", "status", "language"]


def _creator_queryset(request):
    if getattr(request, "swagger_fake_view", False):
        return Survey.objects.none()
    return Survey.objects.filter(organization_id__in=creator_organization_ids(request.user))


@extend_schema_view(
    list=extend_schema(tags=CREATOR_TAGS),
    retrieve=extend_schema(tags=CREATOR_TAGS),
    create=extend_schema(tags=CREATOR_TAGS),
    partial_update=extend_schema(tags=CREATOR_TAGS),
    update=extend_schema(exclude=True),  # PUT exists only for the cover action
    destroy=extend_schema(
        tags=CREATOR_TAGS, description="Delete a draft. Published surveys cannot be deleted (409)."
    ),
)
class CreatorSurveyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Surveys of the organizations the caller is an active creator for. Others are 404."""

    serializer_class = CreatorSurveySerializer
    permission_classes = [IsActiveCreator]
    filterset_class = CreatorSurveyFilter
    search_fields = ["title"]
    ordering_fields = ["created_at", "updated_at", "starts_at", "title"]
    ordering = ["-updated_at"]
    http_method_names = ["get", "post", "patch", "put", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Survey.objects.none()
        return _with_relations(_creator_queryset(self.request))

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        organization = data.pop("organization")
        survey = services.create_survey(
            actor=request.user, organization=organization, data=data, http_request=request
        )
        return Response(self._out(survey), status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            self.http_method_not_allowed(request)
        survey = self.get_object()
        serializer = self.get_serializer(survey, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = services.update_survey(
            actor=request.user,
            survey_id=survey.pk,
            data=serializer.validated_data,
            http_request=request,
        )
        return Response(self._out(updated))

    def destroy(self, request, *args, **kwargs):
        survey = self.get_object()
        services.delete_draft(actor=request.user, survey_id=survey.pk, http_request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _out(self, survey):
        fresh = self.get_queryset().get(pk=survey.pk)
        return self.get_serializer(fresh).data

    @extend_schema(responses=ReadinessSerializer, tags=CREATOR_TAGS)
    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        """Blocking issues and non-blocking warnings for publication."""
        return Response(services.readiness(self.get_object()).as_dict())

    @extend_schema(responses=PreviewSerializer, tags=CREATOR_TAGS)
    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        """The questionnaire exactly as participants will receive it."""
        survey = self.get_object()
        context = {**self.get_serializer_context(), "viewer_attrs": None}
        return Response(
            {
                "survey": PublicSurveySerializer(survey, context=context).data,
                "questions": QuestionReadSerializer(survey.questions.all(), many=True).data,
                "methodology_note": METHODOLOGY_NOTE,
            }
        )

    @extend_schema(request=None, responses=CreatorSurveySerializer, tags=CREATOR_TAGS)
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """Publish now, or schedule when ``starts_at`` is in the future. 400
        ``survey_not_ready`` lists the blocking issues."""
        survey = services.publish(
            actor=request.user, survey_id=self.get_object().pk, http_request=request
        )
        return Response(self._out(survey))

    @extend_schema(request=None, responses=CreatorSurveySerializer, tags=CREATOR_TAGS)
    @action(detail=True, methods=["post"])
    def unschedule(self, request, pk=None):
        """Return a scheduled survey that has not opened to draft."""
        survey = services.unschedule(
            actor=request.user, survey_id=self.get_object().pk, http_request=request
        )
        return Response(self._out(survey))

    @extend_schema(request=None, responses=CreatorSurveySerializer, tags=CREATOR_TAGS)
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """Close an active survey now. Closing a closed survey is a no-op."""
        survey = services.close(
            actor=request.user, survey_id=self.get_object().pk, http_request=request
        )
        return Response(self._out(survey))

    @extend_schema(
        methods=["put"],
        request={"multipart/form-data": CoverUploadSerializer},
        responses=CreatorSurveySerializer,
        tags=CREATOR_TAGS,
    )
    @extend_schema(
        methods=["delete"], request=None, responses=CreatorSurveySerializer, tags=CREATOR_TAGS
    )
    @action(
        detail=True,
        methods=["put", "delete"],
        parser_classes=[MultiPartParser, JSONParser],
        url_path="cover",
        url_name="cover",
    )
    def cover(self, request, pk=None):
        """Upload or replace (PUT, multipart ``image``), or remove (DELETE) the cover."""
        survey = self.get_object()
        if request.method == "DELETE":
            updated = services.remove_cover(
                actor=request.user, survey_id=survey.pk, http_request=request
            )
            return Response(self._out(updated))
        body = CoverUploadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        updated = services.set_cover(
            actor=request.user,
            survey_id=survey.pk,
            upload=body.validated_data["image"],
            alt_text=body.validated_data.get("alt_text"),
            http_request=request,
        )
        return Response(self._out(updated))


@extend_schema_view(
    list=extend_schema(tags=QUESTION_TAGS),
    retrieve=extend_schema(tags=QUESTION_TAGS),
    create=extend_schema(tags=QUESTION_TAGS),
    partial_update=extend_schema(tags=QUESTION_TAGS),
    destroy=extend_schema(tags=QUESTION_TAGS),
)
class CreatorQuestionViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Questions of one survey, in display order. Changes are allowed only in drafts."""

    serializer_class = QuestionSerializer
    permission_classes = [IsActiveCreator]
    pagination_class = None  # a survey has at most 50 questions, always shown whole
    filter_backends: list = []
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def _survey(self):
        if not hasattr(self, "_survey_obj"):
            survey = _creator_queryset(self.request).filter(pk=self.kwargs["survey_pk"]).first()
            if survey is None:
                raise NotFound()
            self._survey_obj = survey
        return self._survey_obj

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Question.objects.none()
        return self._survey().questions.prefetch_related("options").order_by("position")

    def list(self, request, *args, **kwargs):
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    def create(self, request, *args, **kwargs):
        survey = self._survey()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = services.create_question(
            actor=request.user,
            survey_id=survey.pk,
            data=serializer.validated_data,
            http_request=request,
        )
        return Response(self._out(question), status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            self.http_method_not_allowed(request)
        question = self.get_object()
        serializer = self.get_serializer(question, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = services.update_question(
            actor=request.user,
            question=question,
            data=serializer.validated_data,
            http_request=request,
        )
        return Response(self._out(updated))

    def destroy(self, request, *args, **kwargs):
        services.delete_question(
            actor=request.user, question=self.get_object(), http_request=request
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _out(self, question):
        fresh = Question.objects.prefetch_related("options").get(pk=question.pk)
        return self.get_serializer(fresh).data

    @extend_schema(
        request=ReorderSerializer, responses=QuestionSerializer(many=True), tags=QUESTION_TAGS
    )
    @action(detail=False, methods=["post"])
    def reorder(self, request, survey_pk=None):
        """Set the display order: list every question id of the survey once."""
        body = ReorderSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        services.reorder_questions(
            actor=request.user,
            survey_id=self._survey().pk,
            question_ids=body.validated_data["question_ids"],
            http_request=request,
        )
        return Response(self.get_serializer(self.get_queryset(), many=True).data)


# --- Administration -----------------------------------------------------------------------


class AdminSurveyFilter(django_filters.FilterSet):
    revocation_cancelled = django_filters.BooleanFilter(
        field_name="revocation_cancelled_at",
        lookup_expr="isnull",
        exclude=True,
        help_text="D-034: only surveys a revocation sent back to draft (true) or the others.",
    )

    class Meta:
        model = Survey
        fields = ["organization", "status", "discoverability", "language"]


@extend_schema_view(list=extend_schema(tags=ADMIN_TAGS), retrieve=extend_schema(tags=ADMIN_TAGS))
class AdminSurveyViewSet(viewsets.ReadOnlyModelViewSet):
    """Every survey across organizations (drafts included), read-only, plus moderation."""

    serializer_class = AdminSurveySerializer
    permission_classes = [IsAdministrator]
    filterset_class = AdminSurveyFilter
    search_fields = ["title", "organization__name", "organization__acronym"]
    ordering_fields = ["created_at", "updated_at", "starts_at", "published_at", "title"]
    ordering = ["-updated_at"]

    def get_queryset(self):
        return _with_relations(Survey.objects.all())

    def _out(self, survey):
        return self.get_serializer(self.get_queryset().get(pk=survey.pk)).data

    @extend_schema(request=RemoveSurveySerializer, responses=AdminSurveySerializer, tags=ADMIN_TAGS)
    @action(detail=True, methods=["post"])
    def remove(self, request, pk=None):
        """Remove a published survey. Terminal; keeps a minimal removal record (D-028)."""
        body = RemoveSurveySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        survey = services.remove(
            actor=request.user,
            survey_id=self.get_object().pk,
            reason_category=body.validated_data["reason_category"],
            note=body.validated_data["note"],
            http_request=request,
        )
        return Response(self._out(survey))

    @extend_schema(request=None, responses=AdminSurveySerializer, tags=ADMIN_TAGS)
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """Close an active survey (oversight). Closing a closed survey is a no-op."""
        survey = services.close(
            actor=request.user, survey_id=self.get_object().pk, http_request=request
        )
        return Response(self._out(survey))


@extend_schema_view(list=extend_schema(tags=ADMIN_TAGS), retrieve=extend_schema(tags=ADMIN_TAGS))
class AdminSurveyRemovalViewSet(viewsets.ReadOnlyModelViewSet):
    """Minimal, non-personal removal history (D-028). Actors are in the audit log only."""

    queryset = SurveyRemoval.objects.select_related("survey")
    serializer_class = SurveyRemovalSerializer
    permission_classes = [IsAdministrator]
    filterset_fields = ["reason_category"]
    ordering_fields = ["removed_at"]
    search_fields = ["survey__title"]
