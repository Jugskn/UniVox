import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from .emails import normalize_email, validate_institutional_email


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        email = normalize_email(email)
        validate_institutional_email(email)
        user = self.model(email=email, **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        """CLI bootstrap only: a verified, active Administrator."""
        extra.setdefault("is_active", True)
        extra.setdefault("is_administrator", True)
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("email_verified_at", timezone.now())
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """A UniVox account. Holds no eligibility attributes (those live on MembershipRecord)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    display_name = models.CharField(max_length=150, blank=True, default="")
    is_active = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_administrator = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    membership = models.OneToOneField(
        "memberships.MembershipRecord",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="account",
    )
    date_joined = models.DateTimeField(default=timezone.now)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    # Random input of the survey-specific respondent keys (apps.responses.keys). Created on
    # first participation; erased on withdrawal, which severs every answer link (D-027).
    respondent_salt = models.CharField(max_length=64, blank=True, default="", editable=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        ordering = ["email"]
        constraints = [
            models.CheckConstraint(condition=Q(email=Lower("email")), name="user_email_lowercase"),
            # Only verified accounts may be active.
            models.CheckConstraint(
                condition=Q(is_active=False) | Q(email_verified_at__isnull=False),
                name="user_active_requires_verified",
            ),
        ]

    def __str__(self):
        return self.email

    @property
    def is_verified(self) -> bool:
        return self.email_verified_at is not None


class OTPPurpose(models.TextChoices):
    REGISTER = "REGISTER", "Registration"
    RECOVER = "RECOVER", "Password recovery"


class EmailOTP(models.Model):
    """A one-time code sent to an email address. Only a keyed hash of the code is stored.

    After a successful verification the row carries a single-use *ticket* (stored hashed)
    that authorizes the final step (setting a password).
    """

    email = models.EmailField(max_length=254)
    purpose = models.CharField(max_length=8, choices=OTPPurpose.choices)
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    ticket_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    ticket_expires_at = models.DateTimeField(null=True, blank=True)
    ticket_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["email", "purpose", "created_at"]),
            models.Index(fields=["expires_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F("created_at")), name="otp_expiry_after_creation"
            ),
        ]

    def __str__(self):
        return f"{self.purpose} OTP #{self.pk}"
