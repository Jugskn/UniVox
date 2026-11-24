from __future__ import annotations

import unicodedata

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.memberships.models import MAX_YEAR_LEVEL, College
from apps.organizations.models import Organization

from . import eligibility
from .access import creator_organization_ids
from .models import (
    METHODOLOGY_NOTE,
    RATING_MAX,
    RATING_MIN,
    Question,
    QuestionType,
    RemovalCategory,
    Survey,
    SurveyLanguage,
    SurveyRemoval,
    SurveyStatus,
)
from .services import POST_PUBLICATION_EDITABLE

SURVEY_SETTINGS_FIELDS = [
    "title",
    "description",
    "language",
    "starts_at",
    "ends_at",
    "open_to_students",
    "open_to_faculty",
    "eligible_colleges",
    "eligible_year_levels",
    "discoverability",
    "results_timing",
    "results_audience",
    "allow_response_revision",
    "text_response_visibility",
    "cover_alt_text",
]


def clean_text(value: str, *, multiline: bool = False) -> str:
    """Trim, and refuse control characters (newlines and tabs only where multiline)."""
    value = value.strip()
    allowed = {"\n", "\t"} if multiline else set()
    if any(unicodedata.category(ch) == "Cc" and ch not in allowed for ch in value):
        raise serializers.ValidationError("Control characters are not allowed.", code="invalid")
    return value


# --- Small nested shapes (also give the OpenAPI schema concrete types) ----------------------


class OrganizationBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "acronym"]
        read_only_fields = fields


class CoverSerializer(serializers.Serializer):
    url = serializers.CharField()
    content_type = serializers.CharField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    alt_text = serializers.CharField(allow_blank=True)


class CollegeBriefSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()


class EligibilityRulesSerializer(serializers.Serializer):
    member_types = serializers.ListField(child=serializers.CharField())
    colleges = CollegeBriefSerializer(many=True)
    year_levels = serializers.ListField(child=serializers.IntegerField())
    label = serializers.CharField()


class ReasonSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class ViewerEligibilitySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=eligibility.EligibilityStatus.choices)
    reasons = ReasonSerializer(many=True)
    can_participate = serializers.BooleanField()
    accepting_responses = serializers.BooleanField()
    state_reason = ReasonSerializer(allow_null=True)


class ResultsPolicySerializer(serializers.Serializer):
    timing = serializers.CharField()
    audience = serializers.CharField()
    text_responses = serializers.CharField()


class RemovalBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = SurveyRemoval
        fields = ["removed_at", "reason_category"]
        read_only_fields = fields


# --- Questions ------------------------------------------------------------------------


class OptionReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    position = serializers.IntegerField()
    label = serializers.CharField()


class OptionWriteSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, help_text="Keep an existing option (stable id).")
    label = serializers.CharField(max_length=200)

    def validate_label(self, value):
        value = clean_text(value)
        if not value:
            raise serializers.ValidationError("Option labels cannot be blank.")
        return value


def question_config(question: Question, option_count: int | None = None) -> dict:
    """Type-specific answer rules, in one predictable shape for clients."""
    qtype = question.question_type
    if qtype == QuestionType.SINGLE_CHOICE:
        return {"selection": {"min": 1, "max": 1}}
    if qtype == QuestionType.MULTIPLE_CHOICE:
        count = option_count if option_count is not None else len(question.options.all())
        return {
            "selection": {
                "min": question.min_selections,
                "max": question.max_selections if question.max_selections is not None else count,
            }
        }
    if qtype == QuestionType.RATING:
        return {"scale": {"min": RATING_MIN, "max": RATING_MAX}}
    return {"max_length": question.text_max_length}


