"""Request and response shapes for the Phase 3 endpoints. Submissions are validated by
``apps.responses.validation`` on the raw body (so unknown fields are reported); the input
serializers here document the contract in the OpenAPI schema."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.maintenance.models import MaintenanceRun

from .models import ModerationStatus, ParticipationStatus, RejectionReason, TextModerationItem


class AnswerInputSerializer(serializers.Serializer):
    question = serializers.UUIDField()
    selected_options = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_null=True,
        help_text="SINGLE_CHOICE (exactly one) and MULTIPLE_CHOICE (within the limits).",
    )
    rating = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, max_value=5, help_text="RATING only."
    )
    text = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, help_text="SHORT_TEXT / LONG_TEXT."
    )


class SubmissionInputSerializer(serializers.Serializer):
    answers = AnswerInputSerializer(many=True)


class ParticipationSerializer(serializers.Serializer):
    survey = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=ParticipationStatus.choices,
        help_text="RECORDED: participation is on record but no answers are linked to this "
        "account any more (withdrawn after closure, re-registered account, or past the "
        "30-day participation-record retention).",
    )
    submitted_at = serializers.DateTimeField(allow_null=True)
    revised_at = serializers.DateTimeField(allow_null=True)
    revision_count = serializers.IntegerField()
    can_submit = serializers.BooleanField()
    can_revise = serializers.BooleanField()
    can_withdraw = serializers.BooleanField()
    allow_response_revision = serializers.BooleanField()
    eligibility = serializers.DictField()


class OwnSubmissionSerializer(serializers.Serializer):
    survey = serializers.UUIDField()
    status = serializers.CharField()
    submitted_at = serializers.DateTimeField()
    revised_at = serializers.DateTimeField(allow_null=True)
    revision_count = serializers.IntegerField()
    answers = serializers.ListField(child=serializers.DictField())


WITHDRAW_WARNING = (
    "Type WITHDRAW to confirm. Withdrawal is permanent: you cannot answer this survey again. "
    "While the survey is open your answers stop counting; after it closed, results already "
    "released stay as they were."
)


class WithdrawInputSerializer(serializers.Serializer):
    confirm = serializers.CharField(help_text=WITHDRAW_WARNING, trim_whitespace=False)

    def validate_confirm(self, value):
        if value != "WITHDRAW":  # exact and case-sensitive, like account withdrawal
            raise serializers.ValidationError(WITHDRAW_WARNING)
        return value


class WithdrawResultSerializer(serializers.Serializer):
    survey = serializers.UUIDField()
    status = serializers.CharField()


class CountBandSerializer(serializers.Serializer):
    count = serializers.IntegerField(allow_null=True)
    suppressed = serializers.BooleanField()
    minimum = serializers.IntegerField()


class QuestionResultSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    position = serializers.IntegerField()
    prompt = serializers.CharField()
    question_type = serializers.CharField()
    is_required = serializers.BooleanField()
    suppressed = serializers.BooleanField()
    answered = serializers.IntegerField(allow_null=True)
    options = serializers.ListField(child=serializers.DictField(), required=False)
    rating = serializers.DictField(required=False)
    text = serializers.DictField(required=False)
    note = serializers.CharField(required=False)


class ResultsSerializer(serializers.Serializer):
    survey = serializers.UUIDField()
    status = serializers.CharField()
    source = serializers.ChoiceField(choices=["LIVE", "FINAL_SNAPSHOT"])
    suppressed = serializers.BooleanField()
    respondents = CountBandSerializer()
    questions = QuestionResultSerializer(many=True)
    methodology_note = serializers.CharField()
    basis_note = serializers.CharField()
    access = serializers.DictField()


class TextExcerptSerializer(serializers.Serializer):
    text = serializers.CharField()


class AdminParticipationSerializer(serializers.Serializer):
    survey = serializers.UUIDField()
    status = serializers.CharField()
    respondents = CountBandSerializer()
    withdrawn = CountBandSerializer()
    revised = CountBandSerializer()
    snapshot = serializers.DictField(allow_null=True)
    retention = serializers.DictField()
    moderation = serializers.DictField()


class ModerationItemSerializer(serializers.ModelSerializer):
    survey_title = serializers.CharField(source="survey.title", read_only=True)
    question_prompt = serializers.CharField(source="question.prompt", read_only=True)
    text = serializers.SerializerMethodField()
    findings = serializers.SerializerMethodField()

    class Meta:
        model = TextModerationItem
        fields = [
            "id",
            "survey",
            "survey_title",
            "question",
            "question_prompt",
            "status",
            "flags",
            "text",
            "findings",
            "public_text",
            "rejection_reason",
            "created_on",
            "decided_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_text(self, obj) -> str | None:
        """Raw text, only while the item awaits a decision."""
        if obj.status != ModerationStatus.PENDING or obj.text_answer is None:
            return None
        return obj.text_answer.body

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_findings(self, obj) -> list:
        from .screening import screen

        text = self.get_text(obj)
        return [f.as_dict() for f in screen(text)] if text else []


class ApproveSerializer(serializers.Serializer):
    public_text = serializers.CharField(
        max_length=5000,
        help_text="The de-identified version to publish (edit out names and details).",
    )
    confirm_deidentified = serializers.BooleanField(
        help_text="Must be true: you checked that the text does not identify anyone."
    )
    acknowledge_findings = serializers.BooleanField(default=False)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate_confirm_deidentified(self, value):
        if value is not True:
            raise serializers.ValidationError("Confirm that the text is de-identified.")
        return value


class RejectSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=RejectionReason.choices)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class MaintenanceRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaintenanceRun
        fields = [
            "id",
            "task",
            "trigger",
            "dry_run",
            "status",
            "started_at",
            "finished_at",
            "summary",
            "error_type",
        ]
        read_only_fields = fields


class AttemptSummarySerializer(serializers.Serializer):
    since = serializers.DateTimeField()
    by_reason = serializers.ListField(child=serializers.DictField())
    top_sources = serializers.ListField(child=serializers.DictField())
