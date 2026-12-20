"""
Module: modules.architecture.end_state

How a status change of an element, a connection, a diagram or a state machine diagram keeps the standard end-state record
(`services.withdrawal`) in step.

Responsibilities:
- `sync_overlay`: after a direct status move (the Change status menu or the status endpoint), a move to Withdrawn writes the
  overlay with the reason Retired and a move out of Withdrawn removes it, so every Withdrawn record shows its reason
  however it got there.

Design decisions:
- A move made by `services.withdrawal` itself (Withdraw, Reinstate, Restart, Archive) does not call this: that service
  writes or removes the overlay and the audit event.
- The reason of a direct move to Withdrawn is the organisation's Retired reason, the one the earlier Retired state had.

Dependencies: `services.withdrawal`, `services.withdrawal_reasons`, `modules.architecture.enums`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.architecture.enums import RecordStatus
from app.services import withdrawal
from app.services.withdrawal_reasons import REASON_RETIRED, resolve_reason


def sync_overlay(
    db: Session, actor: User, artefact_type: str, record_id: uuid.UUID, owner: withdrawal.RecordOwner, *, previous: str,
    status: RecordStatus,
) -> None:
    """Writes or removes the withdrawal overlay for a status move made outside `services.withdrawal`.

    Args:
        db: Active session (not committed).
        actor: The person moving the record.
        artefact_type: The record type.
        record_id: The record.
        owner: The record's project and organisation.
        previous: The status before the move.
        status: The status after the move.
    """
    if status == RecordStatus.WITHDRAWN and previous != RecordStatus.WITHDRAWN.value:
        withdrawal.record_withdrawal(
            db, actor, artefact_type, record_id, owner, previous_state=previous, target_state=status.value,
            previous_version_id=None, reason=resolve_reason(db, None, REASON_RETIRED), note=None,
        )
    elif previous == RecordStatus.WITHDRAWN.value and status != RecordStatus.WITHDRAWN:
        withdrawal.delete_outcomes(db, artefact_type, [record_id])
