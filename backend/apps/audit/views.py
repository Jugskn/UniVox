import django_filters
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, viewsets

from apps.common.permissions import IsAdministrator

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "occurred_at",
            "actor_id",
            "action",
            "target_type",
            "target_id",
            "ip_address",
            "user_agent",
            "request_id",
            "payload",
        ]
        read_only_fields = fields


class AuditEventFilter(django_filters.FilterSet):
    occurred_after = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="gte")
    occurred_before = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="lt")
    action_prefix = django_filters.CharFilter(field_name="action", lookup_expr="startswith")
    actor = django_filters.UUIDFilter(field_name="actor_id")

    class Meta:
        model = AuditEvent
        fields = ["action", "target_type", "target_id"]


@extend_schema_view(
    list=extend_schema(tags=["admin: audit"]), retrieve=extend_schema(tags=["admin: audit"])
)
class AuditEventViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only, paginated audit log. There is no write, update or delete endpoint."""

    queryset = AuditEvent.objects.all()
    serializer_class = AuditEventSerializer
    permission_classes = [IsAdministrator]
    filterset_class = AuditEventFilter
    ordering_fields = ["occurred_at", "action"]
    ordering = ["-occurred_at", "-id"]
