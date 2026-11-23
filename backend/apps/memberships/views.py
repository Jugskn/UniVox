"""Administrator membership management (D-006): colleges, records and CSV import."""

import django_filters
from django.db import transaction
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.throttles import IPScopedThrottle
from apps.audit.service import Actions, record_event
from apps.common.permissions import IsAdministrator

from .csv_import import run_import
from .eligibility import link_record_to_user
from .models import College, MembershipRecord
from .serializers import (
    CollegeSerializer,
    ImportRequestSerializer,
    ImportResultSerializer,
    MembershipRecordSerializer,
)

COLLEGE_TAGS = ["admin: colleges"]
MEMBERSHIP_TAGS = ["admin: memberships"]
_crud = ("list", "retrieve", "create", "update", "partial_update", "destroy")


class AuditedModelViewSet(viewsets.ModelViewSet):
    """ModelViewSet that writes an audit event for every create, update and delete."""

    audit_actions: dict[str, str] = {}

    def _changed_fields(self, instance, validated) -> list[str]:
        return sorted(k for k, v in validated.items() if getattr(instance, k) != v)

    def perform_create(self, serializer):
        with transaction.atomic():
            instance = serializer.save()
            record_event(
                self.audit_actions["create"],
                actor=self.request.user,
                target=instance,
                request=self.request,
            )

    def perform_update(self, serializer):
        with transaction.atomic():
            changed = self._changed_fields(serializer.instance, serializer.validated_data)
            instance = serializer.save()
            record_event(
                self.audit_actions["update"],
                actor=self.request.user,
                target=instance,
                request=self.request,
                payload={"fields": changed},
            )

    def perform_destroy(self, instance):
        with transaction.atomic():
            target_id = str(instance.pk)
            instance.delete()
            record_event(
                self.audit_actions["delete"],
                actor=self.request.user,
                target_type=instance._meta.label_lower,
                target_id=target_id,
                request=self.request,
            )


@extend_schema_view(**{name: extend_schema(tags=COLLEGE_TAGS) for name in _crud})
class CollegeViewSet(AuditedModelViewSet):
    queryset = College.objects.all()
    serializer_class = CollegeSerializer
    permission_classes = [IsAdministrator]
    filterset_fields = ["is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["code", "name"]
    audit_actions = {
        "create": Actions.COLLEGE_CREATED,
        "update": Actions.COLLEGE_UPDATED,
        "delete": Actions.COLLEGE_DELETED,
    }


class MembershipFilter(django_filters.FilterSet):
    college = django_filters.CharFilter(field_name="college__code", lookup_expr="iexact")
    linked = django_filters.BooleanFilter(field_name="account", lookup_expr="isnull", exclude=True)

    class Meta:
        model = MembershipRecord
        fields = ["member_type", "status", "year_level"]


@extend_schema_view(**{name: extend_schema(tags=MEMBERSHIP_TAGS) for name in _crud})
class MembershipRecordViewSet(AuditedModelViewSet):
    queryset = MembershipRecord.objects.select_related("college", "account")
    serializer_class = MembershipRecordSerializer
    permission_classes = [IsAdministrator]
    filterset_class = MembershipFilter
    search_fields = ["institutional_email", "full_name", "institutional_id"]
    ordering_fields = [
        "institutional_email",
        "full_name",
        "member_type",
        "year_level",
        "created_at",
    ]
    ordering = ["institutional_email"]
    audit_actions = {
        "create": Actions.MEMBERSHIP_CREATED,
        "update": Actions.MEMBERSHIP_UPDATED,
        "delete": Actions.MEMBERSHIP_DELETED,
    }

    def perform_create(self, serializer):
        super().perform_create(serializer)
        link_record_to_user(serializer.instance)

    @extend_schema(
        request={"multipart/form-data": ImportRequestSerializer},
        responses={200: ImportResultSerializer},
        tags=MEMBERSHIP_TAGS,
        description=(
            "Validate (dry_run=true, the default) or apply a membership CSV. Columns: "
            "institutional_email, full_name, member_type (STUDENT|FACULTY), college_code; "
            "optional institutional_id, year_level (students, 1-6), status (ACTIVE|INACTIVE)."
        ),
    )
    @action(
        detail=False,
        methods=["post"],
        url_path="import",
        parser_classes=[MultiPartParser],
        throttle_classes=[IPScopedThrottle],
    )
    def import_csv(self, request):
        body = ImportRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        result = run_import(body.validated_data["file"], dry_run=body.validated_data["dry_run"])
        record_event(
            Actions.MEMBERSHIP_IMPORT_PREVIEWED
            if result.dry_run
            else Actions.MEMBERSHIP_IMPORT_APPLIED,
            actor=request.user,
            target_type="memberships.import",
            request=request,
            payload={
                "sha256": result.sha256,
                "total_rows": result.total_rows,
                "created": result.created,
                "updated": result.updated,
                "unchanged": result.unchanged,
                "rejected": result.rejected,
            },
        )
        return Response(result.as_dict(), status=status.HTTP_200_OK)

    throttle_scope = "admin_import"
