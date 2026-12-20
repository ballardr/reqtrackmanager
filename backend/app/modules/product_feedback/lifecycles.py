"""
Module: modules.product_feedback.lifecycles

The Enhancement request state path as a `LifecycleDefinition`, so a project can turn off Under review and an
organisation can require it (`services.lifecycles`).

Responsibilities:
- Build the definition from `service.ALLOWED_TRANSITIONS` (one source) with the formal labels.
- Declare Under review optional.

Dependencies: `service`, `labels`, `services.lifecycles`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.product_feedback import service as s
from app.modules.product_feedback.enums import EnhancementRequestStatus
from app.modules.product_feedback.labels import REQUEST_STATUS_LABEL
from app.modules.product_feedback.models import EnhancementRequest
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_COMPLETED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import table_from_enum
from app.services.rbac import lock_row_for_update


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move an Enhancement request into `state`: every step needs the triager role.

    Raises:
        HTTPException: 403 when the person lacks the role.
    """
    from app.modules.product_feedback import _shared

    _shared.require_request_manage(db, user, _shared.RecordOwner.of_project(project))


def _access() -> StateAccess:
    """The `StateAccess` of an Enhancement request: its status is on the current version and moves through
    `service.transition_request` (the move `services.withdrawal` makes sets `via_withdrawal`)."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        return None if db.get(EnhancementRequest, record_id) is None else s.get_current_version(db, record_id).status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        request = db.get(EnhancementRequest, record_id)
        if request is None:
            raise ValueError("The request does not exist.")
        lock_row_for_update(db, EnhancementRequest, record_id)
        s.transition_request(
            db, request, s.get_current_version(db, record_id), EnhancementRequestStatus(target), user,
            comment=note or "", via_withdrawal=True,
        )

    def version_id(db: Session, record_id: uuid.UUID) -> uuid.UUID:
        return s.get_current_version(db, record_id).id

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        request = db.get(EnhancementRequest, record_id)
        return request is not None and request.is_archived

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        request = db.get(EnhancementRequest, record_id)
        if request is not None:
            s.set_request_archive_flag(request, user, archived)

    return StateAccess(
        current=current, move=move, version_id=version_id, is_archived=is_archived, set_archived=set_archived,
    )


LIFECYCLES: dict[str, LifecycleDefinition] = {
    s.REQUEST_ARTEFACT_TYPE: LifecycleDefinition(
        label="Enhancement request", path=("new", "under_review", "accepted", "completed"),
        transitions=table_from_enum(s.ALLOWED_TRANSITIONS), labels=REQUEST_STATUS_LABEL,
        optional=("under_review",), entry_guard=_entry_guard, record_model=EnhancementRequest, access=_access(),
        state_kinds={
            "accepted": STATE_KIND_APPROVED, "completed": STATE_KIND_COMPLETED, "rejected": STATE_KIND_REJECTED,
            "withdrawn": STATE_KIND_WITHDRAWN,
        },
    ),
}
