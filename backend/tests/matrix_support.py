"""Role fixtures and objects for the permission matrix."""

from apps.organizations.models import (
    AccreditationRequest,
    Organization,
    OrganizationRepresentative,
)


def make_creator(make_user, admin):
    """A verified member holding an active creator assignment."""
    creator = make_user()
    organization = Organization.objects.create(
        name="Matrix Society", acronym="MS", accreditation_reference="ACC-MATRIX"
    )
    OrganizationRepresentative.objects.create(
        organization=organization, user=creator, assigned_by=admin
    )
    return creator, organization


def extra_objects(people) -> dict:
    """Objects owned by the participant, so every role sees the same ids."""
    pending = AccreditationRequest.objects.create(
        proposed_name="Pending Guild",
        reference_number="ACC-PENDING",
        requested_by=people["participant"],
    )
    rep = OrganizationRepresentative.objects.get(user=people["creator"])
    return {
        "org": people["organization"].pk,
        "pending": pending.pk,
        "rep": rep.pk,
        **survey_objects(people),
    }


def survey_objects(people) -> dict:
    """A draft with a question, a live public survey and a removal record, all owned by
    the creator's organization."""
    from apps.surveys import services
    from tests.survey_support import add_question, make_draft, published

    org, creator = people["organization"], people["creator"]
    draft = make_draft(org, creator, title="Matrix draft")
    question = add_question(draft)
    live = published(org, creator, title="Matrix live")
    gone = published(org, creator, title="Matrix removed")
    services.remove(actor=people["admin"], survey_id=gone.pk, reason_category="SPAM", note="m")
    return {
        "draft": draft.pk,
        "question": question.pk,
        "live": live.pk,
        "removed": gone.pk,
        "removal": gone.removal.pk,
    }
