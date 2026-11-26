"""D-050: at most one pending-or-approved accreditation request per account.

Production-safe: the pre-check is read-only. If existing rows already break the rule it
stops the migration with a report (request ids only) instead of deleting, overwriting or
reclassifying anything; the whole migration then rolls back and the previous release keeps
running. An administrator resolves the listed requests (see docs/DECISIONS.md D-050) and
the deploy is retried.
"""

from django.db import migrations, models
from django.db.models import Count, Q


def check_no_conflicts(apps, schema_editor):
    AccreditationRequest = apps.get_model("organizations", "AccreditationRequest")
    blocking = AccreditationRequest.objects.filter(status__in=["PENDING", "APPROVED"])
    accounts = (
        blocking.values("requested_by")
        .annotate(n=Count("id"))
        .filter(n__gt=1)
        .values_list("requested_by", flat=True)
    )
    conflicts = list(
        blocking.filter(requested_by__in=list(accounts))
        .order_by("requested_by", "submitted_at")
        .values_list("id", "status")
    )
    if conflicts:
        listed = ", ".join(f"{pk} ({status})" for pk, status in conflicts)
        raise RuntimeError(
            "D-050 cannot be applied: some accounts hold more than one pending or approved "
            f"accreditation request. Nothing was changed. Requests: {listed}. Resolve them "
            "(e.g. reject or withdraw the extra pending ones) and run the migration again."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(check_no_conflicts, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="accreditationrequest",
            constraint=models.UniqueConstraint(
                fields=("requested_by",),
                condition=Q(("status__in", ("PENDING", "APPROVED"))),
                name="accreditation_one_blocking_per_account",
            ),
        ),
    ]
