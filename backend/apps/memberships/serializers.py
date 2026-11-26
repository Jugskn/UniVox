from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.emails import normalize_email, validate_institutional_email

from .models import MAX_YEAR_LEVEL, College, MembershipRecord, MemberType

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def reject_formula_like(value: str) -> str:
    """Spreadsheet formula injection guard for free-text cells."""
    if value and value.startswith(FORMULA_PREFIXES):
        raise serializers.ValidationError(
            "Values may not start with =, +, -, @ or a control character.",
            code="formula_like_value",
        )
    return value


class CollegeSerializer(serializers.ModelSerializer):
    class Meta:
        model = College
        fields = ["id", "code", "name", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value):
        value = value.strip().upper()
        if not value or not all(ch.isalnum() or ch == "-" for ch in value) or not value.isascii():
            raise serializers.ValidationError("Use letters, digits and hyphens only.")
        return value

    def validate_name(self, value):
        value = reject_formula_like(value.strip())
        qs = College.objects.filter(name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A college with this name already exists.")
        return value


class RegistrationStatus:
    """D-051: what the roster record's owner has done in UniVox (derived, never stored)."""

    REGISTERED = "REGISTERED"  # verified account linked to this record
    ACCOUNT_INACTIVE = "ACCOUNT_INACTIVE"  # linked account deactivated
    PENDING_VERIFICATION = "PENDING_VERIFICATION"  # signed up, email not yet verified
    NOT_REGISTERED = "NOT_REGISTERED"

    choices = [REGISTERED, ACCOUNT_INACTIVE, PENDING_VERIFICATION, NOT_REGISTERED]


def registration_status(record) -> str:
    account = getattr(record, "account", None)
    if account is not None:
        if account.is_active and account.email_verified_at:
            return RegistrationStatus.REGISTERED
        return RegistrationStatus.ACCOUNT_INACTIVE
    if getattr(record, "has_pending_signup", False):
        return RegistrationStatus.PENDING_VERIFICATION
    return RegistrationStatus.NOT_REGISTERED


class MembershipRecordSerializer(serializers.ModelSerializer):
    college = serializers.SlugRelatedField(slug_field="code", queryset=College.objects.all())
    linked_account = serializers.SerializerMethodField()
    registration_status = serializers.SerializerMethodField()

    class Meta:
        model = MembershipRecord
        fields = [
            "id",
            "institutional_email",
            "institutional_id",
            "full_name",
            "member_type",
            "college",
            "year_level",
            "status",
            "linked_account",
            "registration_status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "linked_account",
            "registration_status",
            "created_at",
            "updated_at",
        ]
        # Uniqueness is checked in validate_* below; DRF's auto validator would run on
        # the raw (un-normalized) value.
        extra_kwargs = {
            "institutional_email": {"validators": []},
            "institutional_id": {"validators": []},
        }

    def get_linked_account(self, obj) -> bool:
        return hasattr(obj, "account") and obj.account is not None

    @extend_schema_field(
        serializers.ChoiceField(choices=RegistrationStatus.choices)  # type: ignore[arg-type]
    )
    def get_registration_status(self, obj) -> str:
        return registration_status(obj)

    def validate_institutional_email(self, value):
        email = normalize_email(value)
        if self.instance is not None and email != self.instance.institutional_email:
            raise serializers.ValidationError(
                "The institutional email of a record cannot change. Create a new record.",
                code="immutable",
            )
        try:
            validate_institutional_email(email)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0]) from exc
        qs = MembershipRecord.objects.filter(institutional_email=email)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A record with this email already exists.")
        return email

    def validate_institutional_id(self, value):
        if value in (None, ""):
            return None
        value = reject_formula_like(value.strip())
        qs = MembershipRecord.objects.filter(institutional_id=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A record with this institutional ID already exists.")
        return value

    def validate_full_name(self, value):
        return reject_formula_like(value.strip())

    def validate_college(self, value):
        if not value.is_active and (self.instance is None or self.instance.college_id != value.pk):
            raise serializers.ValidationError("The college is inactive.")
        return value

    def validate(self, attrs):
        member_type = attrs.get("member_type", getattr(self.instance, "member_type", None))
        year_level = attrs.get("year_level", getattr(self.instance, "year_level", None))
        if member_type == MemberType.FACULTY and "year_level" not in attrs:
            attrs["year_level"] = year_level = None
        if member_type == MemberType.STUDENT:
            if year_level is None or not 1 <= year_level <= MAX_YEAR_LEVEL:
                raise serializers.ValidationError(
                    {"year_level": f"Students need a year level from 1 to {MAX_YEAR_LEVEL}."}
                )
        elif year_level is not None:
            raise serializers.ValidationError({"year_level": "Faculty records have no year level."})
        return attrs


class ImportRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    dry_run = serializers.BooleanField(default=True)
    apply_updates = serializers.BooleanField(
        default=False,
        help_text="Also apply rows that differ from stored records (shown as UPDATE in the "
        "preview). Without it they are skipped.",
    )
    expected_sha256 = serializers.RegexField(
        r"^[0-9a-f]{64}$",
        required=False,
        allow_blank=True,
        default="",
        help_text="SHA-256 from the preview: confirmation is refused (409) if the file differs.",
    )


class ImportRowErrorSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    institutional_email = serializers.CharField(allow_blank=True)
    outcome = serializers.ChoiceField(choices=["INVALID", "CONFLICT"])
    errors = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))


class ImportChangeSerializer(serializers.Serializer):
    # "from" is a Python keyword, so it is declared through the class namespace.
    locals()["from"] = serializers.JSONField(allow_null=True)
    to = serializers.JSONField(allow_null=True)


class ImportRowSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    institutional_email = serializers.CharField(allow_blank=True)
    outcome = serializers.ChoiceField(choices=["NEW", "UPDATE", "INVALID", "CONFLICT"])
    changes = serializers.DictField(child=ImportChangeSerializer(), required=False)
    errors = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()), required=False
    )


class MembershipStatsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    active = serializers.IntegerField()
    inactive = serializers.IntegerField()
    registered = serializers.IntegerField()
    account_inactive = serializers.IntegerField()
    pending_verification = serializers.IntegerField()
    not_registered = serializers.IntegerField()
    students = serializers.IntegerField()
    faculty = serializers.IntegerField()


class ImportResultSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField()
    apply_updates = serializers.BooleanField()
    sha256 = serializers.CharField()
    total_rows = serializers.IntegerField()
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    skipped_updates = serializers.IntegerField()
    unchanged = serializers.IntegerField()
    rejected = serializers.IntegerField()
    conflicts = serializers.IntegerField()
    errors = ImportRowErrorSerializer(many=True)
    errors_truncated = serializers.BooleanField()
    rows = ImportRowSerializer(many=True)
    rows_truncated = serializers.BooleanField()
