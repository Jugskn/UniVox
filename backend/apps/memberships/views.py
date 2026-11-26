"""Administrator membership management (D-006): colleges, records and CSV import."""

import csv
import io

import django_filters
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response

from apps.accounts.throttles import IPScopedThrottle
from apps.audit.service import Actions, record_event
from apps.common.permissions import IsAdministrator

from .csv_import import REQUIRED_COLUMNS, run_import, safe_echo
from .eligibility import link_record_to_user
from .models import College, MembershipRecord, MembershipStatus, MemberType
from .serializers import (
    CollegeSerializer,
    ImportRequestSerializer,
    ImportResultSerializer,
    MembershipRecordSerializer,
    MembershipStatsSerializer,
    RegistrationStatus,
)

TEMPLATE_COLUMNS = [
    "institutional_email",
    "institutional_id",
    "full_name",
    "member_type",
    "college_code",
    "year_level",
    "status",
]
if not set(TEMPLATE_COLUMNS) >= REQUIRED_COLUMNS:  # pragma: no cover - import-time guard
    raise ImproperlyConfigured("The membership CSV template lacks a required column.")


def _pending_signup():
    """An account that signed up with the record's email but has not verified it yet."""
    return Exists(
        get_user_model().objects.filter(
            email=OuterRef("institutional_email"), email_verified_at__isnull=True
        )
    )


_REGISTERED = Q(
    account__isnull=False, account__is_active=True, account__email_verified_at__isnull=False
)
_ACCOUNT_INACTIVE = Q(account__isnull=False) & ~_REGISTERED
_PENDING = Q(account__isnull=True, has_pending_signup=True)
_NOT_REGISTERED = Q(account__isnull=True, has_pending_signup=False)

COLLEGE_TAGS = ["admin: colleges"]
MEMBERSHIP_TAGS = ["admin: memberships"]
_crud = ("list", "retrieve", "create", "update", "partial_update", "destroy")


class TemplateCSVRenderer(BaseRenderer):
    """Lets the import-template action accept ``Accept: text/csv`` (sent by the frontend)
    instead of failing content negotiation with 406. Scoped to that action only; the API
    default stays JSON. The CSV itself is returned as an HttpResponse; anything else
    rendered here (a structured error) is sent as JSON with a JSON content type."""

    media_type = "text/csv"
    format = "csv"
    charset = "utf-8"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, str):
            return data.encode(self.charset)
        response = (renderer_context or {}).get("response")
        if response is not None:
            response["Content-Type"] = "application/json"
        return JSONRenderer().render(data, "application/json", renderer_context)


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
    registration = django_filters.ChoiceFilter(
        choices=[(c, c) for c in RegistrationStatus.choices], method="filter_registration"
    )

    def filter_registration(self, queryset, name, value):
        return queryset.filter(
            {
                RegistrationStatus.REGISTERED: _REGISTERED,
                RegistrationStatus.ACCOUNT_INACTIVE: _ACCOUNT_INACTIVE,
                RegistrationStatus.PENDING_VERIFICATION: _PENDING,
                RegistrationStatus.NOT_REGISTERED: _NOT_REGISTERED,
            }[value]
        )

    class Meta:
        model = MembershipRecord
        fields = ["member_type", "status", "year_level"]


@extend_schema_view(**{name: extend_schema(tags=MEMBERSHIP_TAGS) for name in _crud})
class MembershipRecordViewSet(AuditedModelViewSet):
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

    def get_queryset(self):
        # One query per page: college, linked account and pending sign-up in the same SELECT.
        return MembershipRecord.objects.select_related("college", "account").annotate(
            has_pending_signup=_pending_signup()
        )

    def perform_create(self, serializer):
        super().perform_create(serializer)
        link_record_to_user(serializer.instance)

    @extend_schema(responses=MembershipStatsSerializer, tags=MEMBERSHIP_TAGS)
    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Roster totals in one aggregate query (no full-roster download)."""
        counts = MembershipRecord.objects.annotate(has_pending_signup=_pending_signup()).aggregate(
            total=Count("id"),
            active=Count("id", filter=Q(status=MembershipStatus.ACTIVE)),
            inactive=Count("id", filter=Q(status=MembershipStatus.INACTIVE)),
            registered=Count("id", filter=_REGISTERED),
            account_inactive=Count("id", filter=_ACCOUNT_INACTIVE),
            pending_verification=Count("id", filter=_PENDING),
            not_registered=Count("id", filter=_NOT_REGISTERED),
            students=Count("id", filter=Q(member_type=MemberType.STUDENT)),
            faculty=Count("id", filter=Q(member_type=MemberType.FACULTY)),
        )
        return Response(MembershipStatsSerializer(counts).data)

    @extend_schema(
        responses={
            (200, "text/csv"): OpenApiResponse(
                OpenApiTypes.STR, description="CSV template with synthetic example rows."
            )
        },
        tags=MEMBERSHIP_TAGS,
    )
    @action(
        detail=False,
        methods=["get"],
        url_path="import-template",
        renderer_classes=[JSONRenderer, TemplateCSVRenderer],
    )
    def import_template(self, request):
        """The import columns with two synthetic rows (a student and a faculty member)."""
        domain = settings.UNIVOX_INSTITUTIONAL_EMAIL_DOMAIN
        college = College.objects.filter(is_active=True).order_by("code").first()
        code = safe_echo(college.code) if college else "COLLEGE-CODE"
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(TEMPLATE_COLUMNS)
        student = [f"sample.student@{domain}", "2026-00001", "Sample Student", "STUDENT"]
        faculty = [f"sample.faculty@{domain}", "F-0001", "Sample Faculty", "FACULTY"]
        writer.writerow([*student, code, 1, "ACTIVE"])
        writer.writerow([*faculty, code, "", "ACTIVE"])
        response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="univox-membership-template.csv"'
        response["Cache-Control"] = "no-store"
        return response

    @extend_schema(
        request={"multipart/form-data": ImportRequestSerializer},
        responses={200: ImportResultSerializer},
        tags=MEMBERSHIP_TAGS,
        description=(
            "Preview (dry_run=true, the default) or apply a membership CSV. Columns: "
            "institutional_email, full_name, member_type (STUDENT|FACULTY), college_code; "
            "optional institutional_id, year_level (students, 1-6), status (ACTIVE|INACTIVE). "
            "Additive (D-051): new rows are created, identical rows skipped, rows differing "
            "from a stored record are applied only with apply_updates=true; records absent "
            "from the file are never changed. A blank status keeps the stored status."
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
        data = body.validated_data
        result = run_import(
            data["file"],
            dry_run=data["dry_run"],
            apply_updates=data["apply_updates"],
            expected_sha256=data["expected_sha256"],
        )
        # Counts and the file hash only: never the file, its rows or any personal data.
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
                "skipped_updates": result.skipped_updates,
                "unchanged": result.unchanged,
                "rejected": result.rejected,
                "conflicts": result.conflicts,
                "apply_updates": result.apply_updates,
                "outcome": "previewed"
                if result.dry_run
                else ("applied_with_skips" if result.rejected or result.conflicts else "applied"),
            },
        )
        return Response(result.as_dict(), status=status.HTTP_200_OK)

    throttle_scope = "admin_import"
