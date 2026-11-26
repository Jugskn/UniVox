import django_filters
from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.throttles import IPScopedThrottle, UserScopedThrottle
from apps.common.permissions import HasActiveMembership, IsAdministrator, IsVerifiedUser

from . import services
from .models import (
    AccreditationRequest,
    Organization,
    OrganizationRepresentative,
    OrganizationStatus,
)
from .permissions import IsCreatorOfOrganizationOrAdmin
from .serializers import (
    AccreditationRequestSerializer,
    AdminAccreditationRequestSerializer,
    AdminOrganizationSerializer,
    AssignCreatorSerializer,
    DecisionSerializer,
    OrganizationSerializer,
    RepresentativeSerializer,
    TeamMemberSerializer,
)

ORG_TAGS = ["organizations"]
REQ_TAGS = ["accreditation requests"]
ADMIN_ORG_TAGS = ["admin: organizations"]
ADMIN_REQ_TAGS = ["admin: accreditation requests"]
ADMIN_REP_TAGS = ["admin: creator assignments"]


def _reason(request) -> str:
    body = DecisionSerializer(data=request.data)
    body.is_valid(raise_exception=True)
    return body.validated_data["reason"]


# --- Member-facing ------------------------------------------------------------------


class AccreditationUserThrottle(UserScopedThrottle):
    """D-050: submission attempts per account (rolling hour, default 5)."""

    scope_attr = "throttle_user_scope"


class AccreditationIPThrottle(IPScopedThrottle):
    """Submission attempts per client IP (keyed by IP even for signed-in callers)."""

    scope_attr = "throttle_ip_scope"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@extend_schema_view(list=extend_schema(tags=ORG_TAGS), retrieve=extend_schema(tags=ORG_TAGS))
class OrganizationViewSet(viewsets.ReadOnlyModelViewSet):
    """Accredited organizations, visible to verified members."""

    serializer_class = OrganizationSerializer
    permission_classes = [IsVerifiedUser]
    search_fields = ["name", "acronym"]
    ordering_fields = ["name", "accredited_at"]

    def get_queryset(self):
        return Organization.objects.filter(status=OrganizationStatus.ACCREDITED)

    @extend_schema(responses=TeamMemberSerializer(many=True), tags=ORG_TAGS)
    @action(
        detail=True,
        methods=["get"],
        permission_classes=[IsCreatorOfOrganizationOrAdmin],
        serializer_class=TeamMemberSerializer,
    )
    def representatives(self, request, pk=None):
        organization = self.get_object()  # runs the object-level permission check
        reps = organization.representatives.active().select_related("user")
        page = self.paginate_queryset(reps)
        return self.get_paginated_response(TeamMemberSerializer(page, many=True).data)


