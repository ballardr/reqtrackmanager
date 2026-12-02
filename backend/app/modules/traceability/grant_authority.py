"""
Module: modules.traceability.grant_authority

The organisation's choice of whether a person may widen a required group only where they could grant its roles
themselves. Off unless an organisation administrator switches it on.

Responsibilities:
- Read and set the choice, writing one audit event with the values before and after.
- Answer the `ManagedGroupProvider.authority_checked` question core asks before a change.

Design decisions:
- Who counts as able to grant a role, and which changes widen a requirement, are core
  (`services.managed_grants.grant_authority`); this file only holds the choice.
- Switching the check on withdraws nothing already granted.
- Only a signed-in organisation administrator changes the choice (the route's gate), and a bundle import can switch it
  on but never off.

Dependencies: `modules.traceability.models`, `services.audit`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.traceability.models import GovernanceGrantAuthoritySetting
from app.services.audit import change_detail, log_event

AUDIT_ENTITY_TYPE = "governance_grant_authority"


def _row(db: Session, organization_id: uuid.UUID) -> GovernanceGrantAuthoritySetting | None:
    return db.scalar(
        select(GovernanceGrantAuthoritySetting).where(GovernanceGrantAuthoritySetting.organization_id == organization_id)
    )


def is_required(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation checks a person's right to grant the roles of a required group."""
    row = _row(db, organization_id)
    return row is not None and row.required


def set_required(db: Session, *, organization_id: uuid.UUID, required: bool, actor_id: uuid.UUID) -> None:
    """Switches the check on or off (flushed, not committed). Setting the current value records nothing.

    Args:
        db: Active session.
        organization_id: The organisation.
        required: Whether the check is made.
        actor_id: The acting user.
    """
    row = _row(db, organization_id)
    before = row is not None and row.required
    if before == required:
        return
    if row is None:
        db.add(GovernanceGrantAuthoritySetting(organization_id=organization_id, required=required))
    else:
        row.required = required
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=organization_id, action="updated", actor_id=actor_id,
        organization_id=organization_id, detail=change_detail({"required": before}, {"required": required}),
    )
    db.flush()
