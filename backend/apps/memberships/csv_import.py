"""CSV import of membership records (M1.3).

- Upload limits: size, row count, ``.csv`` name, text content type, UTF-8 (BOM allowed),
  no NUL bytes.
- Every row is validated by the same serializer the CRUD API uses. Malformed rows are
  reported (row number, field errors) and skipped, never applied silently.
- Keyed by institutional email and additive (D-051): new rows are created, identical rows
  skipped, rows that differ from a stored record are flagged and applied only when the
  administrator confirms updates. Records missing from a file are never touched, and
  importing the same file twice reports every row as unchanged the second time.
- Identity conflicts (an email or university ID held by another record, a changed ID,
  duplicates inside the file) are reported separately from invalid rows and never applied.
- Formula-injection safe: free-text cells starting with = + - @ or a control character are
  rejected, and values echoed in the error report are neutralized with a leading quote.
- Dry run (the default) validates and counts without writing anything. Confirming
  re-reads and re-validates the file against the current database (optionally pinned to
  the previewed file's SHA-256), so a stale preview cannot bypass any rule.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework import serializers

from apps.accounts.emails import normalize_email
from apps.common.exceptions import ConflictError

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
MAX_REPORTED_ROWS = 500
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
    apply_updates: bool = False
    total_rows: int = 0
    created: int = 0
    updated: int = 0  # differing rows applied (or, in a preview, that would be)
    skipped_updates: int = 0  # differing rows left alone because updates were not confirmed
    unchanged: int = 0
    rejected: int = 0  # invalid rows
    conflicts: int = 0
    errors: list[dict] = field(default_factory=list)
    errors_truncated: bool = False
    rows: list[dict] = field(default_factory=list)
    rows_truncated: bool = False
    sha256: str = ""

    def _report(self, entry: dict) -> None:
        if len(self.rows) >= MAX_REPORTED_ROWS:
            self.rows_truncated = True
        else:
            self.rows.append(entry)

    @staticmethod
    def _messages(errors: dict) -> dict:
        return {
            key: [str(m) for m in (msgs if isinstance(msgs, list) else [msgs])]
            for key, msgs in errors.items()
        }

    def _problem(self, row: int, email: str, errors: dict, outcome: str) -> None:
        entry = {
            "row": row,
            "institutional_email": safe_echo(email),
            "outcome": outcome,
            "errors": self._messages(errors),
        }
        if len(self.errors) >= MAX_REPORTED_ERRORS:
            self.errors_truncated = True
        else:
            self.errors.append(entry)
        self._report(entry)

    def add_error(self, row: int, email: str, errors: dict) -> None:
        self.rejected += 1
        self._problem(row, email, errors, Outcome.INVALID)

    def add_conflict(self, row: int, email: str, errors: dict) -> None:
        self.conflicts += 1
        self._problem(row, email, errors, Outcome.CONFLICT)

    def add_row(self, row: int, email: str, outcome: str, changes: dict | None = None) -> None:
        if outcome == Outcome.NEW:
            self.created += 1
        elif self.apply_updates:
            self.updated += 1
        else:
            self.skipped_updates += 1
        entry = {"row": row, "institutional_email": safe_echo(email), "outcome": outcome}
        if changes:
            entry["changes"] = {
                k: {"from": _echo_value(v["from"]), "to": _echo_value(v["to"])}
                for k, v in changes.items()
            }
        self._report(entry)

    def as_dict(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "apply_updates": self.apply_updates,
            "sha256": self.sha256,
            "total_rows": self.total_rows,
            "created": self.created,
            "updated": self.updated,
            "skipped_updates": self.skipped_updates,
            "unchanged": self.unchanged,
            "rejected": self.rejected,
            "conflicts": self.conflicts,
            "errors": self.errors,
            "errors_truncated": self.errors_truncated,
            "rows": self.rows,
            "rows_truncated": self.rows_truncated,
        }


def _echo_value(value):
    return safe_echo(value) if isinstance(value, str) else value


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


class Outcome:
    NEW = "NEW"
    UNCHANGED = "UNCHANGED"
    UPDATE = "UPDATE"  # differs from the stored record; applied only with apply_updates
    INVALID = "INVALID"
    CONFLICT = "CONFLICT"


class StalePreview(ConflictError):
    default_code = "import_file_changed"
    default_detail = "The file differs from the one you previewed. Preview it again."


class ConcurrentImport(ConflictError):
    default_code = "import_conflict"
    default_detail = (
        "Membership records changed while the import ran. Nothing was saved; preview again."
    )


def _display(field_name: str, value) -> str | int | None:
    if field_name == "college":
        return getattr(value, "code", value)
    return value


def run_import(
    upload, *, dry_run: bool, apply_updates: bool = False, expected_sha256: str = ""
) -> ImportResult:
    """D-051: additive import. New rows are created; identical rows are skipped; rows that
    differ from a stored record are reported as UPDATE and applied only when the
    administrator confirms with ``apply_updates``. Nothing absent from the file is touched.
    A blank or missing status never changes a stored record's status, so an inactive member
    is reactivated only by an explicit ACTIVE cell, shown in the preview and confirmed."""
    text, digest = _read_upload(upload)
    if expected_sha256 and expected_sha256 != digest:
        raise StalePreview()
    result = ImportResult(dry_run=dry_run, apply_updates=apply_updates, sha256=digest)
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
    try:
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
                if email and email in seen_emails:
                    result.add_conflict(
                        index,
                        email,
                        {"institutional_email": [f"Duplicate of row {seen_emails[email]}."]},
                    )
                    continue
                seen_emails[email] = index
                inst_id = row.get("institutional_id") or ""
                if inst_id and inst_id in seen_ids:
                    result.add_conflict(
                        index,
                        email,
                        {"institutional_id": [f"Duplicate of row {seen_ids[inst_id]}."]},
                    )
                    continue
                if inst_id:
                    seen_ids[inst_id] = index

                existing = (
                    MembershipRecord.objects.select_for_update()
                    .select_related("college")
                    .filter(institutional_email=email)
                    .first()
                )
                payload = _row_to_payload(row)
                if existing is not None and not row.get("status"):
                    payload["status"] = existing.status  # absent status: keep the stored one
                serializer = MembershipRecordSerializer(instance=existing, data=payload)
                if not serializer.is_valid():
                    errors = serializer.errors
                    if _is_identity_conflict(errors):
                        result.add_conflict(index, email, errors)
                    else:
                        result.add_error(index, email, errors)
                    continue

                if existing is None:
                    result.add_row(index, email, Outcome.NEW)
                    if not dry_run:
                        link_record_to_user(serializer.save())
                    continue

                data = serializer.validated_data
                changes = {
                    f: {
                        "from": _display(f, getattr(existing, f)),
                        "to": _display(f, data.get(f, getattr(existing, f))),
                    }
                    for f in COMPARED_FIELDS
                    if getattr(existing, f) != data.get(f, getattr(existing, f))
                }
                if not changes:
                    result.unchanged += 1
                    continue
                if "institutional_id" in changes and existing.institutional_id:
                    # Never silently replace a university ID: edit the record by hand.
                    result.add_conflict(
                        index,
                        email,
                        {
                            "institutional_id": [
                                "Differs from the stored ID. Correct it manually on the record."
                            ]
                        },
                    )
                    continue
                result.add_row(index, email, Outcome.UPDATE, changes=changes)
                if apply_updates and not dry_run:
                    serializer.save()
                    link_record_to_user(existing)
            if dry_run:
                transaction.set_rollback(True)
    except IntegrityError as exc:  # another import or edit won a race on a unique field
        raise ConcurrentImport() from exc
    return result


def _is_identity_conflict(errors: dict) -> bool:
    """An email or ID already held by another record, or an attempt to change identity."""
    for field_name in ("institutional_email", "institutional_id"):
        for message in errors.get(field_name, []):
            text = str(message)
            if "already exists" in text or "cannot change" in text:
                return True
    return False