class QuestionSerializer(serializers.ModelSerializer):
    """Creator view and write shape. ``options`` replaces the option list atomically:
    items with an ``id`` keep their identity, new items are added, missing ones are
    removed, and list order becomes display order."""

    options = OptionWriteSerializer(many=True, required=False)
    config = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = [
            "id",
            "position",
            "prompt",
            "help_text",
            "question_type",
            "is_required",
            "min_selections",
            "max_selections",
            "text_max_length",
            "options",
            "config",
            "updated_at",
        ]
        read_only_fields = ["id", "position", "config", "updated_at"]
        extra_kwargs = {
            "min_selections": {"min_value": 1, "max_value": 20},
            "max_selections": {"min_value": 1, "max_value": 20},
            "text_max_length": {"min_value": 1, "max_value": 5000},
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["options"] = [
            {"id": str(o.id), "position": o.position, "label": o.label}
            for o in instance.options.all()
        ]
        return data

    @extend_schema_field(serializers.DictField())
    def get_config(self, obj) -> dict:
        return question_config(obj)

    def validate_prompt(self, value):
        value = clean_text(value)
        if not value:
            raise serializers.ValidationError("The prompt cannot be blank.")
        return value

    def validate_help_text(self, value):
        return clean_text(value)

    def validate_options(self, value):
        limit = settings.UNIVOX_SURVEY["MAX_OPTIONS"]
        if len(value) > limit:
            raise serializers.ValidationError(f"A question has at most {limit} options.")
        labels = [item["label"].casefold() for item in value]
        if len(labels) != len(set(labels)):
            raise serializers.ValidationError("Option labels must be unique within a question.")
        ids = [item["id"] for item in value if item.get("id")]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("An option id appears twice.")
        return value

    def validate(self, attrs):
        if self.instance is None and "question_type" not in attrs:
            raise serializers.ValidationError({"question_type": ["This field is required."]})
        return attrs


class QuestionReadSerializer(serializers.ModelSerializer):
    """Participant-facing questionnaire item (also the creator preview)."""

    options = serializers.SerializerMethodField()
    config = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = [
            "id",
            "position",
            "prompt",
            "help_text",
            "question_type",
            "is_required",
            "options",
            "config",
        ]
        read_only_fields = fields

    @extend_schema_field(OptionReadSerializer(many=True))
    def get_options(self, obj) -> list:
        return [
            {"id": str(o.id), "position": o.position, "label": o.label} for o in obj.options.all()
        ]

    @extend_schema_field(serializers.DictField())
    def get_config(self, obj) -> dict:
        return question_config(obj)


class ReorderSerializer(serializers.Serializer):
    question_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, max_length=200
    )


# --- Surveys: shared read helpers -------------------------------------------------------


class _SurveyReadMixin(serializers.Serializer):
    organization_detail = serializers.SerializerMethodField()
    cover = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()
    eligibility = serializers.SerializerMethodField()
    results = serializers.SerializerMethodField()

    def _now(self):
        return self.context.setdefault("now", timezone.now())

    @extend_schema_field(OrganizationBriefSerializer)
    def get_organization_detail(self, obj) -> dict:
        return OrganizationBriefSerializer(obj.organization).data

    @extend_schema_field(CoverSerializer(allow_null=True))
    def get_cover(self, obj) -> dict | None:
        if not obj.cover_image:
            return None
        path = reverse("survey-cover", kwargs={"pk": obj.pk})
        token = obj.cover_image.rsplit("/", 1)[-1].split(".", 1)[0][:12]
        url = f"{path}?v={token}"
        request = self.context.get("request")
        return {
            "url": request.build_absolute_uri(url) if request else url,
            "content_type": obj.cover_content_type,
            "width": obj.cover_width,
            "height": obj.cover_height,
            "alt_text": obj.cover_alt_text,
        }

    def get_question_count(self, obj) -> int:
        annotated = getattr(obj, "question_total", None)
        return annotated if annotated is not None else obj.questions.count()

    @extend_schema_field(EligibilityRulesSerializer)
    def get_eligibility(self, obj) -> dict:
        return eligibility.rules_summary(obj)

    @extend_schema_field(ResultsPolicySerializer)
    def get_results(self, obj) -> dict:
        return {
            "timing": obj.results_timing,
            "audience": obj.results_audience,
            "text_responses": obj.text_response_visibility,
        }


# --- Public discovery -----------------------------------------------------------------


class PublicSurveySerializer(_SurveyReadMixin, serializers.ModelSerializer):
    """A carousel card: everything a client needs to render one survey and its state."""

    status = serializers.SerializerMethodField()
    accepting_responses = serializers.SerializerMethodField()
    viewer_eligibility = serializers.SerializerMethodField()
    viewer_participation = serializers.SerializerMethodField()

    class Meta:
        model = Survey
        fields = [
            "id",
            "title",
            "description",
            "language",
            "organization_detail",
            "status",
            "starts_at",
            "ends_at",
            "accepting_responses",
            "cover",
            "question_count",
            "eligibility",
            "viewer_eligibility",
            "viewer_participation",
            "results",
            "allow_response_revision",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=SurveyStatus.choices))
    def get_status(self, obj) -> str:
        return obj.effective_status(self._now())

    def get_accepting_responses(self, obj) -> bool:
        return obj.accepts_responses(self._now())

    @extend_schema_field(ViewerEligibilitySerializer)
    def get_viewer_eligibility(self, obj) -> dict:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return eligibility.evaluate_participation(
            user, obj, now=self._now(), attrs=self.context.get("viewer_attrs")
        ).as_dict()

    @extend_schema_field(
        serializers.ChoiceField(
            choices=[
                ("NOT_PARTICIPATED", "Not participated"),
                ("SUBMITTED", "Submitted (counted)"),
                ("WITHDRAWN", "Withdrawn while the survey was open"),
                ("RECORDED", "Participation recorded; no answers linked to this account"),
            ],
            allow_null=True,
        )
    )
    def get_viewer_participation(self, obj) -> str | None:
        """The signed-in viewer's own participation (Phase 3); null for visitors."""
        return self.context.get("participation", {}).get(obj.pk)


