"""
Module: modules.decisions.lifecycles

The module's state paths. The options comparison's comes from `comparisons.lifecycles`; the Decision's is a
`LifecycleDefinition`, so a project can turn off Under review and an
organisation can require them (`services.lifecycles`).

Responsibilities:
- Build the definition from the transition table `service.transition` enforces (one source) with the formal labels.
- Declare Under review optional and Approved gated: turning the review step off leaves Draft to
  Approved behind the approver's permission and comment.
- Check, for a skip of steps, that the person may enter each step passed over as the Decision's own move endpoints
  require (`_entry_guard`).

Dependencies: `service`, `labels`, `services.lifecycles`, `project_router.workflow` (the endpoints' own checks).
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.decisions import service as s
from app.modules.decisions.comparisons.lifecycles import COMPARISON_LIFECYCLES
from app.modules.decisions.enums import DecisionStatus
from app.modules.decisions.labels import DECISION_STATUS_LABEL
from app.modules.decisions.models import Decision
from app.modules.registry import (
    STATE_KIND_ABANDONED,
    STATE_KIND_APPROVED,
    STATE_KIND_DRAFT,
    STATE_KIND_REJECTED,
    STATE_KIND_UNDER_REVIEW,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import table_from_enum


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the Decision into `state`: the owner or an editor may propose and submit
    for review, the approver permission is needed for approval and for withdrawal.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    from app.modules.decisions.models import Decision
    from app.modules.decisions.project_router import workflow

    decision = db.get(Decision, record_id)
    if decision is None:
        return
    if state in ("approved", "withdrawn"):
        workflow._require_approve_permission_for_decision(db, user, project.id, decision)
    else:
        workflow._require_owner_of_decision_or_role(db, user, project, decision)


def _access() -> StateAccess:
    """The `StateAccess` of a Decision: its status is a column on the record, moved by `service.apply_status`."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        decision = db.get(Decision, record_id)
        return None if decision is None else decision.status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        decision = db.get(Decision, record_id)
        if decision is None:
            raise ValueError("The Decision does not exist.")
        s.apply_status(db, decision, DecisionStatus(target))

    return StateAccess(current=current, move=move)


LIFECYCLES: dict[str, LifecycleDefinition] = {
    **COMPARISON_LIFECYCLES,
    s.DECISION_ARTEFACT_TYPE: LifecycleDefinition(
        label="Decision", path=("draft", "under_review", "approved"),
        transitions=table_from_enum(s._ALLOWED_TRANSITIONS), labels=DECISION_STATUS_LABEL,
        optional=("under_review",), gated=("approved",), entry_guard=_entry_guard,
        record_model=Decision, refusal_states=("rejected",), access=_access(),
        state_kinds={
            "draft": STATE_KIND_DRAFT, "under_review": STATE_KIND_UNDER_REVIEW, "approved": STATE_KIND_APPROVED,
            "withdrawn": STATE_KIND_WITHDRAWN, "rejected": STATE_KIND_REJECTED, "abandoned": STATE_KIND_ABANDONED,
        },
    ),
}
