"""CSV import of membership records (M1.3).

- Upload limits: size, row count, ``.csv`` name, text content type, UTF-8 (BOM allowed),
  no NUL bytes.
- Every row is validated by the same serializer the CRUD API uses. Malformed rows are
  reported (row number, field errors) and skipped, never applied silently.
- Idempotent upsert keyed by institutional email: importing the same file twice reports
  every row as unchanged the second time.
- Formula-injection safe: free-text cells starting with = + - @ or a control character are
  rejected, and values echoed in the error report are neutralized with a leading quote.
- Dry run (the default) validates and counts without writing anything.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from rest_framework import serializers

from apps.accounts.emails import normalize_email

from .eligibility import link_record_to_user
from .models import MembershipRecord, MembershipStatus
from .serializers import FORMULA_PREFIXES, MembershipRecordSerializer

REQUIRED_COLUMNS = {"institutional_email", "full_name", "member_type", "college_code"}
OPTIONAL_COLUMNS = {"institutional_id", "year_level", "status"}
ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "text/plain",
    "application/vnd.ms-excel",  # what Windows browsers send for .csv
}
MAX_REPORTED_ERRORS = 200
COMPARED_FIELDS = [
    "institutional_id",
    "full_name",
    "member_type",
    "college",
    "year_level",
    "status",
]


class ImportFileError(serializers.ValidationError):
    """The file as a whole is unusable (nothing is processed)."""


def safe_echo(value: str) -> str:
    value = (value or "")[:254]
    return f"'{value}" if value.startswith(FORMULA_PREFIXES) else value


@dataclass
class ImportResult:
    dry_run: bool
    total_rows: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: int = 0
    errors: list[dict] = field(default_factory=list)
    errors_truncated: bool = False
    sha256: str = ""

    def add_error(self, row: int, email: str, errors: dict) -> None:
        self.rejected += 1
        if len(self.errors) >= MAX_REPORTED_ERRORS:
            self.errors_truncated = True
            return
        self.errors.append(
            {
                "row": row,
                "institutional_email": safe_echo(email),
                "errors": {
                    key: [str(m) for m in (msgs if isinstance(msgs, list) else [msgs])]
                    for key, msgs in errors.items()
                },
            }
        )

    def as_dict(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "total_rows": self.total_rows,
            "created": self.created,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "rejected": self.rejected,
            "errors": self.errors,
            "errors_truncated": self.errors_truncated,
        }


def _read_upload(upload) -> tuple[str, str]:
    limits = settings.UNIVOX_CSV_IMPORT
    name = (upload.name or "").lower()
    if not name.endswith(".csv"):
        raise ImportFileError({"file": ["Upload a .csv file."]}, code="invalid_file_type")
    content_type = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
        raise ImportFileError({"file": ["Upload a CSV (text) file."]}, code="invalid_file_type")
    if upload.size > limits["MAX_BYTES"]:
        raise ImportFileError(
            {"file": [f"The file exceeds {limits['MAX_BYTES']} bytes."]}, code="file_too_large"
        )
    raw = upload.read(limits["MAX_BYTES"] + 1)
    if len(raw) > limits["MAX_BYTES"]:
        raise ImportFileError({"file": ["The file is too large."]}, code="file_too_large")
    if b"\x00" in raw:
        raise ImportFileError({"file": ["The file is not a text CSV."]}, code="invalid_file_type")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileError({"file": ["The file must be UTF-8 encoded."]}) from exc
    return text, hashlib.sha256(raw).hexdigest()


def _row_to_payload(row: dict) -> dict:
    payload = {
        "institutional_email": row.get("institutional_email", ""),
        "full_name": row.get("full_name", ""),
        "member_type": (row.get("member_type") or "").strip().upper(),
        "college": (row.get("college_code") or "").strip().upper(),
        "institutional_id": row.get("institutional_id") or None,
        "status": (row.get("status") or MembershipStatus.ACTIVE).strip().upper(),
    }
    year = (row.get("year_level") or "").strip()
    payload["year_level"] = year if year else None
    return payload


def run_import(upload, *, dry_run: bool) -> ImportResult:
    text, digest = _read_upload(upload)
    result = ImportResult(dry_run=dry_run, sha256=digest)
    reader = csv.DictReader(io.StringIO(text, newline=""))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = REQUIRED_COLUMNS - set(headers)
    unknown = set(headers) - REQUIRED_COLUMNS - OPTIONAL_COLUMNS
    if missing or unknown or len(headers) != len(set(headers)):
        details = []
        if missing:
            details.append(f"Missing columns: {', '.join(sorted(missing))}.")
        if unknown:
            details.append(f"Unknown columns: {', '.join(sorted(safe_echo(u) for u in unknown))}.")
        if len(headers) != len(set(headers)):
            details.append("Duplicate column names.")
        raise ImportFileError({"file": details}, code="invalid_header")
    reader.fieldnames = headers

    max_rows = settings.UNIVOX_CSV_IMPORT["MAX_ROWS"]
    seen_emails: dict[str, int] = {}
    seen_ids: dict[str, int] = {}
    with transaction.atomic():
        for index, raw_row in enumerate(reader, start=2):  # row 1 is the header
            result.total_rows += 1
            if result.total_rows > max_rows:
                raise ImportFileError(
                    {"file": [f"The file has more than {max_rows} data rows."]},
                    code="too_many_rows",
                )
            if None in raw_row:  # more cells than headers
                result.add_error(
                    index,
                    raw_row.get("institutional_email", ""),
                    {"row": ["The row has more cells than the header."]},
                )
                continue
            row = {k: (v or "").strip() for k, v in raw_row.items()}
            email = normalize_email(row.get("institutional_email", ""))
            if email in seen_emails:
                result.add_error(
                    index,
                    email,
                    {"institutional_email": [f"Duplicate of row {seen_emails[email]}."]},
                )
                continue
            seen_emails[email] = index
            inst_id = row.get("institutional_id") or ""
            if inst_id and inst_id in seen_ids:
                result.add_error(
                    index, email, {"institutional_id": [f"Duplicate of row {seen_ids[inst_id]}."]}
                )
                continue
            if inst_id:
                seen_ids[inst_id] = index

            existing = (
                MembershipRecord.objects.select_for_update()
                .filter(institutional_email=email)
                .first()
            )
            serializer = MembershipRecordSerializer(instance=existing, data=_row_to_payload(row))
            if not serializer.is_valid():
                result.add_error(index, email, serializer.errors)
                continue

            if existing is None:
                result.created += 1
                if not dry_run:
                    link_record_to_user(serializer.save())
                continue
            data = serializer.validated_data
            if all(
                getattr(existing, f) == data.get(f, getattr(existing, f)) for f in COMPARED_FIELDS
            ):
                result.unchanged += 1
                continue
            result.updated += 1
            if not dry_run:
                serializer.save()
        if dry_run:
            transaction.set_rollback(True)
    return result
