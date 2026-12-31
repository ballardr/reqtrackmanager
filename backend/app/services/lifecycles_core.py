"""
Module: services.lifecycles_core

The state paths of the core record types that are not owned by a module, registered with
`modules.registry.get_lifecycles` (module key `""`) beside each module's own `lifecycles`.

Responsibilities:
- Describe the Requirement and the Change Request state paths as `LifecycleDefinition`s: the legal moves of today's
  endpoints, which states a project may turn off, which states are gated and who may enter each step.
- Describe the project stage and the component stage (a component's track) by the kind of phase they are in.

Design decisions:
- The transition tables record the moves the endpoints allow now (`routers.requirements`, `routers.change_requests`), so a
  project that configures nothing sees no difference. A definition registers a type with the engine; it does not by
  itself change what an endpoint accepts. A type's own move endpoint enforces the table by calling
  `services.lifecycles.check_move`.
- Requirement: Draft, Under review, Approved. Under review is optional (a draft may go straight to Approved). Approved is
  gated (the project manager role and approval separation) and locks the content; changes then go through a change request,
  so Approved has no outgoing move but Withdraw. Abandoned and Withdrawn are the end states (`state_kinds`).
- Change Request: Draft, Under review, Approved, with Rejected, Abandoned and Withdrawn off the path. No state is optional: a
  decision is made only on a request under review.
- Project stage and component stage: a workflow's phases are organisation-defined and named freely, and a phase's kind
  (Open, Review, Locked, Closed, On hold) carries what it does, so the lifecycle's states are the kinds. Moves are free in
  either direction between any two kinds. Review is optional: a project may turn off the review step, and a stage or track
  then steps past a review phase. Locked is not a gated state of the engine, because entering it is governed by the
  requirement approval policy and the baseline checks that `stage_workflows.apply_phase_move` already applies. A move
  between two phases of one kind is not a lifecycle move. `apply_phase_move` calls `check_move`.
- A step's entry check mirrors the right the endpoint demands, so a skip of steps never lets a person pass a step they
  could not enter.

Dependencies: `modules.registry` (`LifecycleDefinition`), `services.lifecycles` (`table_from_enum`), `services.labels`,
`services.change_request_summary` (status labels), `services.rbac` (effective roles).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.change_request import ChangeRequest
from app.models.enums import ActionStatus, ChangeRequestStatus, ProjectRole, RequirementStatus, StagePhaseKind
from app.models.project import Project
from app.models.requirement import Requirement
from app.models.requirement_action import RequirementAction
from app.models.user import User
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
from app.services.change_request_summary import CHANGE_REQUEST_STATUS_LABEL
from app.services.labels import REQUIREMENT_STATUS_LABEL
from app.services.lifecycles import table_from_enum
from app.services.rbac import get_effective_project_roles
from app.services.requirements import CAN_EDIT_ROLES

REQUIREMENT_TYPE = "requirement"
ACTION_TYPE = "requirement_action"
CHANGE_REQUEST_TYPE = "change_request"
PROJECT_STAGE_TYPE = "project_stage"
COMPONENT_STAGE_TYPE = "component_stage"

_R = RequirementStatus
_C = ChangeRequestStatus

# Moves `update_requirement` and the record table import accept: any edit of an unlocked requirement may set another
# status. Approved locks the requirement; Withdraw takes it out of force, Abandon drops an unapproved one, and Reinstate or
# Restart bring them back.
_REQUIREMENT_TRANSITIONS = {
    _R.DRAFT: {_R.UNDER_REVIEW, _R.APPROVED, _R.ABANDONED},
    _R.UNDER_REVIEW: {_R.DRAFT, _R.APPROVED, _R.ABANDONED},
    _R.APPROVED: {_R.WITHDRAWN},
    _R.WITHDRAWN: {_R.APPROVED, _R.DRAFT},
    _R.ABANDONED: {_R.DRAFT},
}

# Submit (creator) and decide (project manager) of a change request. A request is decided only from the under review state;
# an approved one can be withdrawn, a draft or one under review abandoned, and a rejected, abandoned or withdrawn one restarted.
_CHANGE_REQUEST_TRANSITIONS = {
    _C.DRAFT: {_C.UNDER_REVIEW, _C.ABANDONED},
    _C.UNDER_REVIEW: {_C.APPROVED, _C.REJECTED, _C.ABANDONED},
    _C.APPROVED: {_C.WITHDRAWN},
    _C.REJECTED: {_C.DRAFT},
    _C.ABANDONED: {_C.DRAFT},
    _C.WITHDRAWN: {_C.APPROVED, _C.DRAFT},
}


def _requirement_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move a requirement into `state`: Approved needs the project manager role, Withdrawn
    a project manager or administrator, any other state (Abandoned included) a requirement-editing role.

    Args:
        db: Active session.
        user: The person moving the requirement.
        project: The requirement's project.
        record_id: The requirement (not read: the right depends on the state and the project).
        state: The state entered.

    Raises:
        HTTPException: 403 when the person lacks the role.
    """
    roles = get_effective_project_roles(db, user.id, project.id)
    if state == RequirementStatus.APPROVED.value:
        if ProjectRole.PROJECT_MANAGER not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a project manager can approve a requirement.")
    elif state == RequirementStatus.WITHDRAWN.value:
        if not roles & {ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR}:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators or managers may withdraw requirements.")
    elif not roles & set(CAN_EDIT_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only stakeholders, administrators, or managers may do this.")


def _change_request_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move a change request into `state`: only its creator submits, its creator or a project
    manager abandons it, only a project manager decides, withdraws or reinstates, and its creator or a project manager
    restarts it.

    Args:
        db: Active session.
        user: The person moving the change request.
        project: The change request's project.
        record_id: The change request.
        state: The state entered.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    roles = get_effective_project_roles(db, user.id, project.id)
    if state in (ChangeRequestStatus.UNDER_REVIEW.value, ChangeRequestStatus.DRAFT.value, ChangeRequestStatus.ABANDONED.value):
        cr = db.get(ChangeRequest, record_id)
        if cr is not None and cr.creator_id != user.id and not (
            state != ChangeRequestStatus.UNDER_REVIEW.value and ProjectRole.PROJECT_MANAGER in roles
        ):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the creator may submit this change request.")
    elif ProjectRole.PROJECT_MANAGER not in roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a project manager can decide a change request.")


def _requirement_state(db: Session, record_id: uuid.UUID) -> str | None:
    """A requirement's current state (its current version's status), or `None` when it does not exist."""
    from app.services.requirements import get_current_version

    requirement = db.get(Requirement, record_id)
    return None if requirement is None else get_current_version(db, requirement.id).status.value


def _requirement_version_id(db: Session, record_id: uuid.UUID) -> uuid.UUID | None:
    """The id of a requirement's current version."""
    from app.services.requirements import get_current_version

    return get_current_version(db, record_id).id


def _requirement_move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
    """Moves a requirement to `target` as a new version through the project's lifecycle check.

    Raises:
        HTTPException: 409 when the project's lifecycle refuses the move."""
    from app.services.requirements import apply_new_version, check_status_move, get_current_version_for_update

    requirement = db.get(Requirement, record_id)
    assert requirement is not None
    current = get_current_version_for_update(db, requirement.id)
    check_status_move(db, requirement.project_id, requirement.id, current.status, RequirementStatus(target))
    apply_new_version(
        db, requirement, current, user, status_value=RequirementStatus(target),
        change_note=note or f"Status: {REQUIREMENT_STATUS_LABEL.get(target, target)}",
    )


def _action_state(db: Session, record_id: uuid.UUID) -> str | None:
    """An action's current state, or `None` when it does not exist."""
    action = db.get(RequirementAction, record_id)
    return None if action is None else action.status


def _action_move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
    """Moves an action to `target` through the project's lifecycle check.

    Raises:
        ValueError: When the project's lifecycle refuses the move."""
    from app.services.lifecycles import check_move

    action = db.get(RequirementAction, record_id)
    assert action is not None
    check_move(db, action.project_id, ACTION_TYPE, action.status, target, record_id=action.id)
    action.status = ActionStatus(target).value


def _action_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move an action into `state`: its withdrawal and reinstatement are what archiving was,
    a project manager or administrator.

    Raises:
        HTTPException: 403 when the person lacks the role.
    """
    roles = get_effective_project_roles(db, user.id, project.id)
    if not roles & {ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators or managers may withdraw or reinstate actions.")


def _change_request_state(db: Session, record_id: uuid.UUID) -> str | None:
    """A change request's current state, or `None` when it does not exist."""
    cr = db.get(ChangeRequest, record_id)
    return None if cr is None else cr.status.value


def _change_request_move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
    """Moves a change request to `target` through the project's lifecycle check.

    Raises:
        ValueError: When the project's lifecycle refuses the move."""
    from app.services.lifecycles import check_move

    cr = db.get(ChangeRequest, record_id)
    assert cr is not None
    from app.routers.change_requests.core import _latest_version
    from app.services.change_request_links import decline_all

    check_move(db, cr.project_id, CHANGE_REQUEST_TYPE, cr.status.value, target, record_id=cr.id)
    cr.status = ChangeRequestStatus(target)
    if cr.status == ChangeRequestStatus.ABANDONED:
        decline_all(_latest_version(db, cr))


_K = StagePhaseKind

# The kinds a workflow's phases carry: a stage or a component's track may move from any kind to any other (moves are free
# in either direction), so the table is every ordered pair of distinct kinds. A move between two phases of one kind is
# not a lifecycle move.
_STAGE_TRANSITIONS = {kind: {other for other in _K if other is not kind} for kind in _K}

STAGE_PHASE_KIND_LABEL: dict[str, str] = {
    _K.OPEN.value: "Open", _K.REVIEW.value: "Review", _K.LOCKED.value: "Locked", _K.CLOSED.value: "Closed",
    _K.ON_HOLD.value: "On hold",
}


def _stage_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move a stage into `state`: a locked phase needs the project manager role or being
    named by the project's approval policy for requirements (only the latter where the policy allows only its approvers),
    any other kind the right to manage the project.

    Args:
        db: Active session.
        user: The person moving the stage.
        project: The stage's project.
        record_id: The stage (not read: the right depends on the kind and the project).
        state: The kind of phase entered.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    from app.services import approval_policy
    from app.services.rbac import can_manage_project_settings
    from app.services.stage_workflows import may_lock_phases

    roles = get_effective_project_roles(db, user.id, project.id)
    restricted = (
        approval_policy.restriction(db, project.id, REQUIREMENT_TYPE) if state == StagePhaseKind.LOCKED.value else None
    )
    if restricted is None and can_manage_project_settings(db, user, project):
        return
    if state == StagePhaseKind.LOCKED.value and may_lock_phases(db, user, project, roles):
        return
    raise HTTPException(
        status.HTTP_403_FORBIDDEN,
        "Insufficient project permissions." if restricted is None
        else approval_policy.restriction_message(db, project.organization_id, restricted),
    )


def _track_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move a component's track into `state`: the right a stage move needs, or being the
    track's owner (a user, or a member of the owning group).

    Args:
        db: Active session.
        user: The person moving the track.
        project: The track's project.
        record_id: The track's state row.
        state: The kind of phase entered.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    from app.models.stage_workflow import ComponentStageState
    from app.services import approval_policy
    from app.services.component_stages import owner_of
    from app.services.principals import is_principal_member

    # Owning the track does not admit to a locked phase that only named approvers may enter.
    restricted = (
        state == StagePhaseKind.LOCKED.value
        and approval_policy.restriction(db, project.id, REQUIREMENT_TYPE) is not None
    )
    if not restricted and is_principal_member(db, owner_of(db.get(ComponentStageState, record_id)), user.id):
        return
    _stage_entry_guard(db, user, project, record_id, state)


def _stage_definition(label: str, guard: Callable[[Session, User, Project, uuid.UUID, str], None]) -> LifecycleDefinition:
    """The lifecycle of a stage or a component track: Open, Review, Locked, Closed, with On hold off the path.

    Review is the one optional kind (a project may turn off the review step). Locked is not a gated state of the engine:
    entering it is governed by the requirement approval policy and the baseline checks, which the move already applies."""
    return LifecycleDefinition(
        label=label, path=(_K.OPEN.value, _K.REVIEW.value, _K.LOCKED.value, _K.CLOSED.value),
        transitions=table_from_enum(_STAGE_TRANSITIONS), labels=STAGE_PHASE_KIND_LABEL, optional=(_K.REVIEW.value,),
        entry_guard=guard,
    )


CORE_NO_LIFECYCLE: dict[str, str] = {}
"""Core record types with no lifecycle, each with its reason (`registry.get_no_lifecycle_types`)."""

CORE_NOT_ABANDONABLE: dict[str, str] = {
    PROJECT_STAGE_TYPE: "A stage is a workflow of phases, so it has nothing to abandon.",  # phase-wording-ok: phases are its workflow
    COMPONENT_STAGE_TYPE: "A component's track is a workflow of phases, so it has nothing to abandon.",  # phase-wording-ok: phases are its workflow
}
"""Core lifecycles whose working states offer no Abandon, each with its reason (`registry.get_not_abandonable_types`)."""

CORE_APPROVED_CHANGE: dict[str, str] = {
    REQUIREMENT_TYPE: "locked_change_request",
    CHANGE_REQUEST_TYPE: "immutable",
    ACTION_TYPE: "in_place",
}
"""How an approved core record is changed (`modules.registry.APPROVED_CHANGE_KINDS`)."""

CORE_LIFECYCLES: dict[str, LifecycleDefinition] = {
    PROJECT_STAGE_TYPE: _stage_definition("Project stage", _stage_entry_guard),
    COMPONENT_STAGE_TYPE: _stage_definition("Component stage", _track_entry_guard),
    REQUIREMENT_TYPE: LifecycleDefinition(
        label="Requirement",
        path=(_R.DRAFT.value, _R.UNDER_REVIEW.value, _R.APPROVED.value),
        transitions=table_from_enum(_REQUIREMENT_TRANSITIONS), labels=REQUIREMENT_STATUS_LABEL,
        optional=(_R.UNDER_REVIEW.value,), gated=(_R.APPROVED.value,), entry_guard=_requirement_entry_guard,
        record_model=Requirement,
        state_kinds={
            _R.DRAFT.value: STATE_KIND_DRAFT, _R.UNDER_REVIEW.value: STATE_KIND_UNDER_REVIEW,
            _R.APPROVED.value: STATE_KIND_APPROVED, _R.WITHDRAWN.value: STATE_KIND_WITHDRAWN,
            _R.ABANDONED.value: STATE_KIND_ABANDONED,
        },
        access=StateAccess(current=_requirement_state, move=_requirement_move, version_id=_requirement_version_id),
    ),
    ACTION_TYPE: LifecycleDefinition(
        label="Action", path=(ActionStatus.ACTIVE.value,),
        transitions={ActionStatus.ACTIVE.value: frozenset({ActionStatus.WITHDRAWN.value}),
                     ActionStatus.WITHDRAWN.value: frozenset({ActionStatus.ACTIVE.value})},
        labels={ActionStatus.ACTIVE.value: "Active", ActionStatus.WITHDRAWN.value: "Withdrawn"},
        entry_guard=_action_entry_guard, record_model=RequirementAction,
        state_kinds={ActionStatus.ACTIVE.value: STATE_KIND_APPROVED, ActionStatus.WITHDRAWN.value: STATE_KIND_WITHDRAWN},
        access=StateAccess(current=_action_state, move=_action_move),
    ),
    CHANGE_REQUEST_TYPE: LifecycleDefinition(
        label="Change request",
        path=(_C.DRAFT.value, _C.UNDER_REVIEW.value, _C.APPROVED.value),
        transitions=table_from_enum(_CHANGE_REQUEST_TRANSITIONS), labels=CHANGE_REQUEST_STATUS_LABEL,
        gated=(_C.APPROVED.value,), entry_guard=_change_request_entry_guard, record_model=ChangeRequest,
        notifies_itself="Submitting tells the project's managers and stakeholders, and a decision tells its creator.",
        state_kinds={
            _C.DRAFT.value: STATE_KIND_DRAFT, _C.UNDER_REVIEW.value: STATE_KIND_UNDER_REVIEW,
            _C.APPROVED.value: STATE_KIND_APPROVED, _C.WITHDRAWN.value: STATE_KIND_WITHDRAWN,
            _C.ABANDONED.value: STATE_KIND_ABANDONED, _C.REJECTED.value: STATE_KIND_REJECTED,
        },
        access=StateAccess(current=_change_request_state, move=_change_request_move),
    ),
}
