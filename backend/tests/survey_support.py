"""Helpers for Phase 2 survey tests."""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.organizations.models import Organization, OrganizationRepresentative
from apps.surveys import services
from apps.surveys.models import Question, QuestionOption, QuestionType, Survey

_org_seq = iter(range(1, 10_000))


def make_org(name: str | None = None) -> Organization:
    n = next(_org_seq)
    return Organization.objects.create(
        name=name or f"Test Society {n}", acronym=f"TS{n}", accreditation_reference=f"ACC-T{n}"
    )


def assign_creator(org, user, admin):
    return OrganizationRepresentative.objects.create(organization=org, user=user, assigned_by=admin)


def make_draft(org, creator, **fields) -> Survey:
    fields.setdefault("title", "Campus survey")
    return Survey.objects.create(organization=org, created_by=creator, **fields)


def add_question(survey, qtype=QuestionType.SINGLE_CHOICE, options=("Yes", "No"), **fields):
    position = survey.questions.count() + 1
    fields.setdefault("prompt", f"Question {position}?")
    if qtype == QuestionType.MULTIPLE_CHOICE:
        fields.setdefault("min_selections", 1)
    if qtype == QuestionType.SHORT_TEXT:
        fields.setdefault("text_max_length", 200)
    if qtype == QuestionType.LONG_TEXT:
        fields.setdefault("text_max_length", 2000)
    question = Question.objects.create(
        survey=survey, position=position, question_type=qtype, **fields
    )
    if qtype in (QuestionType.SINGLE_CHOICE, QuestionType.MULTIPLE_CHOICE):
        for i, label in enumerate(options, start=1):
            QuestionOption.objects.create(question=question, position=i, label=label)
    return question


def ready_draft(org, creator, **fields) -> Survey:
    survey = make_draft(org, creator, **fields)
    add_question(survey)
    return survey


def publish(survey, creator) -> Survey:
    return services.publish(actor=creator, survey_id=survey.pk)


def published(org, creator, **fields) -> Survey:
    return publish(ready_draft(org, creator, **fields), creator)


def scheduled(org, creator, *, days=2, **fields) -> Survey:
    fields.setdefault("starts_at", timezone.now() + timedelta(days=days))
    return publish(ready_draft(org, creator, **fields), creator)


def closed(org, creator, **fields) -> Survey:
    survey = published(org, creator, **fields)
    return services.close(actor=creator, survey_id=survey.pk)


def image_bytes(width=640, height=360, fmt="PNG", *, exif=None, mode="RGB") -> bytes:
    out = io.BytesIO()
    image = Image.new(mode, (width, height), (20, 90, 60))
    kwargs = {}
    if exif is not None:
        kwargs["exif"] = exif
    image.save(out, fmt, **kwargs)
    return out.getvalue()


def upload(data: bytes, content_type="image/png", name="cover.png") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type=content_type)


@dataclass
class SurveyEnv:
    admin: object
    creator: object
    org: Organization
    clients: dict
    make_user: object

    @classmethod
    def build(cls, make_user, client_for):
        admin = make_user(admin=True)
        creator = make_user()
        org = make_org()
        assign_creator(org, creator, admin)
        participant = make_user()
        clients = {
            "admin": client_for(admin),
            "creator": client_for(creator),
            "participant": client_for(participant),
            "anonymous": client_for(None),
        }
        env = cls(admin, creator, org, clients, make_user)
        env.participant = participant
        return env

    def client(self, role):
        return self.clients[role]
