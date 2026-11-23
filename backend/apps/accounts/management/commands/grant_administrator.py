"""Bootstrap: grant the Administrator role to an existing verified account.

The first administrator cannot be created through the API (creator and admin access are
assigned, never self-granted). This command is the audited, operator-only path.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.emails import normalize_email
from apps.accounts.models import User
from apps.audit.service import Actions, record_event


class Command(BaseCommand):
    help = "Grant the Administrator role to an active, verified account."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--reason", required=True)

    def handle(self, *args, email, reason, **options):
        email = normalize_email(email)
        with transaction.atomic():
            user = User.objects.select_for_update().filter(email=email).first()
            if user is None or not (user.is_active and user.is_verified):
                raise CommandError("No active, verified account has that email.")
            if user.is_administrator:
                self.stdout.write("Already an administrator; nothing changed.")
                return
            user.is_administrator = True
            user.save(update_fields=["is_administrator"])
            record_event(
                Actions.ADMIN_GRANTED,
                target=user,
                payload={"reason": reason, "source": "cli"},
            )
        self.stdout.write(self.style.SUCCESS(f"Granted Administrator to {email}."))
