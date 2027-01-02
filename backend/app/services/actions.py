"""
Module: services.actions

Core business logic for requirement actions: unique code generation (a per-project monotonic counter,
`Project.next_action_seq`, as for requirements), the `get_requirement_action_in_project`
IDOR-guard helper (as `routers.requirements._get_requirement_in_project`) and `action_to_out`, the response
builder. They live here because two routers need them: `routers.actions` (the action's CRUD) and
`routers.requirements` (the requirement-to-action linking endpoints).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.models.enums import ActionResultValue, ActionStatus, ArtefactType, ProjectRole, RequirementActionOutcome
from app.models.project import Project
from app.models.requirement_action import RequirementAction, RequirementActionResult
from app.models.user import User
from app.schemas.action import ActionResultOut, ActionResultSummaryOut, RequirementActionOut
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.services import action_results, engagement
from app.services.audit import log_event
from app.services.code_prefixes import effective_prefix
from app.services.principals import label_of, principal_columns, principal_labels, principal_ref, validate_principal
from app.services.project_hierarchy import resolve_effective_action_types
from app.services.rbac import get_effective_project_roles, lock_project_for_update

EDIT_ROLES = frozenset({ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER})


def may_edit_actions(db: Session, user: User, project_id: UUID) -> bool:
    """Whether the person may create the project's actions and change them, their results and their files."""
    return bool(get_effective_project_roles(db, user.id, project_id) & EDIT_ROLES)


def _next_sequence(project: Project) -> int:
    """Returns the next action sequence number for `project`, advancing the
    counter so it is never reused, including for archived actions.

    Locks the project row and re-reads the counter first so concurrent
    creates cannot take the same number."""
    db = object_session(project)
    if db is None:
        raise RuntimeError("The project is not attached to a session.")
    lock_project_for_update(db, project.id, for_counter=True)
    db.refresh(project, attribute_names=["next_action_seq"])
    seq = project.next_action_seq
    project.next_action_seq = seq + 1
    return seq


ACTION_CODE_PREFIX = "ACT"


def generate_unique_code(project: Project) -> str:
    """Builds a unique, never-reused action identifier, e.g. "ACT-003", with the prefix the project (or a parent
    project or the organisation) chose for actions (`services.code_prefixes`)."""
    db = object_session(project)
    if db is None:
        raise RuntimeError("The project is not attached to a session.")
    seq = _next_sequence(project)
    return f"{effective_prefix(db, project, 'requirement_action', ACTION_CODE_PREFIX)}-{seq:03d}"


def get_requirement_action_in_project(db: Session, project_id: UUID, action_id: UUID) -> RequirementAction:
    """Loads a requirement action and 404s unless it belongs to `project_id`.

    Without this check, an endpoint that only verifies the caller's role on
    `project_id` would let any project member read or write an action
    belonging to a different, inaccessible project by supplying its id — an
    IDOR (mirrors `routers.requirements._get_requirement_in_project`, see
    its docstring for the full reasoning). Every handler taking both a
    `project_id` and an `action_id` must load through this helper rather
    than trusting `action_id` alone.

    Raises:
        HTTPException: 404 if `action_id` isn't found in `project_id`.
    """
    action = db.get(RequirementAction, action_id)
    if action is None or action.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement action not found.")
    return action


def assignee_labels(db: Session, actions: Sequence[RequirementAction]) -> dict[tuple[str, UUID], PrincipalOut]:
    """Display data for the assignee of every action in `actions`, in one batch."""
    return principal_labels(db, [principal_ref(a.assignee_type, a.assignee_id) for a in actions])


def result_out(row: RequirementActionResult) -> ActionResultOut:
    """The response shape of one stored result."""
    return ActionResultOut(
        requirement_id=row.requirement_id, result=ActionResultValue(row.result), note=row.note,
        recorded_by=row.recorded_by, recorded_at=row.recorded_at,
    )


def action_to_out(
    db: Session, action: RequirementAction, comment_count: int | None = None,
    labels: dict[tuple[str, UUID], PrincipalOut] | None = None,
    results: dict[UUID, list[RequirementActionResult]] | None = None, uses: dict[UUID, list[UUID]] | None = None,
) -> RequirementActionOut:
    """Builds the API response shape for an action, including its
    discussion thread's comment count (not a column on `RequirementAction`
    itself, so it can't just fall out of `from_attributes`).

    Args:
        db: Database session.
        action: The action.
        comment_count: Precomputed by list callers (`engagement.
            get_comment_counts`); queried when omitted.
        labels: Pre-resolved assignee labels (`assignee_labels`) when building many; resolved here when omitted.
        results: Pre-read results (`action_results.results_of`) when building many; read here when omitted.
        uses: Pre-read uses (`action_results.uses_of`) when building many; read here when omitted.
    """
    labels = labels if labels is not None else assignee_labels(db, [action])
    results = results if results is not None else action_results.results_of(db, [action.id])
    uses = uses if uses is not None else action_results.uses_of(db, [action.id])
    mine = results.get(action.id, [])
    summary = action_results.summarise(uses.get(action.id, []), mine)
    return RequirementActionOut(
        id=action.id, project_id=action.project_id, unique_code=action.unique_code,
        action_type_id=action.action_type_id, title=action.title, description=action.description,
        due_date=action.due_date, assignee=label_of(labels, action.assignee_type, action.assignee_id),
        results=[result_out(r) for r in mine],
        result_summary=ActionResultSummaryOut(
            uses=summary.uses, recorded=summary.recorded, passed=summary.passed, failed=summary.failed
        ),
        creator_id=action.creator_id,
        status=action.status,
        created_at=action.created_at, updated_at=action.updated_at,
        comment_count=(
            comment_count if comment_count is not None
            else engagement.get_comment_count(db, ArtefactType.REQUIREMENT_ACTION.value, action.id)
        ),
    )


