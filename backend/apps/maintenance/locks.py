"""Cross-process mutual exclusion for maintenance (D-030), with PostgreSQL advisory locks.

``pg_try_advisory_lock`` never waits: a second worker, a manual run or a cron overlap gets
``False`` and skips instead of running the same task twice. The lock is held by the
database session, so it is released if the process dies.
"""

from __future__ import annotations

import hashlib
from contextlib import contextmanager

from django.db import connection


def _key(name: str) -> int:
    return int.from_bytes(
        hashlib.sha256(f"univox:{name}".encode()).digest()[:8], "big", signed=True
    )


@contextmanager
def advisory_lock(name: str):
    key = _key(name)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        acquired = bool(cursor.fetchone()[0])
    try:
        yield acquired
    finally:
        if acquired:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
