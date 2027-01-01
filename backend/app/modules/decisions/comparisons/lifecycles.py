"""
Module: modules.decisions.comparisons.lifecycles

The state path of an options comparison as a `LifecycleDefinition` (`services.lifecycles`).

Responsibilities:
- Build the definition from `service.ALLOWED_TRANSITIONS`, the table the moves enforce, with the formal labels.
- Say who may enter each state, for a skip of steps and for the shared Withdraw, Abandon, Reinstate and Restart.

Design decisions:
- Concluded is in force and has no gate; Approved is gated and closes the path, so a project may turn it off and use
  concluded comparisons as they are, and an organisation may require it.
- Withdrawing an approved comparison is an approval act, as for other types; withdrawing one that was only concluded is
  its editor's.
- A skip of steps may conclude a draft and never passes over Concluded, because approval is given to a stored version.

Dependencies: `service`, `labels`, `services.lifecycles`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import service
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import (
    STATE_KIND_ABANDONED,
    STATE_KIND_APPROVED,
    STATE_KIND_DRAFT,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import table_from_enum


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses a person who may not move the comparison into `state`.

    Raises:
        HTTPException: 403.
    """
    comparison = db.get(OptionsComparison, record_id)
    if comparison is None:
        return
    leaves_approval = state == "withdrawn" and comparison.status is ComparisonStatus.APPROVED
    if state == "approved" or leaves_approval:
        service.require_approver(db, user, project, comparison)
    else:
        service.require_edit(db, user, project, comparison)


def _current(db: Session, record_id: uuid.UUID) -> str | None:
    comparison = db.get(OptionsComparison, record_id)
    return None if comparison is None else comparison.status.value


def _move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
    comparison = db.get(OptionsComparison, record_id)
    if comparison is None:
        raise ValueError("The comparison does not exist.")
    service.apply_status(db, comparison, ComparisonStatus(target))


COMPARISON_LIFECYCLES: dict[str, LifecycleDefinition] = {
    COMPARISON_ARTEFACT_TYPE: LifecycleDefinition(
        label="Options comparison", path=("draft", "in_progress", "concluded", "approved"),
        transitions=table_from_enum(service.ALLOWED_TRANSITIONS), labels=COMPARISON_STATUS_LABEL,
        optional=("approved",), gated=("approved",), entry_guard=_entry_guard, unskippable=("concluded",), record_model=OptionsComparison,
        access=StateAccess(current=_current, move=_move), unapproved_counts=service.concluded_counts,
        state_kinds={
            "draft": STATE_KIND_DRAFT, "concluded": STATE_KIND_APPROVED, "approved": STATE_KIND_APPROVED,
            "withdrawn": STATE_KIND_WITHDRAWN, "abandoned": STATE_KIND_ABANDONED,
        },
    ),
}
