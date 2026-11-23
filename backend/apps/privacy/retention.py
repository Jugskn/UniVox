"""Retention policy (D-013, provisional academic MVP policy, not official CMU policy).

Values come from settings.UNIVOX_RETENTION, which reads environment overrides. Cleanup
happens only through the ``retention_cleanup`` management command, never at startup.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings


@dataclass(frozen=True)
class RetentionPolicy:
    audit_events: timedelta
    unverified_accounts: timedelta
    expired_otps: timedelta
    # Survey-dependent rules; enforced once Phase 2/3 data exists.
    participation_records_after_close: timedelta
    raw_text_after_close: timedelta
    reporter_identity_after_resolution: timedelta
    inactive_drafts: timedelta
    closed_survey_archive_years: int

    @classmethod
    def current(cls) -> RetentionPolicy:
        cfg = settings.UNIVOX_RETENTION
        return cls(
            audit_events=timedelta(days=cfg["AUDIT_EVENTS_DAYS"]),
            unverified_accounts=timedelta(days=cfg["UNVERIFIED_ACCOUNTS_DAYS"]),
            expired_otps=timedelta(hours=cfg["EXPIRED_OTP_HOURS"]),
            participation_records_after_close=timedelta(
                days=cfg["PARTICIPATION_RECORDS_DAYS_AFTER_CLOSE"]
            ),
            raw_text_after_close=timedelta(days=cfg["RAW_TEXT_RESPONSES_DAYS_AFTER_CLOSE"]),
            reporter_identity_after_resolution=timedelta(
                days=cfg["REPORTER_IDENTITY_DAYS_AFTER_RESOLUTION"]
            ),
            inactive_drafts=timedelta(days=cfg["INACTIVE_DRAFTS_DAYS"]),
            closed_survey_archive_years=cfg["CLOSED_SURVEY_ARCHIVE_YEARS"],
        )