class PublicSurveyDetailSerializer(PublicSurveySerializer):
    questions_available = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()
    methodology_note = serializers.SerializerMethodField()

    class Meta(PublicSurveySerializer.Meta):
        fields = [
            *PublicSurveySerializer.Meta.fields,
            "questions_available",
            "questions",
            "methodology_note",
        ]
        read_only_fields = fields

    def _questions_open(self, obj) -> bool:
        return obj.effective_status(self._now()) in (SurveyStatus.ACTIVE, SurveyStatus.CLOSED)

    def get_questions_available(self, obj) -> bool:
        return self._questions_open(obj)

    @extend_schema_field(QuestionReadSerializer(many=True))
    def get_questions(self, obj) -> list:
        if not self._questions_open(obj):
            return []
        return QuestionReadSerializer(obj.questions.all(), many=True).data

    def get_methodology_note(self, obj) -> str:
        return METHODOLOGY_NOTE


# --- Creator workspace --------------------------------------------------------------------


class CreatorSurveySerializer(_SurveyReadMixin, serializers.ModelSerializer):
    organization = serializers.PrimaryKeyRelatedField(queryset=Organization.objects.all())
    eligible_colleges = serializers.SlugRelatedField(
        slug_field="code",
        many=True,
        required=False,
        queryset=College.objects.filter(is_active=True),
        help_text="College codes. Empty means every college.",
    )
    eligible_year_levels = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=MAX_YEAR_LEVEL),
        required=False,
        max_length=MAX_YEAR_LEVEL,
        help_text="Student year levels. Empty means every year level.",
    )
    effective_status = serializers.SerializerMethodField()
    removal = serializers.SerializerMethodField()
    editable_fields = serializers.SerializerMethodField()

    class Meta:
        model = Survey
        fields = [
            "id",
            "organization",
            "organization_detail",
            *SURVEY_SETTINGS_FIELDS,
            "status",
            "effective_status",
            "published_at",
            "activated_at",
            "closed_at",
            "close_kind",
            "removal",
            "cover",
            "question_count",
            "eligibility",
            "results",
            "editable_fields",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "published_at",
            "activated_at",
            "closed_at",
            "close_kind",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["eligible_colleges"] = sorted(
            r.college.code for r in instance.college_rules.select_related("college")
        )
        return data

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None and not isinstance(self.instance, list | tuple):
            fields["organization"].read_only = True  # a survey never changes organization
        return fields

    @extend_schema_field(serializers.ChoiceField(choices=SurveyStatus.choices))
    def get_effective_status(self, obj) -> str:
        return obj.effective_status(self._now())

    @extend_schema_field(RemovalBriefSerializer(allow_null=True))
    def get_removal(self, obj) -> dict | None:
        removal = getattr(obj, "removal", None) if obj.status == SurveyStatus.REMOVED else None
        return RemovalBriefSerializer(removal).data if removal else None

    def get_editable_fields(self, obj) -> list[str]:
        if obj.status == SurveyStatus.DRAFT:
            return [f for f in SURVEY_SETTINGS_FIELDS]
        return sorted(POST_PUBLICATION_EDITABLE[obj.status])

    def validate_organization(self, value):
        request = self.context["request"]
        if value.pk not in creator_organization_ids(request.user):
            raise serializers.ValidationError(
                "You are not an active creator for this organization.", code="not_creator"
            )
        return value

    def validate_title(self, value):
        value = clean_text(value)
        if not value:
            raise serializers.ValidationError("The title cannot be blank.")
        return value

    def validate_description(self, value):
        return clean_text(value, multiline=True)

    def validate_cover_alt_text(self, value):
        return clean_text(value)

    def validate_eligible_year_levels(self, value):
        return sorted(set(value))


class CoverUploadSerializer(serializers.Serializer):
    image = serializers.FileField(help_text="JPEG, PNG or WebP; see docs/API.md for limits.")
    alt_text = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate_alt_text(self, value):
        return clean_text(value)


class ReadinessSerializer(serializers.Serializer):
    ready = serializers.BooleanField()
    issues = serializers.ListField(child=serializers.DictField())
    warnings = serializers.ListField(child=serializers.DictField())


class PreviewSerializer(serializers.Serializer):
    survey = PublicSurveySerializer()
    questions = QuestionReadSerializer(many=True)
    methodology_note = serializers.CharField()


# --- Administration -----------------------------------------------------------------------


class AdminSurveySerializer(CreatorSurveySerializer):
    created_by = serializers.UUIDField(source="created_by_id", read_only=True)
    archive_until = serializers.DateTimeField(read_only=True, allow_null=True)
    removal_record = serializers.SerializerMethodField()
    revocation_cancellation = serializers.SerializerMethodField()

    class Meta(CreatorSurveySerializer.Meta):
        fields = [
            *CreatorSurveySerializer.Meta.fields,
            "created_by",
            "archive_until",
            "removal_record",
            "revocation_cancellation",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_revocation_cancellation(self, obj) -> dict | None:
        """D-034: set when an accreditation revocation sent the survey back to DRAFT."""
        if obj.revocation_cancelled_at is None:
            return None
        return {
            "cancelled_at": obj.revocation_cancelled_at,
            "reason": obj.revocation_cancellation_reason,
            "history": obj.revocation_cancellations,
            "exempt_from_inactive_draft_cleanup": True,
        }

    @extend_schema_field(serializers.DictField(allow_null=True))
    def get_removal_record(self, obj) -> dict | None:
        removal = getattr(obj, "removal", None) if obj.status == SurveyStatus.REMOVED else None
        return SurveyRemovalSerializer(removal).data if removal else None


class SurveyRemovalSerializer(serializers.ModelSerializer):
    survey_title = serializers.CharField(source="survey.title", read_only=True)

    class Meta:
        model = SurveyRemoval
        fields = [
            "id",
            "survey",
            "survey_title",
            "removed_at",
            "reason_category",
            "status_before_removal",
            "retain_until",
        ]
        read_only_fields = fields


class RemoveSurveySerializer(serializers.Serializer):
    reason_category = serializers.ChoiceField(choices=RemovalCategory.choices)
    note = serializers.CharField(
        max_length=500,
        help_text="Documented reason. Kept only in the audit log (12-month retention, D-028).",
    )

    def validate_note(self, value):
        value = clean_text(value, multiline=True)
        if not value:
            raise serializers.ValidationError("Document the reason for the removal.")
        return value


# --- GENES (Phase 5) ------------------------------------------------------------------------


class GenerateSurveySerializer(serializers.Serializer):
    organization = serializers.PrimaryKeyRelatedField(queryset=Organization.objects.all())
    prompt = serializers.CharField(trim_whitespace=True, help_text="What the survey is about.")
    question_count = serializers.IntegerField(min_value=1)
    language = serializers.ChoiceField(
        choices=SurveyLanguage.choices, default=SurveyLanguage.ENGLISH
    )
    audience = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=200,
        help_text="Context for wording only; it never sets eligibility.",
    )

    def validate_organization(self, value):
        if value.pk not in creator_organization_ids(self.context["request"].user):
            raise serializers.ValidationError(
                "You are not an active creator for this organization.", code="not_creator"
            )
        return value

    def validate_prompt(self, value):
        limit = settings.UNIVOX_GENES["MAX_PROMPT_CHARS"]
        value = clean_text(value, multiline=True)
        if len(value) < 10:
            raise serializers.ValidationError("Describe the survey in at least 10 characters.")
        if len(value) > limit:
            raise serializers.ValidationError(f"Use at most {limit} characters.")
        return value

    def validate_audience(self, value):
        return clean_text(value)

    def validate_question_count(self, value):
        from .genes import max_questions

        if value > max_questions():
            raise serializers.ValidationError(f"Generate at most {max_questions()} questions.")
        return value


class GeneratedQuestionSerializer(serializers.Serializer):
    prompt = serializers.CharField()
    help_text = serializers.CharField(allow_blank=True)
    question_type = serializers.ChoiceField(choices=QuestionType.choices)
    is_required = serializers.BooleanField()
    options = serializers.ListField(child=serializers.CharField())
    min_selections = serializers.IntegerField(allow_null=True)
    max_selections = serializers.IntegerField(allow_null=True)
    text_max_length = serializers.IntegerField(allow_null=True)


class GeneratedSurveySerializer(serializers.Serializer):
    """An unsaved AI draft. Review it, then create it through the ordinary creator endpoints."""

    title = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    language = serializers.ChoiceField(choices=SurveyLanguage.choices)
    questions = GeneratedQuestionSerializer(many=True)
