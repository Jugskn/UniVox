"""Survey cover images (D-023).

The storage adapter is Django's storage API, configured as ``STORAGES["covers"]``. The
local default is a FileSystemStorage under MEDIA_ROOT/covers (Docker-mounted in
development). A cloud object store replaces it by changing that entry only, for example
``storages.backends.s3.S3Storage`` from django-storages with private ACLs: no code here
changes, because every read, write and delete goes through ``cover_storage()``.

Security:
- the client's file name is never used; names are ``<survey uuid>/<random hex>.<ext>``;
- the declared MIME type must be an allowed one and must match what Pillow detects;
- size, dimensions, pixel count and frame count are checked before the image is decoded;
- the image is re-encoded, which strips EXIF (including GPS) and any appended payload;
- nothing is served from a public media URL: ``GET /surveys/{id}/cover/`` checks access.
"""

from __future__ import annotations

import io
import re
import secrets
import warnings

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

# Pillow format name -> (MIME type, extension)
ALLOWED_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}
ALLOWED_MIME = {mime for mime, _ in ALLOWED_FORMATS.values()}
_NAME_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{32}\.(jpg|png|webp)$"
)


def cover_storage():
    return storages["covers"]


def is_safe_name(name: str) -> bool:
    return bool(name) and bool(_NAME_RE.match(name))


class ProcessedCover:
    def __init__(self, data: bytes, content_type: str, ext: str, width: int, height: int):
        self.data = data
        self.content_type = content_type
        self.ext = ext
        self.width = width
        self.height = height


def _reject(message: str, code: str = "invalid_image"):
    raise serializers.ValidationError({"image": [message]}, code=code)


def process_upload(upload) -> ProcessedCover:
    """Validate an uploaded file and return a clean re-encoded copy."""
    cfg = settings.UNIVOX_COVER
    if upload is None:
        _reject("Attach an image file in the 'image' field.", "required")
    if upload.size is None or upload.size == 0:
        _reject("The file is empty.")
    if upload.size > cfg["MAX_BYTES"]:
        _reject(f"The image must be at most {cfg['MAX_BYTES']} bytes.", "file_too_large")
    declared = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if declared not in ALLOWED_MIME:
        _reject("Only JPEG, PNG and WebP images are accepted.", "unsupported_type")

    raw = upload.read(cfg["MAX_BYTES"] + 1)
    if len(raw) > cfg["MAX_BYTES"]:
        _reject(f"The image must be at most {cfg['MAX_BYTES']} bytes.", "file_too_large")

    max_pixels = cfg["MAX_WIDTH"] * cfg["MAX_HEIGHT"]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            probe = Image.open(io.BytesIO(raw))
            fmt = probe.format
            width, height = probe.size
            if fmt not in ALLOWED_FORMATS:
                _reject("Only JPEG, PNG and WebP images are accepted.", "unsupported_type")
            if ALLOWED_FORMATS[fmt][0] != declared:
                _reject("The file content does not match its declared type.", "type_mismatch")
            if width * height > max_pixels:
                _reject("The image has too many pixels.", "image_too_large")
            if width > cfg["MAX_WIDTH"] or height > cfg["MAX_HEIGHT"]:
                _reject(
                    f"The image must be at most {cfg['MAX_WIDTH']}x{cfg['MAX_HEIGHT']} pixels.",
                    "image_too_large",
                )
            if width < cfg["MIN_WIDTH"] or height < cfg["MIN_HEIGHT"]:
                _reject(
                    f"The image must be at least {cfg['MIN_WIDTH']}x{cfg['MIN_HEIGHT']} pixels.",
                    "image_too_small",
                )
            if getattr(probe, "n_frames", 1) != 1:
                _reject("Animated images are not accepted.", "animated_image")
            probe.verify()  # structural check; the object is unusable afterwards

            image = Image.open(io.BytesIO(raw))
            image.load()
    except serializers.ValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        _reject("The file is not a readable image.")
    except (OSError, SyntaxError, ValueError):
        _reject("The file is not a readable image.")

    image = ImageOps.exif_transpose(image)
    out = io.BytesIO()
    if fmt == "JPEG":
        image.convert("RGB").save(out, "JPEG", quality=85, optimize=True)
    elif fmt == "PNG":
        mode = "RGBA" if image.mode in ("RGBA", "LA", "P") else "RGB"
        image.convert(mode).save(out, "PNG", optimize=True)
    else:
        mode = "RGBA" if image.mode in ("RGBA", "LA", "P") else "RGB"
        image.convert(mode).save(out, "WEBP", quality=85)
    content_type, ext = ALLOWED_FORMATS[fmt]
    return ProcessedCover(out.getvalue(), content_type, ext, image.width, image.height)


def save_cover(survey, cover: ProcessedCover) -> str:
    name = f"{survey.pk}/{secrets.token_hex(16)}.{cover.ext}"
    saved = cover_storage().save(name, ContentFile(cover.data))
    if saved != name:  # a storage that renames would break is_safe_name checks
        cover_storage().delete(saved)
        raise RuntimeError("Cover storage changed the generated file name.")
    return saved


def delete_cover(name: str) -> None:
    """Delete a stored cover. Refuses any name this module did not generate."""
    if not is_safe_name(name):
        return
    storage = cover_storage()
    if storage.exists(name):
        storage.delete(name)
