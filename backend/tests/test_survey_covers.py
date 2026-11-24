"""M2.4: cover-image upload validation, storage, cleanup and access control (D-023)."""

from __future__ import annotations

import io
import struct
import zlib

import pytest
from django.utils import timezone
from PIL import Image

from apps.audit.models import AuditEvent
from apps.surveys import covers, services
from apps.surveys.models import Discoverability, Survey
from tests.survey_support import (
    image_bytes,
    make_draft,
    published,
    ready_draft,
    upload,
)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/creator/surveys/"


def put_cover(
    env, survey, data, content_type="image/png", name="cover.png", role="creator", **extra
):
    return env.client(role).put(
        f"{BASE}{survey.pk}/cover/",
        {"image": upload(data, content_type, name), **extra},
        format="multipart",
    )


def stored_files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


@pytest.mark.parametrize(
    ("fmt", "mime", "ext"),
    [("PNG", "image/png", "png"), ("JPEG", "image/jpeg", "jpg"), ("WEBP", "image/webp", "webp")],
)
def test_upload_supported_formats(survey_env, _isolated_media, fmt, mime, ext):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = put_cover(
        survey_env,
        survey,
        image_bytes(fmt=fmt),
        mime,
        f"../../etc/passwd.{ext}",
        alt_text="Students at the oval",
    )
    assert res.status_code == 200, res.content
    cover = res.json()["cover"]
    assert cover["content_type"] == mime
    assert (cover["width"], cover["height"]) == (640, 360)
    assert cover["alt_text"] == "Students at the oval"
    survey.refresh_from_db()
    # The client's name (with its traversal attempt) is never used.
    assert covers.is_safe_name(survey.cover_image)
    assert survey.cover_image.startswith(f"{survey.pk}/")
    assert survey.cover_image.endswith(f".{ext}")
    assert stored_files(_isolated_media) == [survey.cover_image]
    event = AuditEvent.objects.filter(action="survey.cover_set").get()
    assert event.payload["content_type"] == mime


def test_reencoding_strips_exif(survey_env, _isolated_media):
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # Make
    exif[0x8825] = {2: (8.0, 9.0, 10.0)}  # GPS IFD
    data = image_bytes(fmt="JPEG", exif=exif.tobytes())
    assert b"SecretCam" in data
    survey = make_draft(survey_env.org, survey_env.creator)
    assert put_cover(survey_env, survey, data, "image/jpeg").status_code == 200
    survey.refresh_from_db()
    stored = (_isolated_media / survey.cover_image).read_bytes()
    assert b"SecretCam" not in stored
    assert not Image.open(io.BytesIO(stored)).getexif()


def test_appended_payload_is_dropped(survey_env, _isolated_media):
    data = image_bytes() + b"<script>alert(1)</script>"
    survey = make_draft(survey_env.org, survey_env.creator)
    assert put_cover(survey_env, survey, data).status_code == 200
    survey.refresh_from_db()
    assert b"<script>" not in (_isolated_media / survey.cover_image).read_bytes()


def _png_header_only(width, height) -> bytes:
    """A PNG whose header claims huge dimensions (decompression-bomb shape)."""

    def chunk(kind, body):
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"\x00"))
        + chunk(b"IEND", b"")
    )


def _animated_webp() -> bytes:
    frames = [Image.new("RGB", (400, 300), c) for c in ((255, 0, 0), (0, 255, 0))]
    out = io.BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:], duration=100)
    return out.getvalue()


EXPECTED = {
    "invalid_image": "readable image",
    "unsupported_type": "Only JPEG, PNG and WebP",
    "type_mismatch": "does not match",
    "image_too_small": "at least",
    "image_too_large": "at most",
    "bomb": "readable image",  # Pillow refuses to open it: decompression-bomb guard
    "too_many_pixels": "too many pixels",
    "animated_image": "Animated",
    "empty": "empty",
}


