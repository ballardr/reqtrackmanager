"""
Module: modules.context_strategy.lifecycles

The state paths of Context & Strategy's record types as `LifecycleDefinition`s, so a project can turn off an optional
state and an organisation can require it (`services.lifecycles`).

Responsibilities:
- Build each definition from the transition table the type's own transition function enforces (one source), with the
  formal labels of `labels.py`.
- Declare the optional states: Triaged (Pain Point), Proposed and Under review (Strategy, Future State), Proposed
  (Guiding Principle) and Investigating (Open Question). Approved is gated on every approval type.
- Check, for a skip of steps, that the person may enter each step passed over as the type's own move endpoints require
  (the `_*_guard` functions).

Dependencies: `service` (the tables), `labels`, `services.lifecycles`, `project_router` (the endpoints' own checks).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.context_strategy import service as s
from app.modules.context_strategy._shared import (
    require_approve_permission,
    require_future_state_approve_permission,
    require_guiding_principle_approve_permission,
)
from app.modules.context_strategy.enums import (
    FutureStateScope,
    FutureStateStatus,
    GuidingPrincipleScope,
    GuidingPrincipleStatus,
    OpenQuestionStatus,
    PainPointStatus,
    StrategyScope,
    StrategyStatus,
)
from app.modules.context_strategy.labels import (
    LIFECYCLE_STATUS_LABEL,
    OPEN_QUESTION_STATUS_LABEL,
    PAIN_POINT_STATUS_LABEL,
)
from app.modules.context_strategy.models import FutureState, GuidingPrinciple, OpenQuestion, PainPoint, Strategy
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_CANCELLED,
    STATE_KIND_COMPLETED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import table_from_enum


def _strategy_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the Strategy into `state`: its creator or a manager may propose and
    submit for review, the approver permission is needed from approval on.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    from app.modules.context_strategy import project_router as routes
    from app.modules.context_strategy.models import Strategy

    strategy = db.get(Strategy, record_id)
    if strategy is None:
        return
    if state in ("proposed", "under_review"):
        routes._require_creator_or_manage(db, user, project, strategy)
    else:
        routes.require_approve_permission(
            db, user, routes._SCOPE, organization_id=project.organization_id, project_id=project.id,
        )


def _future_state_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """The Future State counterpart of `_strategy_guard`."""
    from app.modules.context_strategy import project_router as routes
    from app.modules.context_strategy.models import FutureState

    future_state = db.get(FutureState, record_id)
    if future_state is None:
        return
    if state in ("proposed", "under_review"):
        routes._require_fs_creator_or_manage(db, user, project, future_state)
    else:
        routes.require_future_state_approve_permission(
            db, user, routes._FS_SCOPE, organization_id=project.organization_id, project_id=project.id,
        )


def _guiding_principle_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """The Guiding Principle counterpart of `_strategy_guard`."""
    from app.modules.context_strategy import project_router as routes
    from app.modules.context_strategy.models import GuidingPrinciple

    guiding_principle = db.get(GuidingPrinciple, record_id)
    if guiding_principle is None:
        return
    if state == "proposed":
        routes._require_gp_creator_or_manage(db, user, project, guiding_principle)
    else:
        routes.require_guiding_principle_approve_permission(
            db, user, routes._GP_SCOPE, organization_id=project.organization_id, project_id=project.id,
        )


def _organization_guard(model: type) -> Callable[[Session, User, uuid.UUID, uuid.UUID, str], None]:
    """The `LifecycleDefinition.organization_entry_guard` of an organisation-owned Strategy, Future State or Guiding
    Principle: the approval gate of the organisation's endpoints, asked of one person.

    Args:
        model: `Strategy`, `FutureState` or `GuidingPrinciple`.

    Returns:
        A guard that raises 403 when the person may not approve the record at organisation scope.
    """

    def guard(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID, state: str) -> None:
        """Refuses (403) when `user` may not approve the record at organisation scope."""
        if model is Strategy:
            require_approve_permission(db, user, StrategyScope.ORGANIZATION, organization_id=organization_id, project_id=None)
        elif model is FutureState:
            require_future_state_approve_permission(
                db, user, FutureStateScope.ORGANIZATION, organization_id=organization_id, project_id=None,
            )
        else:
            require_guiding_principle_approve_permission(
                db, user, GuidingPrincipleScope.ORGANIZATION, organization_id=organization_id, project_id=None,
            )

    return guard


def _pain_point_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not decide Pain Points: every move after submission needs the decide tier, and accepting
    also admits a role the project's approval policy names."""
    from app.modules.context_strategy import project_router as routes

    gate = routes.require_pain_point_acceptor if state == "accepted" else routes.require_pain_point_decide_permission
    gate(db, user, organization_id=project.organization_id, project_id=project.id)


