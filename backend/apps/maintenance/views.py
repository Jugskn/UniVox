"""Token-protected maintenance trigger for hosts without a scheduler (Phase 7, D-045).

Render's free tier has no cron jobs or background workers. An external scheduler (a GitHub
Actions schedule or cron-job.org) calls this endpoint with a bearer token. It is disabled
unless UNIVOX_MAINTENANCE_TOKEN is set, compares in constant time, runs the same idempotent,
advisory-locked tasks as ``manage.py run_maintenance`` and returns counts only.
"""

import hmac

from django.conf import settings
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import MaintenanceTask, RunStatus
from .runner import retention_due, run_task


class MaintenanceTriggerThrottle(AnonRateThrottle):
    scope = "maintenance_trigger"


_result = inline_serializer("MaintenanceTriggerResult", {"lifecycle": serializers.CharField()})


class MaintenanceTriggerView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]  # authorised by the bearer token below
    throttle_classes = [MaintenanceTriggerThrottle]

    @extend_schema(
        tags=["health"],
        request=None,
        responses={200: _result, 404: OpenApiResponse(description="Disabled or bad token")},
    )
    def post(self, request):
        expected = settings.UNIVOX_MAINTENANCE_TOKEN
        header = request.headers.get("Authorization", "")
        supplied = header[7:] if header.startswith("Bearer ") else ""
        # 404 for every failure: the endpoint's existence is not revealed.
        if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
            from rest_framework.exceptions import NotFound

            raise NotFound()
        out = {}
        run = run_task(MaintenanceTask.LIFECYCLE, dry_run=False, trigger="external")
        out["lifecycle"] = run.status
        failed = run.status == RunStatus.FAILED
        if retention_due():
            run = run_task(MaintenanceTask.RETENTION, dry_run=False, trigger="external")
            out["retention"] = run.status
            failed |= run.status == RunStatus.FAILED
        return Response(out, status=500 if failed else 200)
