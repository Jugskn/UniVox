from django.core.exceptions import ValidationError as DjangoValidationError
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


class MembershipRecordSerializer(serializers.ModelSerializer):
    college = serializers.SlugRelatedField(slug_field="code", queryset=College.objects.all())
    linked_account = serializers.SerializerMethodField()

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
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "linked_account", "created_at", "updated_at"]
        # Uniqueness is checked in validate_* below; DRF's auto validator would run on
        # the raw (un-normalized) value.
        extra_kwargs = {
            "institutional_email": {"validators": []},
            "institutional_id": {"validators": []},
        }

    def get_linked_account(self, obj) -> bool:
        return hasattr(obj, "account") and obj.account is not None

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


class ImportRowErrorSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    institutional_email = serializers.CharField(allow_blank=True)
    errors = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))


class ImportResultSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField()
    total_rows = serializers.IntegerField()
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    unchanged = serializers.IntegerField()
    rejected = serializers.IntegerField()
    errors = ImportRowErrorSerializer(many=True)
    errors_truncated = serializers.BooleanField()
