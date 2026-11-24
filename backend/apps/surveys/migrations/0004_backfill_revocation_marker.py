"""D-034 backfill: drafts that D-032 already cancelled before the marker existed.

They are recognized by their append-only audit event (``survey.unscheduled`` with
``source = accreditation_revoked``) and are still drafts. Reverse is a no-op: the marker is
retention-relevant, so it is never removed automatically.
"""

from django.db import migrations

REASON = "ORGANIZATION_ACCREDITATION_REVOKED"


def backfill(apps, schema_editor):
    AuditEvent = apps.get_model("audit", "AuditEvent")
    Survey = apps.get_model("surveys", "Survey")
    events = AuditEvent.objects.filter(
        action="survey.unscheduled", target_type="surveys.survey"
    ).order_by("occurred_at")
    for event in events:
        if (event.payload or {}).get("source") != "accreditation_revoked":
            continue
        survey = Survey.objects.filter(pk=event.target_id, status="DRAFT").first()
        if survey is None or survey.revocation_cancelled_at is not None:
            continue
        survey.revocation_cancelled_at = event.occurred_at
        survey.revocation_cancellation_reason = REASON
        survey.revocation_cancellations = [
            {
                "cancelled_at": event.occurred_at.isoformat(),
                "reason": REASON,
                "organization_id": str(survey.organization_id),
                # The original publication time was cleared by D-032 before the marker
                # existed; the planned start and end were kept on the survey.
                "published_at": None,
                "starts_at": survey.starts_at.isoformat() if survey.starts_at else None,
                "ends_at": survey.ends_at.isoformat() if survey.ends_at else None,
                "backfilled": True,
            }
        ]
        survey.save(
            update_fields=[
                "revocation_cancelled_at",
                "revocation_cancellation_reason",
                "revocation_cancellations",
            ]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("surveys", "0003_revocation_cancellation_marker"),
        ("audit", "0002_append_only_trigger"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
