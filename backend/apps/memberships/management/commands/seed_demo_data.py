"""Synthetic demonstration data (D-006, D-013: development uses synthetic data only).

Every name is fictional and every address uses the reserved ``demo.`` prefix, so no real
person's data is involved. The command is idempotent: running it again updates the same
records instead of duplicating them. It refuses to run with production settings.
"""

import os
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.memberships.eligibility import link_user_to_record
from apps.memberships.models import College, MembershipRecord, MembershipStatus, MemberType

COLLEGES = [
    ("CAS", "College of Arts and Sciences"),
    ("COE", "College of Engineering"),
    ("CED", "College of Education"),
    ("CBA", "College of Business Administration"),
    ("CAG", "College of Agriculture"),
    ("CON", "College of Nursing"),
]
GIVEN = [
    "Alon",
    "Bituin",
    "Dalisay",
    "Hiraya",
    "Isko",
    "Lakan",
    "Liwayway",
    "Mayumi",
    "Ningning",
    "Tala",
    "Amihan",
    "Bayani",
    "Diwa",
    "Kidlat",
    "Malaya",
    "Sinag",
]
FAMILY = [
    "Bagwis",
    "Dimaculangan",
    "Halili",
    "Kalaw",
    "Lacson",
    "Magbanua",
    "Panganiban",
    "Sandoval",
    "Tamayo",
    "Villafuerte",
    "Aguinaldo",
    "Banzon",
]
DEMO_ACCOUNTS = {
    "admin": "demo.admin@cmu.edu.ph",
    "creator": "demo.creator@cmu.edu.ph",
    "participant": "demo.participant@cmu.edu.ph",
}


class Command(BaseCommand):
    help = "Create or refresh fictional colleges and membership records (and demo accounts)."

    def add_arguments(self, parser):
        parser.add_argument("--students", type=int, default=40)
        parser.add_argument("--faculty", type=int, default=10)
        parser.add_argument("--seed", type=int, default=85, help="Random seed (reproducible).")
        parser.add_argument(
            "--with-accounts",
            action="store_true",
            help="Also create verified demo accounts: admin, creator and participant.",
        )
        parser.add_argument(
            "--password",
            help="Password for the demo accounts (required with --with-accounts; not stored "
            "anywhere else).",
        )

    def handle(self, *args, students, faculty, seed, with_accounts, password, **options):
        # Overridden settings (tests) report SETTINGS_MODULE as None; fall back to the env.
        module = settings.SETTINGS_MODULE or os.environ.get("DJANGO_SETTINGS_MODULE", "")
        if module.endswith(".prod"):
            raise CommandError("Refusing to seed demo data with production settings.")
        if with_accounts and not password:
            raise CommandError("--with-accounts needs --password.")
        rng = random.Random(seed)  # noqa: S311  (fictional data, not security)

        with transaction.atomic():
            colleges = [
                College.objects.update_or_create(code=code, defaults={"name": name})[0]
                for code, name in COLLEGES
            ]
            created = updated = 0
            for kind, count in ((MemberType.STUDENT, students), (MemberType.FACULTY, faculty)):
                for n in range(1, count + 1):
                    tag = "student" if kind == MemberType.STUDENT else "faculty"
                    email = f"demo.{tag}{n:03d}@cmu.edu.ph"
                    defaults = {
                        "full_name": f"{rng.choice(GIVEN)} {rng.choice(FAMILY)}",
                        "member_type": kind,
                        "college": rng.choice(colleges),
                        "year_level": rng.randint(1, 4) if kind == MemberType.STUDENT else None,
                        "institutional_id": f"DEMO-{tag[0].upper()}{n:05d}",
                        "status": MembershipStatus.ACTIVE,
                    }
                    _, was_created = MembershipRecord.objects.update_or_create(
                        institutional_email=email, defaults=defaults
                    )
                    created += was_created
                    updated += not was_created

            if with_accounts:
                self._accounts(colleges[0], password)

        self.stdout.write(
            self.style.SUCCESS(
                f"Colleges: {len(colleges)}. Membership records created: {created}, "
                f"refreshed: {updated}."
            )
        )

    def _accounts(self, college, password):
        from apps.accounts.models import User

        for role, email in DEMO_ACCOUNTS.items():
            MembershipRecord.objects.update_or_create(
                institutional_email=email,
                defaults={
                    "full_name": f"Demo {role.title()}",
                    "member_type": MemberType.FACULTY
                    if role != "participant"
                    else MemberType.STUDENT,
                    "college": college,
                    "year_level": 3 if role == "participant" else None,
                    "institutional_id": f"DEMO-{role.upper()}",
                    "status": MembershipStatus.ACTIVE,
                },
            )
            user = User.objects.filter(email=email).first() or User.objects.create_user(email)
            user.set_password(password)
            user.display_name = f"Demo {role.title()}"
            user.is_active = True
            user.email_verified_at = user.email_verified_at or timezone.now()
            user.is_administrator = role == "admin"
            user.save()
            link_user_to_record(user)

        from django.apps import apps

        if apps.is_installed("apps.organizations"):
            from apps.organizations.demo import seed_demo_organization

            admin = User.objects.get(email=DEMO_ACCOUNTS["admin"])
            creator = User.objects.get(email=DEMO_ACCOUNTS["creator"])
            organization = seed_demo_organization(admin=admin, creator=creator)
            if apps.is_installed("apps.surveys"):
                from apps.surveys.demo import seed_demo_surveys

                added = seed_demo_surveys(organization=organization, creator=creator, admin=admin)
                self.stdout.write(f"Demo surveys created: {added} (existing ones kept).")
            if apps.is_installed("apps.responses"):
                from apps.responses.demo import seed_demo_responses

                built = seed_demo_responses(organization=organization, creator=creator, admin=admin)
                self.stdout.write(
                    f"Demo results surveys created: {built} (existing ones and their "
                    "responses kept)."
                )
        self.stdout.write(f"Demo accounts ready: {', '.join(DEMO_ACCOUNTS.values())}")
