"""
Module: modules.architecture.end_state

How a status change of an element, a connection, a diagram or a state machine diagram keeps the standard end-state record
(`services.withdrawal`) in step.

Responsibilities:
- `sync_overlay`: after a direct status move (the Change status menu or the status endpoint), a move to Withdrawn writes the
  overlay with the reason Retired, a move to Abandoned writes it with the reason Other, and a move out of either removes
  it, so every ended record shows its reason however it got there.

Design decisions:
- A move made by `services.withdrawal` itself (Withdraw, Abandon, Reinstate, Restart, Archive) does not call this: that service
  writes or removes the overlay and the audit event.
- The reason of a direct move is the organisation's Retired (Withdrawn) or Other (Abandoned) reason.

Dependencies: `services.withdrawal`, `services.end_reasons`, `modules.architecture.enums`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.architecture.enums import RecordStatus
from app.modules.registry import STATE_KIND_ABANDONED, STATE_KIND_WITHDRAWN
from app.services import withdrawal
from app.services.end_reasons import REASON_OTHER, REASON_RETIRED, resolve_reason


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
    ended = (RecordStatus.WITHDRAWN.value, RecordStatus.ABANDONED.value)
    if status.value in ended and previous not in ended:
        end_kind = STATE_KIND_ABANDONED if status == RecordStatus.ABANDONED else STATE_KIND_WITHDRAWN
        kind = REASON_OTHER if status == RecordStatus.ABANDONED else REASON_RETIRED
        write = withdrawal.record_abandonment if status == RecordStatus.ABANDONED else withdrawal.record_withdrawal
        write(
            db, actor, artefact_type, record_id, owner, previous_state=previous, target_state=status.value,
            previous_version_id=None, note=None,
            reason=resolve_reason(
                db, None, kind, end_kind, organization_id=owner.organization_id, project_id=owner.project_id,
            ),
        )
    elif previous in ended and status.value not in ended:
        withdrawal.delete_outcomes(db, artefact_type, [record_id])
