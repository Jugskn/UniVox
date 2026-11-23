"""Hooks for survey-dependent privacy rules, completed in Phase 3.

``account_withdrawn`` is sent inside the withdrawal transaction, before the account's PII
is removed, with ``user`` and ``participation_guard``. Phase 3 receivers will:

- exclude the member's answers from surveys that are still active (D-012);
- keep the guard on surveys the member took part in, so re-registration cannot vote twice;
- apply the D-027 policy for surveys that already closed (pending owner decision).

A receiver that raises aborts the withdrawal, so receivers must be transactional.
"""

from django.dispatch import Signal

account_withdrawn = Signal()