def _open_question_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the Open Question into `state`: the manage role for investigating and
    ready for decision, the separate resolve permission for resolved."""
    from app.modules.context_strategy import project_router as routes

    if state == "completed":
        routes.require_open_question_resolve_permission(
            db, user, organization_id=project.organization_id, project_id=project.id,
        )
    else:
        routes.require_open_question_manage_role(
            db, user, organization_id=project.organization_id, project_id=project.id,
        )


def _versioned_access(
    model: type, current_version, for_update, transition, status_enum: type, set_flag,
) -> StateAccess:
    """The `StateAccess` of Strategy, Future State and Guiding Principle: a versioned record whose status is on the version,
    moved by the type's own transition function (without its audit event, the withdrawal service writes one) and flagged
    archived by the type's flag setter.

    Args:
        model: The record model.
        current_version: `(db, record id)` to the current version.
        for_update: `(db, record id)` to the current version under a row lock.
        transition: The type's `_*_transition(db, record, version, new_status, actor, *, action, comment, audit)`.
        status_enum: The type's status enum.
        set_flag: `(record, actor, archived)` setting the archive flag.
    """

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        return None if db.get(model, record_id) is None else current_version(db, record_id).status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        record = db.get(model, record_id)
        if record is None:
            raise ValueError("The record does not exist.")
        transition(db, record, for_update(db, record_id), status_enum(target), user, action="moved", comment=note, audit=False)

    def version_id(db: Session, record_id: uuid.UUID) -> uuid.UUID:
        return current_version(db, record_id).id

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        record = db.get(model, record_id)
        return record is not None and bool(record.is_archived)

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        record = db.get(model, record_id)
        if record is not None:
            set_flag(record, user, archived)

    return StateAccess(
        current=current, move=move, version_id=version_id, is_archived=is_archived, set_archived=set_archived,
    )


def _record_access(model: type, transition, status_enum: type, set_flag) -> StateAccess:
    """The `StateAccess` of Pain Point and Open Question: the status is a column on the record, moved by the type's own
    transition function without its audit event.

    Args:
        model: The record model.
        transition: The type's `_*_transition(db, record, new_status, actor, *, action, comment, audit)`.
        status_enum: The type's status enum.
        set_flag: `(record, actor, archived)` setting the archive flag.
    """

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        record = db.get(model, record_id)
        return None if record is None else record.status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        record = db.get(model, record_id)
        if record is None:
            raise ValueError("The record does not exist.")
        transition(db, record, status_enum(target), user, action="moved", comment=note, audit=False)

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        record = db.get(model, record_id)
        return record is not None and bool(record.is_archived)

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        record = db.get(model, record_id)
        if record is not None:
            set_flag(record, user, archived)

    return StateAccess(current=current, move=move, is_archived=is_archived, set_archived=set_archived)


# Approved and Active are both states in which the record has passed approval and is in force; a Withdrawn one has left force.
_IN_FORCE = {"approved": STATE_KIND_APPROVED, "active": STATE_KIND_APPROVED, "withdrawn": STATE_KIND_WITHDRAWN}

LIFECYCLES: dict[str, LifecycleDefinition] = {
    s.STRATEGY_ARTEFACT_TYPE: LifecycleDefinition(
        label="Strategy", path=("draft", "proposed", "under_review", "approved", "active"),
        transitions=table_from_enum(s._ALLOWED_TRANSITIONS), labels=LIFECYCLE_STATUS_LABEL,
        optional=("proposed", "under_review"), gated=("approved",), entry_guard=_strategy_guard,
        state_kinds=_IN_FORCE,
        organization_entry_guard=_organization_guard(Strategy), record_model=Strategy,
        access=_versioned_access(
            Strategy, s.get_current_version, s.get_current_version_for_update, s._transition, StrategyStatus,
            s.set_strategy_archive_flag,
        ),
    ),
    s.FUTURE_STATE_ARTEFACT_TYPE: LifecycleDefinition(
        label="Future State", path=("draft", "proposed", "under_review", "approved", "active"),
        transitions=table_from_enum(s._FS_ALLOWED_TRANSITIONS), labels=LIFECYCLE_STATUS_LABEL,
        optional=("proposed", "under_review"), gated=("approved",), entry_guard=_future_state_guard,
        state_kinds=_IN_FORCE,
        organization_entry_guard=_organization_guard(FutureState), record_model=FutureState,
        access=_versioned_access(
            FutureState, s.get_current_future_state_version, s.get_current_future_state_version_for_update,
            s._future_state_transition, FutureStateStatus, s.set_future_state_archive_flag,
        ),
    ),
    s.GUIDING_PRINCIPLE_ARTEFACT_TYPE: LifecycleDefinition(
        label="Guiding Principle", path=("draft", "proposed", "approved", "active"),
        transitions=table_from_enum(s._GP_ALLOWED_TRANSITIONS), labels=LIFECYCLE_STATUS_LABEL,
        optional=("proposed",), gated=("approved",), entry_guard=_guiding_principle_guard,
        state_kinds=_IN_FORCE,
        organization_entry_guard=_organization_guard(GuidingPrinciple), record_model=GuidingPrinciple,
        access=_versioned_access(
            GuidingPrinciple, s.get_current_guiding_principle_version, s.get_current_guiding_principle_version_for_update,
            s._guiding_principle_transition, GuidingPrincipleStatus, s.set_guiding_principle_archive_flag,
        ),
    ),
    s.PAIN_POINT_ARTEFACT_TYPE: LifecycleDefinition(
        label="Pain Point", path=("submitted", "triaged", "accepted", "addressed", "completed"),
        transitions=table_from_enum(s._PP_ALLOWED_TRANSITIONS), labels=PAIN_POINT_STATUS_LABEL,
        optional=("triaged",), gated=("accepted",), entry_guard=_pain_point_guard, record_model=PainPoint,
        refusal_states=("rejected",),
        access=_record_access(PainPoint, s._pp_transition, PainPointStatus, s.set_pain_point_archive_flag),
        state_kinds={
            "accepted": STATE_KIND_APPROVED, "addressed": STATE_KIND_APPROVED, "completed": STATE_KIND_COMPLETED,
            "rejected": STATE_KIND_REJECTED, "withdrawn": STATE_KIND_WITHDRAWN,
        },
    ),
    s.OPEN_QUESTION_ARTEFACT_TYPE: LifecycleDefinition(
        label="Open Question", path=("open", "investigating", "ready_for_decision", "completed"),
        transitions=table_from_enum(s._OQ_ALLOWED_TRANSITIONS), labels=OPEN_QUESTION_STATUS_LABEL,
        optional=("investigating",), entry_guard=_open_question_guard, record_model=OpenQuestion,
        access=_record_access(OpenQuestion, s._oq_transition, OpenQuestionStatus, s.set_open_question_archive_flag),
        state_kinds={"completed": STATE_KIND_COMPLETED, "cancelled": STATE_KIND_CANCELLED},
    ),
}
