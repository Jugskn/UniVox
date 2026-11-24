"""Synthetic demo surveys (development only). Idempotent: each survey has a fixed id and is
created once; later runs leave existing demo surveys untouched."""

from __future__ import annotations

import io
import uuid
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.memberships.models import College

from . import services
from .models import Discoverability, QuestionType, ResultsAudience, ResultsTiming, Survey

_NAMESPACE = uuid.UUID("6f0c1d2e-8a51-4c1e-9d0a-0b5e0c0f2a85")


def demo_survey_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, slug)


# (left, width, height) of the demo cover's building silhouettes.
_SKYLINE = (
    (60, 150, 250),
    (230, 110, 330),
    (360, 200, 210),
    (580, 130, 380),
    (730, 180, 270),
    (930, 120, 340),
    (1070, 150, 230),
)


def _gradient_png() -> bytes:
    """A dark-green gradient generated on the fly (no external image)."""
    width, height = 1280, 720
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for x in range(width):
        t = x / width
        draw.line([(x, 0), (x, height)], fill=(int(8 + 20 * t), int(60 + 70 * t), int(40 + 30 * t)))
    # Soft discs and a campus skyline, so the demo cover is recognisably an image, not a flat fill.
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for cx, cy, r, alpha in ((260, 190, 170, 46), (980, 150, 120, 38), (640, 330, 260, 24)):
        ld.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(190, 255, 190, alpha))
    for i, (x0, w, h) in enumerate(_SKYLINE):
        ld.rectangle((x0, height - h, x0 + w, height), fill=(6, 30, 18, 200 - i * 8))
        for wy in range(height - h + 24, height - 20, 46):
            for wx in range(x0 + 16, x0 + w - 16, 34):
                ld.rectangle((wx, wy, wx + 14, wy + 22), fill=(255, 236, 160, 120))
    image = Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


CHOICE = QuestionType.SINGLE_CHOICE
MULTI = QuestionType.MULTIPLE_CHOICE
RATING = QuestionType.RATING

SURVEYS = [
    {
        "slug": "campus-life",
        "title": "Campus life check-in",
        "description": "A short multi-question check-in on campus services. Fictional demo.",
        "fields": {
            "results_timing": ResultsTiming.LIVE,
            "results_audience": ResultsAudience.EVERYONE,
        },
        "ends_in": timedelta(days=14),
        "cover": True,
        "questions": [
            ("How do you usually get to campus?", CHOICE, ["Walk", "Jeepney", "Motorcycle"]),
            ("Which services did you use this month?", MULTI, ["Library", "Clinic", "Gym"]),
            ("Rate the campus Wi-Fi.", RATING, None),
            ("One word for this semester:", QuestionType.SHORT_TEXT, None),
            ("What should the student council fix first?", QuestionType.LONG_TEXT, None),
        ],
        "final": "active",
    },
    {
        "slug": "library-hours",
        "title": "Library hours preference (students)",
        "description": "Should the library stay open later during exam weeks?",
        "fields": {
            "open_to_faculty": False,
            "results_timing": ResultsTiming.AFTER_PARTICIPATION,
            "allow_response_revision": True,
        },
        "ends_in": timedelta(days=7),
        "questions": [("Preferred closing time in exam weeks", CHOICE, ["6 PM", "8 PM", "10 PM"])],
        "final": "active",
    },
    {
        "slug": "faculty-workload",
        "title": "Faculty workload pulse",
        "description": "For faculty only; not listed to students.",
        "fields": {
            "open_to_students": False,
            "discoverability": Discoverability.ELIGIBLE_ONLY,
            "results_audience": ResultsAudience.CREATORS_AND_ADMINS,
        },
        "ends_in": timedelta(days=10),
        "questions": [("How manageable is your current teaching load?", RATING, None)],
        "final": "active",
    },
    {
        "slug": "engineering-capstone",
        "title": "Engineering capstone readiness (years 3-4)",
        "description": "For College of Engineering students in years 3 and 4.",
        "fields": {"open_to_faculty": False, "eligible_year_levels": [3, 4]},
        "colleges": ["COE"],
        "ends_in": timedelta(days=21),
        "questions": [("Do you have a capstone adviser yet?", CHOICE, ["Yes", "No", "Not sure"])],
        "final": "active",
    },
    {
        "slug": "orientation-feedback",
        "title": "Orientation week feedback",
        "description": "Opens in three days.",
        "starts_in": timedelta(days=3),
        "ends_in": timedelta(days=10),
        "questions": [("Rate orientation week.", RATING, None)],
        "final": "scheduled",
    },
    {
        "slug": "intramurals-recap",
        "title": "Intramurals recap",
        "description": "Closed survey kept in the archive.",
        "questions": [("Favourite event?", CHOICE, ["Basketball", "Volleyball", "Chess"])],
        "final": "closed",
    },
    {
        "slug": "cafeteria-ideas",
        "title": "Cafeteria menu ideas (draft)",
        "description": "Still being written.",
        "questions": [("Suggest one dish.", QuestionType.SHORT_TEXT, None)],
        "final": "draft",
    },
    {
        "slug": "removed-demo",
        "title": "Removed demo survey",
        "description": "Shows the administrative removal state.",
        "questions": [("Placeholder question?", CHOICE, ["Yes", "No"])],
        "final": "removed",
    },
]


def _build(spec, *, organization, creator, admin, now) -> None:
    fields = dict(spec.get("fields", {}))
    if "starts_in" in spec:
        fields["starts_at"] = now + spec["starts_in"]
    if "ends_in" in spec:
        fields["ends_at"] = now + spec["ends_in"]
    fields["eligible_colleges"] = list(College.objects.filter(code__in=spec.get("colleges", [])))
    # A fixed id lets later runs recognize the survey.
    survey_id = demo_survey_id(spec["slug"])
    services.create_survey(
        actor=creator,
        organization=organization,
        data={
            "id": survey_id,
            "title": spec["title"],
            "description": spec["description"],
            **fields,
        },
    )
    for prompt, qtype, options in spec["questions"]:
        services.create_question(
            actor=creator,
            survey_id=survey_id,
            data={
                "prompt": prompt,
                "question_type": qtype,
                "is_required": qtype != QuestionType.LONG_TEXT,
                "options": [{"label": o} for o in options or []],
            },
        )
    if spec.get("cover"):
        services.set_cover(
            actor=creator,
            survey_id=survey_id,
            upload=SimpleUploadedFile("demo.png", _gradient_png(), content_type="image/png"),
            alt_text="Dark green gradient",
        )
    final = spec["final"]
    if final != "draft":
        services.publish(actor=creator, survey_id=survey_id)
    if final == "closed":
        services.close(actor=creator, survey_id=survey_id)
    if final == "removed":
        services.remove(
            actor=admin,
            survey_id=survey_id,
            reason_category="OTHER",
            note="Demo data: shows the removal state.",
        )


def seed_demo_surveys(*, organization, creator, admin) -> int:
    created = 0
    now = timezone.now()
    for spec in SURVEYS:
        if Survey.objects.filter(pk=demo_survey_id(spec["slug"])).exists():
            continue
        _build(spec, organization=organization, creator=creator, admin=admin, now=now)
        created += 1
    return created
