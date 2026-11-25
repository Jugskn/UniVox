"""Operator-only: provision (or reset the password of) an independent administrator.

An independent administrator signs in with email and password using a NON-institutional
address. It has no membership record and no organization role, is created pre-verified
(no OTP) and is only ever created here: never through the API, at startup or on deploy.
The exception rests on the stored ``is_administrator`` flag, not on any email allowlist.

* Idempotent: re-running for an existing independent administrator changes nothing.
* Never silently escalates an ordinary account or resets a password.
* ``--reset-password`` is the only password-recovery path for these accounts (public
  recovery stays institutional-only). It ends every existing session.
The password is read from a hidden prompt (twice); it is never an argument or logged.
"""

import getpass

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.emails import is_institutional_email, normalize_email
from apps.accounts.models import User
from apps.audit.service import Actions, record_event

DISPLAY_NAME = "Platform Administrator"


def _prompt_password(email: str) -> str:
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Password (again): "):
        raise CommandError("The passwords do not match.")
    try:
        password_validation.validate_password(first, user=User(email=email))
    except ValidationError as exc:
        raise CommandError("Password rejected: " + " ".join(exc.messages)) from exc
    return first


class Command(BaseCommand):
    help = "Provision an independent (non-institutional) administrator, or reset its password."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--reason", required=True)
        parser.add_argument(
            "--reset-password",
            action="store_true",
            help="Set a new password on an existing independent administrator.",
        )

    def handle(self, *args, email, reason, reset_password, **options):
        email = normalize_email(email)
        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError("Not a valid email address.") from exc
        if not email.isascii():
            raise CommandError("The email address must be ASCII.")
        if is_institutional_email(email):
            raise CommandError(
                "Institutional addresses register normally; use grant_administrator for them."
            )

        existing = User.objects.filter(email=email).first()
        independent = existing is not None and existing.is_administrator

        if reset_password:
            if not (independent and existing.is_active and existing.is_verified):
                raise CommandError("No active independent administrator has that email.")
            password = _prompt_password(email)
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=existing.pk)
                if not (user.is_administrator and user.is_active):
                    raise CommandError("No active independent administrator has that email.")
                user.set_password(password)  # also invalidates every session
                user.save(update_fields=["password"])
                record_event(
                    Actions.ADMIN_PASSWORD_RESET,
                    target=user,
                    payload={"reason": reason, "source": "cli"},
                )
            self.stdout.write(self.style.SUCCESS("Password reset. Existing sessions ended."))
            return

        if existing is not None:
            if independent:
                self.stdout.write("Already provisioned; nothing changed.")
                return
            raise CommandError(
                "An ordinary account already uses that email; refusing to change it."
            )

        password = _prompt_password(email)
        try:
            with transaction.atomic():
                user = User(
                    email=email,
                    display_name=DISPLAY_NAME,
                    is_active=True,
                    email_verified_at=timezone.now(),
                    is_administrator=True,
                )
                user.set_password(password)
                user.save(force_insert=True)
                record_event(
                    Actions.ADMIN_PROVISIONED,
                    target=user,
                    payload={"reason": reason, "source": "cli"},
                )
        except IntegrityError as exc:
            raise CommandError("An account already uses that email.") from exc
        self.stdout.write(self.style.SUCCESS(f"Provisioned administrator {email}."))
