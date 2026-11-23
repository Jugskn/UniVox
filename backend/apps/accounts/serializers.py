from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .emails import normalize_email, validate_institutional_email
from .models import User
from .roles import role_summary


class InstitutionalEmailField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 254)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        email = normalize_email(super().to_internal_value(data))
        try:
            validate_institutional_email(email)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.messages[0], code="invalid_institutional_email"
            ) from exc
        return email


class EmailSerializer(serializers.Serializer):
    email = InstitutionalEmailField()


class VerifyOTPSerializer(serializers.Serializer):
    email = InstitutionalEmailField()
    code = serializers.RegexField(r"^\d{6}$", max_length=6)


class TicketPasswordSerializer(serializers.Serializer):
    ticket = serializers.CharField(max_length=128)
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)


class RegisterCompleteSerializer(TicketPasswordSerializer):
    display_name = serializers.CharField(max_length=150, required=False, allow_blank=True)


class LoginSerializer(serializers.Serializer):
    # Not validated against the domain here: a wrong domain is just a failed login.
    email = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)


class WithdrawSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)
    confirm = serializers.ChoiceField(choices=["WITHDRAW"])


class TicketResponseSerializer(serializers.Serializer):
    ticket = serializers.CharField()
    expires_in_seconds = serializers.IntegerField()


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


class CsrfSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


def validate_new_password(password: str, *, email: str, display_name: str = "") -> None:
    probe = User(email=email, display_name=display_name)
    try:
        password_validation.validate_password(password, user=probe)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"password": list(exc.messages)}) from exc


class MembershipSummarySerializer(serializers.Serializer):
    member_type = serializers.CharField()
    college_code = serializers.CharField(source="college.code")
    college_name = serializers.CharField(source="college.name")
    year_level = serializers.IntegerField(allow_null=True)
    status = serializers.CharField()


class CreatorOrganizationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    since = serializers.DateTimeField()


class MeSerializer(serializers.ModelSerializer):
    """Profile. Only display_name is writable; membership attributes are read-only and come
    from the administrator-managed record (self-declared values are ignored)."""

    email_verified = serializers.SerializerMethodField()
    membership = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    creator_organizations = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "display_name",
            "email_verified",
            "membership",
            "roles",
            "creator_organizations",
            "date_joined",
        ]
        read_only_fields = ["id", "email", "date_joined"]

    def _summary(self, obj):
        cache = self.context.setdefault("_role_summary", {})
        if obj.pk not in cache:
            cache[obj.pk] = role_summary(obj)
        return cache[obj.pk]

    def get_email_verified(self, obj) -> bool:
        return obj.is_verified

    @extend_schema_field(MembershipSummarySerializer(allow_null=True))
    def get_membership(self, obj):
        if obj.membership is None:
            return None
        return MembershipSummarySerializer(obj.membership).data

    def get_roles(self, obj) -> list[str]:
        return self._summary(obj)["roles"]

    @extend_schema_field(CreatorOrganizationSerializer(many=True))
    def get_creator_organizations(self, obj):
        return CreatorOrganizationSerializer(
            self._summary(obj)["creator_organizations"], many=True
        ).data
