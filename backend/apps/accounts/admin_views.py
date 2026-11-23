"""Administrator user management: list accounts and grant or revoke the Administrator role."""

import django_filters
from django.db import transaction
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.service import Actions, record_event
from apps.common.exceptions import BusinessRuleError
from apps.common.permissions import IsAdministrator

from .models import User
from .roles import role_summary
from .serializers import MembershipSummarySerializer

TAGS = ["admin: users"]


class AdminUserSerializer(serializers.ModelSerializer):
    membership = MembershipSummarySerializer(read_only=True, allow_null=True)
    email_verified = serializers.BooleanField(source="is_verified", read_only=True)
    roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "display_name",
            "is_active",
            "email_verified",
            "is_administrator",
            "membership",
            "roles",
            "date_joined",
            "last_login",
            "withdrawn_at",
        ]
        read_only_fields = fields

    def get_roles(self, obj) -> list[str]:
        return role_summary(obj)["roles"]


class AdminUserFilter(django_filters.FilterSet):
    email_verified = django_filters.BooleanFilter(
        field_name="email_verified_at", lookup_expr="isnull", exclude=True
    )

    class Meta:
        model = User
        fields = ["is_active", "is_administrator"]


class RoleChangeSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


@extend_schema_view(list=extend_schema(tags=TAGS), retrieve=extend_schema(tags=TAGS))
class AdminUserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = User.objects.select_related("membership__college").order_by("email")
    serializer_class = AdminUserSerializer
    permission_classes = [IsAdministrator]
    filterset_class = AdminUserFilter
    search_fields = ["email", "display_name"]
    ordering_fields = ["email", "date_joined", "last_login"]

    @extend_schema(request=RoleChangeSerializer, responses=AdminUserSerializer, tags=TAGS)
    @action(detail=True, methods=["post"], url_path="grant-administrator")
    def grant_administrator(self, request, pk=None):
        body = RoleChangeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=self.get_object().pk)
            if not (user.is_active and user.is_verified):
                raise BusinessRuleError("Only active, verified accounts can be administrators.")
            if user.is_administrator:
                raise BusinessRuleError("The account is already an administrator.")
            user.is_administrator = True
            user.save(update_fields=["is_administrator"])
            record_event(
                Actions.ADMIN_GRANTED,
                actor=request.user,
                target=user,
                request=request,
                payload={"reason": body.validated_data["reason"]},
            )
        return Response(AdminUserSerializer(user).data)

    @extend_schema(request=RoleChangeSerializer, responses=AdminUserSerializer, tags=TAGS)
    @action(detail=True, methods=["post"], url_path="revoke-administrator")
    def revoke_administrator(self, request, pk=None):
        body = RoleChangeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        with transaction.atomic():
            # Lock every administrator row so two revocations cannot remove the last two.
            admins = list(User.objects.select_for_update().filter(is_administrator=True))
            user = User.objects.select_for_update().get(pk=self.get_object().pk)
            if not user.is_administrator:
                raise BusinessRuleError("The account is not an administrator.")
            if len(admins) <= 1:
                raise BusinessRuleError("The last administrator cannot be revoked.")
            user.is_administrator = False
            user.save(update_fields=["is_administrator"])
            record_event(
                Actions.ADMIN_REVOKED,
                actor=request.user,
                target=user,
                request=request,
                payload={"reason": body.validated_data["reason"]},
            )
        return Response(AdminUserSerializer(user).data)
