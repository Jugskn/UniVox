"""Lifecycle hook for Phase 3.

``survey_transitioned`` is sent inside the transaction of every persisted lifecycle change
(publish, unschedule, activation, closure, removal, revocation effects), with the locked
``survey`` and its ``previous`` and ``current`` status. Receivers:

- ``apps.responses`` freezes the aggregate snapshot when a survey stops accepting
  responses (D-027);
- ``apps.realtime`` notifies WebSocket subscribers after the transaction commits.

A receiver that raises aborts the transition, so receivers must be transactional.
"""

from django.dispatch import Signal

survey_transitioned = Signal()
