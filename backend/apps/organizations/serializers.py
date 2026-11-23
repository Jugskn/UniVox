from rest_framework import serializers

from apps.memberships.serializers import reject_formula_like

from .models import AccreditationRequest, Organization, OrganizationRepresentative


class OrganizationSerializer(serializers.ModelSerializer):
    """Public-to-members view of an organization."""

    class Meta:
        model = Organization
        fields = ["id", "name", "acronym", "description", "status", "accredited_at"]
        read_only_fields = fields


class AdminOrganizationSerializer(serializers.ModelSerializer):
    active_creator_count = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "acronym",
            "description",
            "status",
            "accreditation_reference",
            "accredited_at",
            "revoked_at",
            "revoked_by",
            "revoked_reason",
            "active_creator_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "accreditation_reference",
            "accredited_at",
            "revoked_at",
            "revoked_by",
            "revoked_reason",
            "active_creator_count",
            "created_at",
            "updated_at",
        ]

    def get_active_creator_count(self, obj) -> int:
        return obj.representatives.active().count()

    def validate_name(self, value):
        value = reject_formula_like(value.strip())
        qs = Organization.objects.filter(name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("An organization with this name already exists.")
        return value


class AccreditationRequestSerializer(serializers.ModelSerializer):
    """What a requester submits and sees. Reviewer identity is not exposed to requesters."""

    class Meta:
        model = AccreditationRequest
        fields = [
            "id",
            "proposed_name",
            "proposed_acronym",
            "description",
            "reference_number",
            "organization",
            "status",
            "submitted_at",
            "reviewed_at",
            "decision_reason",
            "withdrawn_at",
        ]
        read_only_fields = [
            "id",
            "organization",
            "status",
            "submitted_at",
            "reviewed_at",
            "decision_reason",
            "withdrawn_at",
        ]

    def validate_proposed_name(self, value):
        return reject_formula_like(value.strip())

    def validate_proposed_acronym(self, value):
        return reject_formula_like(value.strip())

    def validate_reference_number(self, value):
        value = value.strip()
        if not value or not value.isascii() or any(c.isspace() for c in value):
            raise serializers.ValidationError("Use the reference number without spaces.")
        return reject_formula_like(value)


class AdminAccreditationRequestSerializer(AccreditationRequestSerializer):
    requested_by = serializers.UUIDField(source="requested_by_id", read_only=True)
    requested_by_email = serializers.EmailField(source="requested_by.email", read_only=True)
    reviewed_by = serializers.UUIDField(source="reviewed_by_id", read_only=True, allow_null=True)

    class Meta(AccreditationRequestSerializer.Meta):
        fields = [
            *AccreditationRequestSerializer.Meta.fields,
            "requested_by",
            "requested_by_email",
            "reviewed_by",
        ]
        read_only_fields = fields


class DecisionSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class RepresentativeSerializer(serializers.ModelSerializer):
    """Admin view of an assignment, including its history fields."""

    user_email = serializers.EmailField(source="user.email", read_only=True)
    organization_name = serializers.CharField(source="organization.name", read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = OrganizationRepresentative
        fields = [
            "id",
            "organization",
            "organization_name",
            "user",
            "user_email",
            "role",
            "is_active",
            "start_at",
            "end_at",
            "assigned_by",
            "ended_by",
            "end_reason",
        ]
        read_only_fields = fields


class AssignCreatorSerializer(serializers.Serializer):
    user = serializers.UUIDField()
    reason = serializers.CharField(max_length=500)


class TeamMemberSerializer(serializers.ModelSerializer):
    """What a creator sees about fellow representatives: display name and dates only."""

    display_name = serializers.CharField(source="user.display_name", read_only=True)

    class Meta:
        model = OrganizationRepresentative
        fields = ["id", "display_name", "role", "start_at"]
        read_only_fields = fields