@extend_schema_view(
    list=extend_schema(tags=REQ_TAGS),
    retrieve=extend_schema(tags=REQ_TAGS),
    create=extend_schema(tags=REQ_TAGS),
)
class AccreditationRequestViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """A member's own accreditation requests. Other members' requests are invisible (404)."""

    serializer_class = AccreditationRequestSerializer
    permission_classes = [HasActiveMembership]
    filterset_fields = ["status"]
    ordering_fields = ["submitted_at"]
    throttle_user_scope = "accreditation_user"
    throttle_ip_scope = "accreditation_ip"

    def get_throttles(self):
        # Only submissions are throttled; reading and withdrawing are not.
        if self.action == "create":
            return [AccreditationUserThrottle(), AccreditationIPThrottle()]
        return []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # OpenAPI generation, no real user
            return AccreditationRequest.objects.none()
        return AccreditationRequest.objects.filter(requested_by=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = services.submit_request(
            user=request.user, data=serializer.validated_data, http_request=request
        )
        return Response(self.get_serializer(req).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=AccreditationRequestSerializer, tags=REQ_TAGS)
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        req = services.withdraw_request(
            user=request.user, request_id=self.get_object().pk, http_request=request
        )
        return Response(self.get_serializer(req).data)


# --- Administrator ------------------------------------------------------------------


@extend_schema_view(
    list=extend_schema(tags=ADMIN_REQ_TAGS), retrieve=extend_schema(tags=ADMIN_REQ_TAGS)
)
class AdminAccreditationRequestViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AccreditationRequest.objects.select_related("requested_by")
    serializer_class = AdminAccreditationRequestSerializer
    permission_classes = [IsAdministrator]
    filterset_fields = ["status", "organization"]
    search_fields = ["proposed_name", "reference_number"]
    ordering_fields = ["submitted_at", "reviewed_at"]

    @extend_schema(
        request=DecisionSerializer,
        responses=AdminAccreditationRequestSerializer,
        tags=ADMIN_REQ_TAGS,
    )
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        reason = _reason(request)
        req = services.approve_request(
            reviewer=request.user,
            request_id=self.get_object().pk,
            reason=reason,
            http_request=request,
        )
        return Response(self.get_serializer(req).data)

    @extend_schema(
        request=DecisionSerializer,
        responses=AdminAccreditationRequestSerializer,
        tags=ADMIN_REQ_TAGS,
    )
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        reason = _reason(request)
        req = services.reject_request(
            reviewer=request.user,
            request_id=self.get_object().pk,
            reason=reason,
            http_request=request,
        )
        return Response(self.get_serializer(req).data)


@extend_schema_view(
    list=extend_schema(tags=ADMIN_ORG_TAGS),
    retrieve=extend_schema(tags=ADMIN_ORG_TAGS),
    partial_update=extend_schema(tags=ADMIN_ORG_TAGS),
)
class AdminOrganizationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Organizations are created only by approving an accreditation request."""

    queryset = Organization.objects.all()
    serializer_class = AdminOrganizationSerializer
    permission_classes = [IsAdministrator]
    filterset_fields = ["status"]
    search_fields = ["name", "acronym", "accreditation_reference"]
    ordering_fields = ["name", "accredited_at", "created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_update(self, serializer):
        from apps.audit.service import Actions, record_event

        changed = sorted(
            k for k, v in serializer.validated_data.items() if getattr(serializer.instance, k) != v
        )
        org = serializer.save()
        record_event(
            Actions.ORGANIZATION_UPDATED,
            actor=self.request.user,
            target=org,
            request=self.request,
            payload={"fields": changed},
        )

    @extend_schema(
        request=DecisionSerializer, responses=AdminOrganizationSerializer, tags=ADMIN_ORG_TAGS
    )
    @action(detail=True, methods=["post"], url_path="revoke-accreditation")
    def revoke_accreditation(self, request, pk=None):
        reason = _reason(request)
        org = services.revoke_accreditation(
            actor=request.user,
            organization_id=self.get_object().pk,
            reason=reason,
            http_request=request,
        )
        return Response(self.get_serializer(org).data)

    @extend_schema(
        methods=["get"], responses=RepresentativeSerializer(many=True), tags=ADMIN_REP_TAGS
    )
    @extend_schema(
        methods=["post"],
        request=AssignCreatorSerializer,
        responses={201: RepresentativeSerializer},
        tags=ADMIN_REP_TAGS,
    )
    @action(detail=True, methods=["get", "post"], serializer_class=RepresentativeSerializer)
    def representatives(self, request, pk=None):
        organization = self.get_object()
        if request.method == "GET":
            reps = organization.representatives.select_related("user", "organization")
            page = self.paginate_queryset(reps)
            return self.get_paginated_response(RepresentativeSerializer(page, many=True).data)
        body = AssignCreatorSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        user = get_user_model().objects.filter(pk=body.validated_data["user"]).first()
        if user is None:
            raise ValidationError({"user": ["No such account."]})
        rep = services.assign_creator(
            actor=request.user,
            organization_id=organization.pk,
            user=user,
            reason=body.validated_data["reason"],
            http_request=request,
        )
        return Response(RepresentativeSerializer(rep).data, status=status.HTTP_201_CREATED)


class RepresentativeFilter(django_filters.FilterSet):
    active = django_filters.BooleanFilter(field_name="end_at", lookup_expr="isnull")

    class Meta:
        model = OrganizationRepresentative
        fields = ["organization", "user", "role"]


@extend_schema_view(
    list=extend_schema(tags=ADMIN_REP_TAGS), retrieve=extend_schema(tags=ADMIN_REP_TAGS)
)
class AdminRepresentativeViewSet(viewsets.ReadOnlyModelViewSet):
    """Full creator-assignment history across organizations."""

    queryset = OrganizationRepresentative.objects.select_related("user", "organization")
    serializer_class = RepresentativeSerializer
    permission_classes = [IsAdministrator]
    filterset_class = RepresentativeFilter
    ordering_fields = ["start_at", "end_at"]

    @extend_schema(
        request=DecisionSerializer, responses=RepresentativeSerializer, tags=ADMIN_REP_TAGS
    )
    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        reason = _reason(request)
        rep = services.end_creator(
            actor=request.user,
            representative_id=self.get_object().pk,
            reason=reason,
            http_request=request,
        )
        return Response(self.get_serializer(rep).data)
