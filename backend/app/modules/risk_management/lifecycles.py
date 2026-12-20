"""
Module: modules.risk_management.lifecycles

The Risk state path as a `LifecycleDefinition`, so a project can turn off the treatment steps and an organisation can
require them (`services.lifecycles`).

Responsibilities:
- Build the definition from `service.RISK_ALLOWED_TRANSITIONS` (one source) with the formal labels.
- Declare Treatment planned and Treatment in progress optional. Assessed stays on the path because it carries the
  rating the rest of the lifecycle reads; the checks of a state a move passes over still run
  (`service.transition_risk`), so turning a step off never removes an owner, a strategy or a rating requirement.
- Declare Accepted gated (its own role and acceptance criteria).

Dependencies: `service`, `labels`, `services.lifecycles`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_COMPLETED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.modules.risk_management import service as s
from app.modules.risk_management.enums import RiskStatus
from app.modules.risk_management.labels import RISK_STATUS_LABEL
from app.modules.risk_management.models import Risk
from app.modules.risk_management.ratings import load_rating_context
from app.services.lifecycles import table_from_enum
from app.services.rbac import lock_row_for_update


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move a Risk into `state`: every step of the main path needs the Risk Manager
    role (Accepted, which needs the acceptor role, is gated and never passed over).

    Raises:
        HTTPException: 403 when the person lacks the role.
    """
    from app.modules.risk_management import _shared

    _shared.require_risk_manage(db, user, project)


def _access() -> StateAccess:
    """The `StateAccess` of a Risk: its status is on the current version and moves through `service.transition_risk`, which
    builds the new version and runs the guards of every state a move passes over."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        return None if db.get(Risk, record_id) is None else s.get_current_risk_version(db, record_id).status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        risk = db.get(Risk, record_id)
        project = None if risk is None else db.get(Project, risk.project_id)
        if risk is None or project is None:
            raise ValueError("The risk does not exist.")
        lock_row_for_update(db, Risk, record_id)
        s.transition_risk(
            db, risk, s.get_current_risk_version(db, record_id), RiskStatus(target), user, load_rating_context(db, project),
            comment=note or "",
        )

    def version_id(db: Session, record_id: uuid.UUID) -> uuid.UUID:
        return s.get_current_risk_version(db, record_id).id

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        risk = db.get(Risk, record_id)
        return risk is not None and risk.is_archived

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        risk = db.get(Risk, record_id)
        if risk is None:
            return
        if archived:
            s.archive_risk(risk, user)
        else:
            s.unarchive_risk(risk)

    return StateAccess(
        current=current, move=move, version_id=version_id, is_archived=is_archived, set_archived=set_archived,
    )


LIFECYCLES: dict[str, LifecycleDefinition] = {
    s.RISK_ARTEFACT_TYPE: LifecycleDefinition(
        label="Risk",
        path=("identified", "assessed", "treatment_planned", "treatment_in_progress", "mitigated", "completed"),
        transitions=table_from_enum(s.RISK_ALLOWED_TRANSITIONS), labels=RISK_STATUS_LABEL,
        optional=("treatment_planned", "treatment_in_progress"), gated=("accepted",), entry_guard=_entry_guard,
        record_model=Risk, access=_access(),
        state_kinds={
            "accepted": STATE_KIND_APPROVED, "completed": STATE_KIND_COMPLETED, "rejected": STATE_KIND_REJECTED,
            "withdrawn": STATE_KIND_WITHDRAWN,
        },
    ),
}