@pytest.mark.parametrize(
    ("data", "mime", "reason"),
    [
        (b"", "image/png", "empty"),
        (b"not an image at all", "image/png", "invalid_image"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml", "unsupported_type"),
        (b"GIF89a" + b"\x00" * 100, "image/gif", "unsupported_type"),
        (image_bytes(fmt="PNG"), "image/jpeg", "type_mismatch"),
        (image_bytes(fmt="GIF"), "image/png", "unsupported_type"),
        (image_bytes(100, 100), "image/png", "image_too_small"),
        (image_bytes(5000, 200), "image/png", "image_too_large"),
        (_png_header_only(60000, 60000), "image/png", "bomb"),
        (_png_header_only(4096, 4097), "image/png", "too_many_pixels"),
        (_animated_webp(), "image/webp", "animated_image"),
        (image_bytes()[:200], "image/png", "invalid_image"),
    ],
    ids=[
        "empty",
        "garbage",
        "svg",
        "gif-declared",
        "png-declared-jpeg",
        "gif-declared-png",
        "too-small",
        "too-wide",
        "bomb-header",
        "too-tall-header",
        "animated",
        "truncated",
    ],
)
def test_rejects_bad_uploads(survey_env, _isolated_media, data, mime, reason):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = put_cover(survey_env, survey, data, mime)
    assert res.status_code == 400, res.content
    error = res.json()["error"]
    assert error["code"] == "validation_error"
    assert "image" in error["details"]
    message = str(error["details"]["image"])
    assert EXPECTED[reason] in message, message
    survey.refresh_from_db()
    assert survey.cover_image == ""
    assert stored_files(_isolated_media) == []


def test_file_size_limit(survey_env, settings, _isolated_media):
    settings.UNIVOX_COVER = {**settings.UNIVOX_COVER, "MAX_BYTES": 2000}
    survey = make_draft(survey_env.org, survey_env.creator)
    noisy = Image.effect_noise((640, 360), 100).convert("RGB")
    out = io.BytesIO()
    noisy.save(out, "PNG")
    res = put_cover(survey_env, survey, out.getvalue())
    assert res.status_code == 400
    assert stored_files(_isolated_media) == []


def test_cover_limit_fits_under_the_request_cap(settings):
    assert settings.UNIVOX_COVER["MAX_BYTES"] < settings.UNIVOX_MAX_REQUEST_BYTES


def test_oversized_request_body_is_still_refused_first(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    res = survey_env.client("creator").put(
        f"{BASE}{survey.pk}/cover/",
        {"image": upload(b"\x00" * (3 * 1024 * 1024))},
        format="multipart",
    )
    assert res.status_code == 413


def test_replace_and_remove_clean_up_files(
    survey_env, _isolated_media, django_capture_on_commit_callbacks
):
    survey = make_draft(survey_env.org, survey_env.creator)
    with django_capture_on_commit_callbacks(execute=True):
        put_cover(survey_env, survey, image_bytes())
    survey.refresh_from_db()
    first = survey.cover_image
    with django_capture_on_commit_callbacks(execute=True):
        put_cover(survey_env, survey, image_bytes(800, 450))
    survey.refresh_from_db()
    assert survey.cover_image != first
    assert stored_files(_isolated_media) == [survey.cover_image]
    with django_capture_on_commit_callbacks(execute=True):
        res = survey_env.client("creator").delete(f"{BASE}{survey.pk}/cover/")
    assert res.status_code == 200
    assert res.json()["cover"] is None
    assert stored_files(_isolated_media) == []
    assert AuditEvent.objects.filter(action="survey.cover_removed").count() == 1


def test_deleting_a_draft_deletes_its_cover(
    survey_env, _isolated_media, django_capture_on_commit_callbacks
):
    survey = make_draft(survey_env.org, survey_env.creator)
    with django_capture_on_commit_callbacks(execute=True):
        put_cover(survey_env, survey, image_bytes())
        survey_env.client("creator").delete(f"{BASE}{survey.pk}/")
    assert stored_files(_isolated_media) == []


def test_cover_can_change_after_publication(survey_env):
    survey = published(survey_env.org, survey_env.creator)
    assert put_cover(survey_env, survey, image_bytes()).status_code == 200


def test_only_the_organization_can_upload(survey_env):
    survey = make_draft(survey_env.org, survey_env.creator)
    assert put_cover(survey_env, survey, image_bytes(), role="participant").status_code == 403
    assert put_cover(survey_env, survey, image_bytes(), role="admin").status_code == 403
    assert put_cover(survey_env, survey, image_bytes(), role="anonymous").status_code == 401


def test_delete_cover_refuses_unsafe_names(_isolated_media):
    _isolated_media.mkdir(parents=True, exist_ok=True)
    victim = _isolated_media / "keep.txt"
    victim.write_text("x")
    for name in ("../keep.txt", "keep.txt", "/etc/passwd", "", "a/../../keep.txt"):
        covers.delete_cover(name)
    assert victim.exists()


# --- Serving covers ---------------------------------------------------------------------


def _with_cover(env, survey):
    put_cover(env, survey, image_bytes())
    return Survey.objects.get(pk=survey.pk)


def test_public_cover_is_served_with_safe_headers(survey_env):
    survey = _with_cover(survey_env, published(survey_env.org, survey_env.creator))
    listing = survey_env.client("anonymous").get("/api/v1/surveys/").json()
    url = listing["results"][0]["cover"]["url"]
    assert url.startswith("http://testserver/api/v1/surveys/")
    res = survey_env.client("anonymous").get(url)
    assert res.status_code == 200
    assert res["Content-Type"] == "image/png"
    assert res["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in res["Content-Security-Policy"]
    body = b"".join(res.streaming_content)
    assert Image.open(io.BytesIO(body)).size == (640, 360)
    assert survey.cover_image


def test_draft_cover_is_private_to_the_organization(survey_env):
    survey = _with_cover(survey_env, ready_draft(survey_env.org, survey_env.creator))
    url = f"/api/v1/surveys/{survey.pk}/cover/"
    assert survey_env.client("anonymous").get(url).status_code == 404
    assert survey_env.client("participant").get(url).status_code == 404
    assert survey_env.client("creator").get(url).status_code == 200
    assert survey_env.client("admin").get(url).status_code == 200


def test_restricted_cover_follows_discovery(survey_env, make_user):
    survey = _with_cover(
        survey_env,
        published(
            survey_env.org,
            survey_env.creator,
            discoverability=Discoverability.ELIGIBLE_ONLY,
            open_to_students=False,
        ),
    )
    url = f"/api/v1/surveys/{survey.pk}/cover/"
    assert survey_env.client("participant").get(url).status_code == 404  # a student
    assert survey_env.client("anonymous").get(url).status_code == 404


def test_removed_survey_cover_is_hidden(survey_env):
    survey = _with_cover(survey_env, published(survey_env.org, survey_env.creator))
    services.remove(actor=survey_env.admin, survey_id=survey.pk, reason_category="SPAM", note="x")
    url = f"/api/v1/surveys/{survey.pk}/cover/"
    assert survey_env.client("anonymous").get(url).status_code == 404
    assert survey_env.client("admin").get(url).status_code == 200


def test_missing_or_tampered_file_is_not_found(survey_env, _isolated_media):
    survey = _with_cover(survey_env, published(survey_env.org, survey_env.creator))
    (_isolated_media / survey.cover_image).unlink()
    url = f"/api/v1/surveys/{survey.pk}/cover/"
    assert survey_env.client("anonymous").get(url).status_code == 404
    Survey.objects.filter(pk=survey.pk).update(cover_image="../../config/settings/base.py")
    assert survey_env.client("anonymous").get(url).status_code == 404
    assert (
        survey_env.client("anonymous")
        .get(f"/api/v1/surveys/{survey.pk}/cover/?v={timezone.now().timestamp()}")
        .status_code
        == 404
    )


def test_deploy_check_flags_local_cover_storage(settings):
    from apps.surveys.checks import cover_storage_is_not_local

    assert [m.id for m in cover_storage_is_not_local()] == ["univox.W001"]
    settings.STORAGES = {
        **settings.STORAGES,
        "covers": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {}},
    }
    assert cover_storage_is_not_local() == []