UNSET: Any = object()
"""Marks a nullable argument of `edit_action` as "leave unchanged", since `None` there means "clear"."""


def validate_action_type(db: Session, project_id: UUID, action_type_id: UUID) -> None:
    """400s unless `action_type_id` is one of `project_id`'s *effective* action types: its own, or
    (hierarchical projects, always on) a fallback inherited from its nearest ancestor
    (`services.project_hierarchy.resolve_effective_action_types`). This is what lets a `RequirementAction`
    in a child project reference the parent's `ActionTypeDefinition` row directly.

    Raises:
        HTTPException: 400 when the type is not available to the project.
    """
    if action_type_id not in {at.id for at in resolve_effective_action_types(db, project_id)}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "action_type_id must be an action type defined in this project, or inherited from a parent project.",
        )


def create_action(
    db: Session, project: Project, actor: User, *, title: str, description: str = "", action_type_id: UUID,
    assignee: PrincipalRef | None = None, due_date: date | None = None,
) -> RequirementAction:
    """Creates a standalone action and writes its `created` audit event (the caller commits).

    Raises:
        HTTPException: 400 for an action type or assignee that is not valid for the project.
    """
    validate_action_type(db, project.id, action_type_id)
    validate_principal(db, assignee, organization_id=project.organization_id, project_id=project.id, field="assignee")
    action = RequirementAction(
        project_id=project.id, unique_code=generate_unique_code(project), action_type_id=action_type_id,
        title=title, description=description, **principal_columns("assignee", assignee),
        due_date=due_date, creator_id=actor.id,
    )
    db.add(action)
    db.flush()
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="created",
              actor_id=actor.id, project_id=project.id, organization_id=project.organization_id,
              detail={"unique_code": action.unique_code, "title": action.title})
    return action


def edit_action(
    db: Session, project: Project, actor: User, action: RequirementAction, *, title: str | None = None,
    description: str | None = None, action_type_id: UUID | None = None, assignee: Any = UNSET, due_date: Any = UNSET,
    outcome_status: RequirementActionOutcome | None = None,
) -> RequirementAction:
    """Edits an action and writes its `updated` audit event (the caller commits). `None` leaves a field as it
    is; `assignee` and `due_date` use `UNSET` for that, so `None` clears them. A changed outcome stamps
    `completed_at`/`completed_by` (`apply_outcome_transition`).

    Raises:
        HTTPException: 400 for an action type or assignee that is not valid for the project.
    """
    if action_type_id is not None:
        validate_action_type(db, project.id, action_type_id)
        action.action_type_id = action_type_id
    if assignee is not UNSET:
        validate_principal(db, assignee, organization_id=project.organization_id, project_id=project.id, field="assignee")
        for column, value in principal_columns("assignee", assignee).items():
            setattr(action, column, value)
    if title is not None:
        action.title = title
    if description is not None:
        action.description = description
    if due_date is not UNSET:
        action.due_date = due_date
    if outcome_status is not None:
        action_results.apply_legacy_outcome(db, project, actor, action, outcome_status)
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="updated",
              actor_id=actor.id, project_id=project.id, organization_id=project.organization_id,
              detail={"title": action.title})
    return action


def list_actions_filtered(
    db: Session, project_id: UUID, *, outcome_status: RequirementActionOutcome | None = None,
    action_type_id: UUID | None = None, open_only: bool = False,
) -> list[RequirementAction]:
    """One project's actions by code, narrowed by the list endpoint's filters: the single implementation
    behind that endpoint and the record table export, so a filter added here reaches both.

    Args:
        db: Active session (read only).
        project_id: The project.
        outcome_status: Legacy filter: `failed` keeps actions with a Failed result, `completed` those whose every use has
            a Passed result, `pending` those with a use that has no result.
        action_type_id: Only actions of this type.
        open_only: Leave out withdrawn actions.
    """
    query = select(RequirementAction).where(RequirementAction.project_id == project_id)
    if open_only:
        query = query.where(RequirementAction.status == ActionStatus.ACTIVE.value)
    if action_type_id is not None:
        query = query.where(RequirementAction.action_type_id == action_type_id)
    actions = list(db.scalars(query.order_by(RequirementAction.unique_code)).all())
    if outcome_status is None or not actions:
        return actions
    ids = [a.id for a in actions]
    uses, results = action_results.uses_of(db, ids), action_results.results_of(db, ids)
    keep = {
        a.id: action_results.summarise(uses.get(a.id, []), results.get(a.id, []))
        for a in actions
    }
    if outcome_status == RequirementActionOutcome.FAILED:
        return [a for a in actions if keep[a.id].failed]
    if outcome_status == RequirementActionOutcome.COMPLETED:
        return [a for a in actions if keep[a.id].passed and not keep[a.id].unrecorded and not keep[a.id].failed]
    return [a for a in actions if keep[a.id].unrecorded]
