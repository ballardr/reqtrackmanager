"""
Module: modules.workflow_capture.records

The rules for workflows and for everything one owns: its steps, pools and lanes, areas, stages and connections.

Responsibilities:
- Create, edit and delete each of them. Each change validates its references, advances `row_version` where there is one
  and writes one audit event holding ids and field names, never free text.
- Move a step through the outline and keep the outline's meaning (`outline`) when a step, lane or pool changes.

Design decisions:
- A save of a workflow or step quotes the `row_version` it was based on (`VersionConflict` otherwise) and the row is
  locked while checked. Every change to what a workflow holds locks the workflow row first, then the step.
- Every write finds its record through its owner (`RecordOwner`), so another owner's record looks absent. A project also
  reads its organisation's workflows, but never changes them.
- A step is soft-deleted (`removed_at`) so its code is never reused. Deleting a step that has links or comments, alone or
  with its workflow, is refused (`StepsInUse`) unless the caller asks for the links to be removed with it (integrity: a
  recorded link is evidence that must not disappear as a side effect of tidying). Deleting a step that has children asks
  what becomes of them: they move up one level, or go with it.
- A workflow is deleted only while it is a draft with no version being served.
- A change to a workflow's content first calls `transitions.reopen_for_change`; its accountable owner, tags, links,
  comments and attachments are not content.
- A step has children or a call, not both, and only a task, transaction or ad-hoc sub-process has children (BPMN has no
  element that is both a sub-process and a call activity). Steps nest to `MAX_DEPTH` levels.
- A failure path starts at an activity and leads to another step. A step with one keeps a type that may have it.
- A saved BPMN position is in the coordinates of the step's effective pool, so it is cleared when a change gives the step
  another effective pool.
- A workflow's default failure mode may name one of its steps as the handler, which needs the description too.
- A workflow may be derived from one in the same owner, in an ancestor or descendant project the caller can open, or (for
  a project's workflow) from the organisation's; the organisation's own only from the organisation's. A source the
  caller cannot open is shown as a locked reference.
- A step calls another workflow only as `calls` allows; a called workflow is not deleted.
- Events on a workflow's lanes, areas, stages and connections are logged against the workflow, so its history shows them.
- A lane may stand for a record of another module (`actors`). The workflow is linked to every record its lanes name, so
  each change of lanes makes the links agree.

Dependencies: `_shared`, `actors`, `calls`, `outline`, `shapes`, `transitions`, `versions`, `errors`, `bpmn_notation` (the
connection rules), core `services.sequences`, `principals`, `relationships`, `tags`, `placements`, `record_comments`,
`external_references`, `files`, `project_hierarchy`, `link_nesting`, `audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.record_comment import RecordComment
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.workflow_capture import actors, calls, drawing_places, outline, shapes, transitions, versions
from app.modules.workflow_capture._shared import RecordOwner, organization_workflows_enabled, visible_to
from app.modules.workflow_capture.bpmn_notation import link_problem
from app.modules.workflow_capture.constants import (
    MAX_AREAS,
    MAX_DEPTH,
    MAX_FLOWS,
    MAX_LANES,
    MAX_STAGES,
    MAX_STEPS,
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import (
    STANDARD_AREAS,
    FlowKind,
    FlowRole,
    LaneKind,
    StepType,
    ViewKind,
    WorkflowStatus,
)
from app.modules.workflow_capture.errors import RuleError, StepsInUse, VersionConflict
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowArea,
    WorkflowFile,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import (
    AreaCreate,
    AreaUpdate,
    FlowCreate,
    FlowUpdate,
    LaneActorUpdate,
    LaneCreate,
    LaneUpdate,
    StageCreate,
    StageUpdate,
    StepConnectionCreate,
    StepCreate,
    StepMove,
    StepUpdate,
    WorkflowCreate,
    WorkflowUpdate,
)
from app.schemas.principal import PrincipalRef
from app.services import placements as placement_service
from app.services import record_comments as comment_service
from app.services import tags as tag_service
from app.services.audit import log_event
from app.services.external_references import forget_record_references
from app.services.files import delete_file
from app.services.link_nesting import can_open_project
from app.services.principals import principal_columns, validate_principal
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids
from app.services.relationships import delete_link, get_all_links, get_links_touching_many
from app.services.sequences import generate_unique_code

#: The answer for a source workflow that does not exist and for one that may not be used, which must read the same.
SOURCE_REFUSED = "The source workflow does not exist or cannot be used here."
#: The longest chain of "derived from" followed when looking for a cycle.
_MAX_DERIVATION_DEPTH = 100

#: The step types a failure cannot be handled by.
_NOT_HANDLERS = frozenset({StepType.ANNOTATION.value, StepType.DATA_OBJECT.value})
#: The step types that may have child steps.
_PARENTS = outline.TASKS | outline.CONTAINERS
#: The fields of a workflow that say who answers for it, not what it says.
_OWNER_FIELDS = ("owner_type", "owner_id")
#: The largest saved BPMN coordinate, in either direction.
_MAX_COORDINATE = 1_000_000

_Positioned = TypeVar("_Positioned", WorkflowLane, WorkflowArea, WorkflowStage, WorkflowStep)
ChildrenChoice = Literal["move_up", "delete"]


# --- Lookups ---------------------------------------------------------------


def get_workflow(db: Session, owner: RecordOwner, workflow_id: uuid.UUID, *, lock: bool = False) -> Workflow:
    """The workflow the owner owns; `lock` takes a row lock for a write.

    Raises:
        RuleError: 404 if it does not exist or another owner owns it.
    """
    query = select(Workflow).where(Workflow.id == workflow_id, owner.holds(Workflow))
    workflow = db.scalar(query.with_for_update() if lock else query)
    if workflow is None:
        raise RuleError("Workflow not found.", 404)
    return workflow


def read_workflow(db: Session, owner: RecordOwner, workflow_id: uuid.UUID) -> Workflow:
    """A workflow the owner may read: its own, or for a project its organisation's.

    Raises:
        RuleError: 404 if it does not exist or is not readable here (the two look the same).
    """
    if owner.project is None:
        return get_workflow(db, owner, workflow_id)
    # The owner's own record first: only another owner's needs the module switches read.
    workflow = db.scalar(select(Workflow).where(Workflow.id == workflow_id, owner.holds(Workflow)))
    if workflow is None:
        workflow = db.scalar(select(Workflow).where(
            Workflow.id == workflow_id, visible_to(db, Workflow, owner.project.id, owner.organization_id),
        ))
    if workflow is None:
        raise RuleError("Workflow not found.", 404)
    return workflow


def get_step(db: Session, owner: RecordOwner, step_id: uuid.UUID, *, lock: bool = False) -> WorkflowStep:
    """A step the owner owns that has not been deleted.

    Raises:
        RuleError: 404 otherwise.
    """
    query = select(WorkflowStep).where(
        WorkflowStep.id == step_id, owner.holds(WorkflowStep), WorkflowStep.removed_at.is_(None),
    )
    step = db.scalar(query.with_for_update() if lock else query)
    if step is None:
        raise RuleError("Step not found.", 404)
    return step


def read_step(db: Session, owner: RecordOwner, step_id: uuid.UUID) -> WorkflowStep:
    """A step the owner may read: its own, or for a project its organisation's.

    Raises:
        RuleError: 404 if it does not exist, was deleted or is not readable here.
    """
    if owner.project is None:
        return get_step(db, owner, step_id)
    step = db.scalar(select(WorkflowStep).where(
        WorkflowStep.id == step_id, WorkflowStep.removed_at.is_(None),
        visible_to(db, WorkflowStep, owner.project.id, owner.organization_id),
    ))
    if step is None:
        raise RuleError("Step not found.", 404)
    return step


def list_workflows(db: Session, owner: RecordOwner) -> list[Workflow]:
    """The owner's workflows ordered by code."""
    return list(db.scalars(select(Workflow).where(owner.holds(Workflow)).order_by(Workflow.unique_code, Workflow.id)))


def list_steps(
    db: Session, owner: RecordOwner, *, workflow_id: uuid.UUID | None = None, include_archived: bool = False,
) -> list[WorkflowStep]:
    """The owner's steps that have not been deleted, ordered by code, optionally those of one workflow. The steps of
    archived workflows are left out unless asked for, by `include_archived` or by naming the workflow."""
    query = (
        select(WorkflowStep).join(Workflow, Workflow.id == WorkflowStep.workflow_id)
        .where(owner.holds(WorkflowStep), WorkflowStep.removed_at.is_(None))
    )
    if workflow_id is not None:
        query = query.where(Workflow.id == workflow_id)
    elif not include_archived:
        query = query.where(Workflow.status != WorkflowStatus.ARCHIVED.value)
    return list(db.scalars(query.order_by(WorkflowStep.unique_code, WorkflowStep.id)))


# --- Shared checks ---------------------------------------------------------


def check_version(record: Workflow | WorkflowStep, row_version: int) -> None:
    """Raises `VersionConflict` unless `row_version` is the record's current one."""
    if record.row_version != row_version:
        raise VersionConflict()


def _validate_owner(db: Session, owner: RecordOwner, principal: PrincipalRef | None) -> None:
    """Rejects an accountable owner who is not valid for the record's owner."""
    try:
        validate_principal(db, principal, organization_id=owner.organization_id, project_id=owner.project_id, field="owner")
    except HTTPException as exc:
        raise RuleError(str(exc.detail), 400) from exc


def _audit(
    db: Session, *, entity_type: str, record_id: uuid.UUID, action: str, actor: User, owner: RecordOwner, **detail: Any,
) -> None:
    """Writes one audit event: ids, counts and field names only."""
    log_event(
        db, entity_type=entity_type, entity_id=record_id, action=action, actor_id=actor.id,
        detail={k: v for k, v in detail.items() if v not in (None, [], "")} or None, **owner.place,
    )


def audit_workflow(db: Session, workflow: Workflow, action: str, actor: User, owner: RecordOwner, **detail: Any) -> None:
    """An audit event on a workflow."""
    _audit(db, entity_type=WORKFLOW_ARTEFACT_TYPE, record_id=workflow.id, action=action, actor=actor, owner=owner, **detail)


def audit_step(db: Session, step: WorkflowStep, action: str, actor: User, owner: RecordOwner, **detail: Any) -> None:
    """An audit event on a step."""
    _audit(db, entity_type=STEP_ARTEFACT_TYPE, record_id=step.id, action=action, actor=actor, owner=owner, **detail)


def _differing(record: Any, changes: dict[str, Any]) -> list[str]:
    """The names of the changes whose value differs from the record's."""
    return [name for name, value in changes.items() if getattr(record, name) != value]


def _changed(record: Any, changes: dict[str, Any]) -> list[str]:
    """Applies `changes` to `record` and returns the names of those that differed."""
    names = _differing(record, changes)
    for name in names:
        setattr(record, name, changes[name])
    return names


def touch(workflow: Workflow) -> None:
    """Marks a change to what a workflow holds."""
    workflow.updated_at = datetime.now(UTC)


def _place(items: Sequence[_Positioned], item: _Positioned, index: int) -> None:
    """Moves `item` to `index` among `items` and numbers them all from 0."""
    others = [other for other in items if other.id != item.id]
    others.insert(min(index, len(others)), item)
    for position, other in enumerate(others):
        if other.position != position:
            other.position = position


def _renumber(items: Iterable[_Positioned]) -> None:
    """Numbers `items`, in the order given, from 0."""
    for position, item in enumerate(items):
        if item.position != position:
            item.position = position


def _saved_pools(db: Session, workflow: Workflow) -> dict[str, str | None] | None:
    """The effective pool of every step that has a saved BPMN position, or `None` when no step has one, so a change that
    cannot move a position costs a single statement."""
    saved = db.scalar(select(func.count()).select_from(WorkflowStep).where(
        WorkflowStep.workflow_id == workflow.id, WorkflowStep.removed_at.is_(None), WorkflowStep.bpmn_x.is_not(None),
    ))
    if not saved:
        return None
    held = shapes.load(db, workflow, with_flows=False)
    return {str(s.id): held.resolved.effective[str(s.id)].pool_id for s in held.steps if s.bpmn_x is not None}


def _clear_moved_positions(db: Session, workflow: Workflow, before: dict[str, str | None] | None) -> int:
    """Clears the saved BPMN position of each step whose effective pool differs from `before`. Returns how many."""
    if not before:
        return 0
    db.flush()
    held = shapes.load(db, workflow, with_flows=False)
    cleared = 0
    for step in held.steps:
        key = str(step.id)
        if key in before and step.bpmn_x is not None and held.resolved.effective[key].pool_id != before[key]:
            step.bpmn_x = step.bpmn_y = None
            cleared += 1
    db.flush()
    return cleared


# --- Derivation ------------------------------------------------------------


def may_derive_from(db: Session, owner: RecordOwner, actor: User, source: Workflow) -> bool:
    """Whether a workflow of `owner` may be drawn up from `source` by `actor`."""
    if source.organization_id is not None:
        if source.organization_id != owner.organization_id:
            return False
        return owner.project is None or organization_workflows_enabled(db, owner.organization_id)
    if owner.project is None or source.project_id is None:
        return False
    if source.project_id == owner.project.id:
        return True
    related = set(get_project_chain_ids(db, owner.project.id)) | get_descendant_project_ids(db, owner.project.id)
    return (
        source.project_id in related
        and can_open_project(db, actor.id, source.project_id)
        and is_module_subcomponent_enabled(db, source.project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
    )


def _check_source(
    db: Session, owner: RecordOwner, actor: User, source_id: uuid.UUID, workflow_id: uuid.UUID | None,
) -> None:
    """Rejects a "derived from" the owner may not use, or one that would make a cycle.

    Raises:
        RuleError: 400. A source that does not exist and one that may not be used read the same.
    """
    source = db.get(Workflow, source_id)
    if source is None or not may_derive_from(db, owner, actor, source):
        raise RuleError(SOURCE_REFUSED, 400)
    current: uuid.UUID | None = source_id
    for _ in range(_MAX_DERIVATION_DEPTH):
        if current is None:
            return
        if current == workflow_id:
            raise RuleError("A workflow cannot be derived from itself or from a workflow derived from it.", 400)
        current = db.scalar(select(Workflow.derived_from_workflow_id).where(Workflow.id == current))
    raise RuleError("The chain of source workflows is too long.", 400)


# --- Failure handling ------------------------------------------------------


def _derived_type(step: WorkflowStep, held: shapes.Loaded, new_type: str | None = None) -> str:
    """The BPMN type `step` is drawn as, with its own type replaced by `new_type` when given."""
    return outline.derived_type(
        new_type or step.step_type, calls=step.called_workflow_id is not None,
        has_children=str(step.id) in held.resolved.containers, event_look=held.resolved.event_looks.get(str(step.id)),
    )


def _check_flow_role(step_type: str, role: str) -> None:
    """Rejects a flow role other than automatic on a step that is not an event.

    Raises:
        RuleError: 400.
    """
    if role != FlowRole.AUTOMATIC.value and step_type != StepType.EVENT.value:
        raise RuleError("A flow role applies to an event only.", 400)


def can_handle_failure(step_type: str) -> bool:
    """Whether a step of this type may handle a failure."""
    return step_type not in _NOT_HANDLERS


def _check_handler(db: Session, workflow: Workflow, step_id: uuid.UUID) -> None:
    """Rejects a default failure handler that is not a step of the workflow able to handle a failure.

    Raises:
        RuleError: 400.
    """
    step_type = db.scalar(select(WorkflowStep.step_type).where(
        WorkflowStep.id == step_id, WorkflowStep.removed_at.is_(None), WorkflowStep.workflow_id == workflow.id,
    ))
    if step_type is None:
        raise RuleError("The step that handles failures must be a step of this workflow.", 400)
    if not can_handle_failure(step_type):
        raise RuleError("An annotation or a data object cannot handle a failure.", 400)


def forget_handler(workflow: Workflow, step_ids: Iterable[uuid.UUID]) -> None:
    """Clears the default failure handler when it is among the steps being deleted."""
    if workflow.default_failure_step_id in set(step_ids):
        workflow.default_failure_step_id = None
        workflow.row_version += 1


def _check_failure_paths(db: Session, step: WorkflowStep, held: shapes.Loaded, step_type: str) -> None:
    """Rejects a change of type that a failure path of the step does not allow.

    Raises:
        RuleError: 400.
    """
    steps = {s.id: s for s in held.steps}
    for flow in held.flows:
        if flow.flow_kind != FlowKind.FAILURE.value or step.id not in (flow.source_step_id, flow.target_step_id):
            continue
        source, target = steps[flow.source_step_id], steps[flow.target_step_id]
        problem = link_problem(
            FlowKind.FAILURE.value, _derived_type(source, held, step_type if source.id == step.id else None),
            _derived_type(target, held, step_type if target.id == step.id else None),
        )
        if problem is not None:
            raise RuleError(f"{problem} Remove that connection first.", 400)


# --- Workflows -------------------------------------------------------------


def create_workflow(db: Session, owner: RecordOwner, actor: User, payload: WorkflowCreate) -> Workflow:
    """Creates a draft workflow. The caller commits.

    Raises:
        RuleError: 400 for a blank title, an invalid owner or source.
    """
    title = payload.title.strip()
    if not title:
        raise RuleError("A title is required.", 400)
    _validate_owner(db, owner, payload.owner)
    if payload.derived_from_workflow_id is not None:
        _check_source(db, owner, actor, payload.derived_from_workflow_id, None)
    workflow = Workflow(
        **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
        title=title, purpose=payload.purpose, description=payload.description, perspective=payload.perspective.value,
        default_failure_description=payload.default_failure_description, lane_label=payload.lane_label.value,
        line_names=payload.line_names.value, connection_routing=payload.connection_routing.value,
        boundary_symbol=payload.boundary_symbol.value, boundary_position=payload.boundary_position.value,
        derived_from_workflow_id=payload.derived_from_workflow_id, status=WorkflowStatus.DRAFT.value,
        creator_id=actor.id, **principal_columns("owner", payload.owner),
    )
    db.add(workflow)
    db.flush()
    audit_workflow(db, workflow, "created", actor, owner)
    return workflow


def update_workflow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: WorkflowUpdate,
) -> Workflow:
    """Applies the fields the payload names. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for an invalid value.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    check_version(workflow, payload.row_version)
    given = payload.model_fields_set
    changes: dict[str, Any] = {}
    if payload.title is not None:
        if not payload.title.strip():
            raise RuleError("A title is required.", 400)
        changes["title"] = payload.title.strip()
    for name in ("purpose", "description", "default_failure_description"):
        if getattr(payload, name) is not None:
            changes[name] = getattr(payload, name)
    handler = payload.default_failure_step_id if "default_failure_step_id" in given else workflow.default_failure_step_id
    if handler != workflow.default_failure_step_id:
        if handler is not None:
            _check_handler(db, workflow, handler)
        changes["default_failure_step_id"] = handler
    if (
        handler is not None
        and {"default_failure_step_id", "default_failure_description"} & set(changes)
        and not changes.get("default_failure_description", workflow.default_failure_description).strip()
    ):
        raise RuleError("Describe the default failure mode, or choose no step to handle it.", 400)
    if payload.perspective is not None and payload.perspective.value != workflow.perspective:
        served = db.get(WorkflowVersion, workflow.active_version_id) if workflow.active_version_id else None
        calls.check_perspective_change(
            db, actor, owner, workflow, payload.perspective.value,
            [versions.content_of(db, workflow), *([served.content] if served is not None else [])],
        )
        changes["perspective"] = payload.perspective.value
    if payload.lane_label is not None:
        changes["lane_label"] = payload.lane_label.value
    if payload.line_names is not None:
        changes["line_names"] = payload.line_names.value
    if payload.connection_routing is not None:
        changes["connection_routing"] = payload.connection_routing.value
    if payload.boundary_symbol is not None:
        changes["boundary_symbol"] = payload.boundary_symbol.value
    if payload.boundary_position is not None:
        changes["boundary_position"] = payload.boundary_position.value
    if "derived_from_workflow_id" in given and payload.derived_from_workflow_id != workflow.derived_from_workflow_id:
        # An unchanged source is not checked again: the editor need not be able to open it.
        if payload.derived_from_workflow_id is not None:
            _check_source(db, owner, actor, payload.derived_from_workflow_id, workflow.id)
        changes["derived_from_workflow_id"] = payload.derived_from_workflow_id
    if "owner" in given:
        columns = principal_columns("owner", payload.owner)
        if (columns["owner_type"], columns["owner_id"]) != (workflow.owner_type, workflow.owner_id):
            _validate_owner(db, owner, payload.owner)
            changes.update(columns)
    if any(name not in _OWNER_FIELDS for name in _differing(workflow, changes)):
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(workflow, changes)
    if changed:
        workflow.row_version += 1
        audit_workflow(db, workflow, "updated", actor, owner, fields=sorted(changed))
    db.flush()
    return workflow


def set_views(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, hidden: Iterable[ViewKind],
) -> Workflow:
    """Chooses which views of the workflow are hidden. The data of a hidden view is kept. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 when no view would stay visible.
    """
    wanted = sorted({view.value for view in hidden})
    if len(wanted) >= len(ViewKind):
        raise RuleError("At least one view must stay visible.", 400)
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    if sorted(workflow.hidden_views) != wanted:
        transitions.reopen_for_change(db, owner, actor, workflow)
        workflow.hidden_views = wanted
        workflow.row_version += 1
        touch(workflow)
        audit_workflow(db, workflow, "views_changed", actor, owner, hidden=wanted)
    db.flush()
    return workflow


def set_drawing_places(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, places: Any,
) -> dict[str, dict[str, Any]]:
    """Replaces the places of the BPMN view's automatic events and boundary events. The caller commits.

    Args:
        places: `{key: place}`; a key whose steps or pools are gone, and an invalid place, are left out.

    Returns:
        The places now stored.

    Raises:
        RuleError: 404 if the workflow is absent.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    ids = {str(step.id) for step in held.steps} | {str(lane.id) for lane in held.lanes}
    wanted = drawing_places.clean(places, ids)
    if wanted != dict(workflow.drawing_places or {}):
        transitions.reopen_for_change(db, owner, actor, workflow)
        workflow.drawing_places = wanted
        workflow.row_version += 1
        touch(workflow)
        audit_workflow(db, workflow, "places_changed", actor, owner, places=len(wanted))
    db.flush()
    return wanted


def steps_in_use(db: Session, steps: Sequence[WorkflowStep]) -> list[tuple[uuid.UUID, str]]:
    """The live steps among `steps` that have a link or a comment."""
    live = {step.id: step.unique_code for step in steps if step.removed_at is None}
    if not live:
        return []
    ids = list(live)
    used: set[uuid.UUID] = set()
    for link in get_links_touching_many(db, {STEP_ARTEFACT_TYPE: ids}):
        if link.source_type == STEP_ARTEFACT_TYPE:
            used.add(link.source_id)
        if link.target_type == STEP_ARTEFACT_TYPE:
            used.add(link.target_id)
    used.update(db.scalars(select(RecordComment.record_id).where(
        RecordComment.artefact_type == STEP_ARTEFACT_TYPE, RecordComment.record_id.in_(ids),
    )))
    return sorted(((i, live[i]) for i in used if i in live), key=lambda pair: pair[1])


def forget_record(db: Session, artefact_type: str, record_id: uuid.UUID) -> None:
    """Removes the links, tags, places, external references and comments that refer to a record being deleted."""
    for link in get_all_links(db, artefact_type, record_id, include_cross_project=True):
        delete_link(db, link)
    tag_service.forget_record_tags(db, artefact_type, record_id)
    placement_service.forget_record_placements(db, artefact_type, record_id)
    forget_record_references(db, artefact_type, record_id)
    comment_service.forget_record_comments(db, artefact_type, record_id)


def _forget_steps(db: Session, workflow_id: uuid.UUID, *, delete_links: bool) -> int:
    """Prepares the deletion of every step of the workflow, deleted ones included.

    Returns:
        How many steps will go.

    Raises:
        StepsInUse: A live step has links or comments and `delete_links` is false.
    """
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.workflow_id == workflow_id).order_by(WorkflowStep.id)
    ))
    if not delete_links:
        used = steps_in_use(db, steps)
        if used:
            raise StepsInUse(used)
    for step in steps:
        forget_record(db, STEP_ARTEFACT_TYPE, step.id)
    return len(steps)


def delete_workflow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, delete_links: bool = False,
) -> None:
    """Deletes a draft workflow with its steps, lanes, areas, stages, connections and attachments. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 if it is not a draft.
        StepsInUse: A step has links or comments and `delete_links` is false.
        WorkflowCalled: Another workflow calls it.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    if workflow.status != WorkflowStatus.DRAFT.value:
        raise RuleError("Only a draft workflow can be deleted.", 409)
    if workflow.active_version_id is not None:
        raise RuleError("An active version is still in use: discard the revision or archive the workflow first.", 409)
    calls.require_not_called(db, actor, owner, [workflow.id], remedy="deleting the workflow", within_workflow=workflow.id)
    step_count = _forget_steps(db, workflow.id, delete_links=delete_links)
    forget_record(db, WORKFLOW_ARTEFACT_TYPE, workflow.id)
    links = list(db.scalars(
        select(WorkflowFile).where(WorkflowFile.workflow_id == workflow.id).order_by(WorkflowFile.id)
    ))
    for link in links:
        asset = db.get(FileAsset, link.file_id)
        db.delete(link)
        db.flush()
        if asset is not None:
            delete_file(db, asset)
    audit_workflow(db, workflow, "deleted", actor, owner, steps=step_count, files=len(links))
    db.delete(workflow)
    db.flush()


# --- Lanes -----------------------------------------------------------------


def _get_lane(held: shapes.Loaded, lane_id: uuid.UUID) -> WorkflowLane:
    """A pool or lane of the loaded workflow.

    Raises:
        RuleError: 404 if the workflow has no such lane.
    """
    lane = next((lane for lane in held.lanes if lane.id == lane_id), None)
    if lane is None:
        raise RuleError("Lane not found.", 404)
    return lane


def _scope_of(lanes: Sequence[WorkflowLane], lane: WorkflowLane) -> list[WorkflowLane]:
    """The lanes `lane` is ordered among: the pools, or the lanes of one pool."""
    if lane.kind == LaneKind.POOL.value:
        return [other for other in lanes if other.kind == LaneKind.POOL.value]
    return [other for other in lanes if other.kind == LaneKind.LANE.value and other.pool_id == lane.pool_id]


def _check_lane_name(
    lanes: Sequence[WorkflowLane], name: str, kind: str, pool_id: uuid.UUID | None, lane_id: uuid.UUID | None,
) -> str:
    """A lane name that is not blank and not used by another pool, or by another lane of the same pool.

    Raises:
        RuleError: 400.
    """
    name = name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    for other in lanes:
        same_scope = (
            other.kind == LaneKind.POOL.value if kind == LaneKind.POOL.value
            else other.kind == LaneKind.LANE.value and other.pool_id == pool_id
        )
        if same_scope and other.id != lane_id and other.name.lower() == name.lower():
            noun = "pool" if kind == LaneKind.POOL.value else "lane"
            raise RuleError(f"This workflow already has a {noun} with that name here.", 400)
    return name


def _check_pool_and_area(held: shapes.Loaded, kind: str, pool_id: uuid.UUID | None, area_id: uuid.UUID | None) -> None:
    """Rejects a pool or area that does not belong where it is named.

    Raises:
        RuleError: 400.
    """
    if kind == LaneKind.POOL.value:
        if pool_id is not None or area_id is not None:
            raise RuleError("A pool has neither a pool nor an area.", 400)
        return
    if pool_id is not None and not any(
        lane.id == pool_id and lane.kind == LaneKind.POOL.value for lane in held.lanes
    ):
        raise RuleError("The pool of a lane must be a pool of this workflow.", 400)
    if area_id is not None and not any(area.id == area_id for area in held.areas):
        raise RuleError("The area of a lane must be an area of this workflow.", 400)


def add_lane(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: LaneCreate,
) -> WorkflowLane:
    """Adds a pool after the existing ones, or a lane after the lanes of its pool. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank or repeated name, a pool or area that is not the workflow's, or too many.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    kind = payload.kind.value
    name = _check_lane_name(held.lanes, payload.name, kind, payload.pool_id, None)
    _check_pool_and_area(held, kind, payload.pool_id, payload.area_id)
    if len(held.lanes) >= MAX_LANES:
        raise RuleError(f"A workflow holds at most {MAX_LANES} pools and lanes.", 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    lane = WorkflowLane(
        workflow_id=workflow.id, name=name, kind=kind, pool_id=payload.pool_id, area_id=payload.area_id,
        position=len(_scope_of(held.lanes, WorkflowLane(kind=kind, pool_id=payload.pool_id))),
    )
    db.add(lane)
    db.flush()
    touch(workflow)
    audit_workflow(db, workflow, "lane_added", actor, owner, lane_id=str(lane.id))
    return lane


def update_lane(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, lane_id: uuid.UUID, payload: LaneUpdate,
) -> WorkflowLane:
    """Renames, moves between pools or areas, or reorders a lane. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank or repeated name or a pool or area that is not the workflow's.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    lane = _get_lane(held, lane_id)
    given = payload.model_fields_set
    changes: dict[str, Any] = {}
    pool_id = payload.pool_id if "pool_id" in given else lane.pool_id
    area_id = payload.area_id if "area_id" in given else lane.area_id
    if payload.name is not None:
        changes["name"] = payload.name
    if "pool_id" in given:
        changes["pool_id"] = pool_id
    if "area_id" in given:
        changes["area_id"] = area_id
    _check_pool_and_area(held, lane.kind, pool_id, area_id)
    changes["name"] = _check_lane_name(held.lanes, changes.get("name", lane.name), lane.kind, pool_id, lane.id)
    moving = payload.position is not None and payload.position != lane.position
    if _differing(lane, changes) or moving:
        transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow) if "pool_id" in _differing(lane, changes) else None
    changed = _changed(lane, changes)
    if "pool_id" in changed:
        # Leaving a pool puts the lane last in its new scope.
        lane.position = len(_scope_of(held.lanes, lane)) - 1
    if moving:
        assert payload.position is not None
        _place(_scope_of(held.lanes, lane), lane, payload.position)
        changed.append("position")
    if changed:
        _clear_moved_positions(db, workflow, before)
        touch(workflow)
        audit_workflow(db, workflow, "lane_updated", actor, owner, lane_id=str(lane.id), fields=sorted(changed))
    db.flush()
    return lane


def set_lane_actor(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, lane_id: uuid.UUID,
    payload: LaneActorUpdate,
) -> WorkflowLane:
    """Names the record a lane stands for, or clears it, and keeps the workflow's links in step. The caller commits.

    Raises:
        RuleError: 404 if the lane is absent or the record may not be named here.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    lane = _get_lane(shapes.load(db, workflow, with_flows=False), lane_id)
    wanted = None if payload.actor is None else (payload.actor.type, payload.actor.id)
    held = None if lane.actor_id is None else (lane.actor_type, lane.actor_id)
    if wanted == held:
        return lane
    if wanted is not None:
        actors.require_nameable(db, actor, owner, wanted)
    transitions.reopen_for_change(db, owner, actor, workflow)
    lane.actor_type, lane.actor_id = wanted if wanted is not None else (None, None)
    touch(workflow)
    audit_workflow(db, workflow, "lane_updated", actor, owner, lane_id=str(lane.id), fields=["actor"])
    actors.sync_links(db, owner, actor, workflow)
    return lane


def delete_lane(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, lane_id: uuid.UUID) -> None:
    """Deletes a lane, or a pool with its lanes; steps that were set in one stay, continuing the step before them. The
    caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    lane = _get_lane(held, lane_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow)
    gone = [lane] if lane.kind == LaneKind.LANE.value else [lane, *(o for o in held.lanes if o.pool_id == lane.id)]
    named = any(item.actor_id is not None for item in gone)
    gone_ids = {item.id for item in gone}
    audit_workflow(db, workflow, "lane_deleted", actor, owner, lane_id=str(lane.id), lanes=len(gone))
    for step in held.steps:
        if step.lane_id in gone_ids:
            step.lane_id = None
    for item in reversed(gone):
        db.delete(item)
    db.flush()
    survivors = [other for other in held.lanes if other.id not in gone_ids]
    for scope in (
        [o for o in survivors if o.kind == LaneKind.POOL.value],
        *({p: [o for o in survivors if o.pool_id == p] for p in {o.pool_id for o in survivors}}.values()),
    ):
        _renumber(sorted(scope, key=lambda o: (o.position, str(o.id))))
    _clear_moved_positions(db, workflow, before)
    touch(workflow)
    db.flush()
    if named:
        actors.sync_links(db, owner, actor, workflow)


# --- Areas -----------------------------------------------------------------


def _get_area(held: shapes.Loaded, area_id: uuid.UUID) -> WorkflowArea:
    """An area of the loaded workflow.

    Raises:
        RuleError: 404 if the workflow has no such area.
    """
    area = next((a for a in held.areas if a.id == area_id), None)
    if area is None:
        raise RuleError("Area not found.", 404)
    return area


def _check_area_name(areas: Sequence[WorkflowArea], name: str, area_id: uuid.UUID | None) -> str:
    """An area name that is not blank and not used by another area.

    Raises:
        RuleError: 400.
    """
    name = name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    if any(a.id != area_id and a.name.lower() == name.lower() for a in areas):
        raise RuleError("This workflow already has an area with that name.", 400)
    return name


def add_area(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: AreaCreate,
) -> WorkflowArea:
    """Adds an area after the existing ones. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank or repeated name, or too many areas.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    name = _check_area_name(held.areas, payload.name, None)
    if len(held.areas) >= MAX_AREAS:
        raise RuleError(f"A workflow holds at most {MAX_AREAS} areas.", 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    area = WorkflowArea(
        workflow_id=workflow.id, name=name, position=len(held.areas), line_above=payload.line_above,
        line_label=payload.line_label.strip(),
    )
    db.add(area)
    db.flush()
    touch(workflow)
    audit_workflow(db, workflow, "area_added", actor, owner, area_id=str(area.id))
    return area


def add_standard_areas(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID,
) -> list[WorkflowArea]:
    """Adds the standard areas of a service blueprint that the workflow does not have by name, after its own. The caller
    commits.

    Raises:
        RuleError: 404 if absent; 400 for too many areas.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    present = {a.name.lower() for a in held.areas}
    missing = [(name, line) for name, line in STANDARD_AREAS if name.lower() not in present]
    if len(held.areas) + len(missing) > MAX_AREAS:
        raise RuleError(f"A workflow holds at most {MAX_AREAS} areas.", 400)
    if not missing:
        return list(held.areas)
    transitions.reopen_for_change(db, owner, actor, workflow)
    added = [
        WorkflowArea(
            workflow_id=workflow.id, name=name, position=len(held.areas) + offset, line_above=bool(line), line_label=line,
        )
        for offset, (name, line) in enumerate(missing)
    ]
    db.add_all(added)
    db.flush()
    touch(workflow)
    audit_workflow(db, workflow, "areas_added", actor, owner, areas=len(added))
    return [*held.areas, *added]


def update_area(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, area_id: uuid.UUID, payload: AreaUpdate,
) -> WorkflowArea:
    """Renames, reorders or changes the line of an area. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank or repeated name.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    area = _get_area(held, area_id)
    changes: dict[str, Any] = {}
    if payload.name is not None:
        changes["name"] = _check_area_name(held.areas, payload.name, area.id)
    if payload.line_above is not None:
        changes["line_above"] = payload.line_above
    if payload.line_label is not None:
        changes["line_label"] = payload.line_label.strip()
    moving = payload.position is not None and payload.position != area.position
    if _differing(area, changes) or moving:
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(area, changes)
    if moving:
        assert payload.position is not None
        _place(held.areas, area, payload.position)
        changed.append("position")
    if changed:
        touch(workflow)
        audit_workflow(db, workflow, "area_updated", actor, owner, area_id=str(area.id), fields=sorted(changed))
    db.flush()
    return area


def delete_area(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, area_id: uuid.UUID) -> None:
    """Deletes an area; its lanes stay, in no area. The caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    area = _get_area(held, area_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    audit_workflow(db, workflow, "area_deleted", actor, owner, area_id=str(area.id))
    for lane in held.lanes:
        if lane.area_id == area.id:
            lane.area_id = None
    db.delete(area)
    db.flush()
    _renumber(a for a in held.areas if a.id != area.id)
    touch(workflow)
    db.flush()


# --- Stages ----------------------------------------------------------------


def _get_stage(held: shapes.Loaded, stage_id: uuid.UUID) -> WorkflowStage:
    """A stage of the loaded workflow.

    Raises:
        RuleError: 404 if the workflow has no such stage.
    """
    stage = next((s for s in held.stages if s.id == stage_id), None)
    if stage is None:
        raise RuleError("Stage not found.", 404)
    return stage


def add_stage(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: StageCreate,
) -> WorkflowStage:
    """Adds a stage after the existing ones. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name or too many stages.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    name = payload.name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    held = shapes.load(db, workflow, with_flows=False)
    if len(held.stages) >= MAX_STAGES:
        raise RuleError(f"A workflow holds at most {MAX_STAGES} stages.", 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    stage = WorkflowStage(workflow_id=workflow.id, name=name, position=len(held.stages))
    db.add(stage)
    db.flush()
    touch(workflow)
    audit_workflow(db, workflow, "stage_added", actor, owner, stage_id=str(stage.id))
    return stage


def update_stage(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, stage_id: uuid.UUID, payload: StageUpdate,
) -> WorkflowStage:
    """Renames or reorders a stage. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    stage = _get_stage(held, stage_id)
    changes: dict[str, Any] = {}
    if payload.name is not None:
        if not payload.name.strip():
            raise RuleError("A name is required.", 400)
        changes["name"] = payload.name.strip()
    moving = payload.position is not None and payload.position != stage.position
    if _differing(stage, changes) or moving:
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(stage, changes)
    if moving:
        assert payload.position is not None
        _place(held.stages, stage, payload.position)
        changed.append("position")
    if changed:
        touch(workflow)
        audit_workflow(db, workflow, "stage_updated", actor, owner, stage_id=str(stage.id), fields=sorted(changed))
    db.flush()
    return stage


def delete_stage(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, stage_id: uuid.UUID) -> None:
    """Deletes a stage; steps set in it stay, continuing the step before them. The caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow, with_flows=False)
    stage = _get_stage(held, stage_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    audit_workflow(db, workflow, "stage_deleted", actor, owner, stage_id=str(stage.id))
    for step in held.steps:
        if step.stage_id == stage.id:
            step.stage_id = None
    db.delete(stage)
    db.flush()
    _renumber(s for s in held.stages if s.id != stage.id)
    touch(workflow)
    db.flush()


# --- Steps -----------------------------------------------------------------


def _siblings(held: shapes.Loaded, parent_id: uuid.UUID | None, without: uuid.UUID | None = None) -> list[WorkflowStep]:
    """The steps under `parent_id`, in order, leaving out `without`."""
    return sorted(
        (s for s in held.steps if s.parent_step_id == parent_id and s.id != without),
        key=lambda s: (s.position, str(s.id)),
    )


def _descendant_ids(held: shapes.Loaded, step_id: uuid.UUID) -> set[uuid.UUID]:
    """The ids of every step below `step_id`."""
    found: set[uuid.UUID] = set()
    waiting = [step_id]
    while waiting:
        parent = waiting.pop()
        for child in held.steps:
            if child.parent_step_id == parent and child.id not in found:
                found.add(child.id)
                waiting.append(child.id)
    return found


def _height(held: shapes.Loaded, step_id: uuid.UUID) -> int:
    """How many levels of steps lie below `step_id`."""
    below = [s for s in held.steps if s.parent_step_id == step_id]
    return 0 if not below else 1 + max(_height(held, s.id) for s in below)


def _check_parent(held: shapes.Loaded, parent_id: uuid.UUID | None, *, moving: uuid.UUID | None = None) -> None:
    """Rejects a parent that cannot take child steps, or that would nest too deeply or make a cycle.

    Args:
        held: The workflow's content.
        parent_id: The new parent, or `None` for the top level.
        moving: The step being moved, whose own height counts towards the depth.

    Raises:
        RuleError: 400, or 404 for a parent that is not a step of the workflow.
    """
    height = 0 if moving is None else _height(held, moving)
    if parent_id is None:
        return
    parent = next((s for s in held.steps if s.id == parent_id), None)
    if parent is None:
        raise RuleError("The parent must be a step of this workflow.", 404)
    if moving is not None and (parent_id == moving or parent_id in _descendant_ids(held, moving)):
        raise RuleError("A step cannot be moved under itself or one of its own child steps.", 400)
    if parent.step_type not in _PARENTS:
        raise RuleError("Only a task, a transaction or an ad-hoc sub-process can have child steps.", 400)
    if parent.called_workflow_id is not None:
        raise RuleError("A step that calls a workflow cannot have child steps.", 400)
    if held.resolved.effective[str(parent.id)].depth + 1 + height >= MAX_DEPTH:
        raise RuleError(f"Steps nest at most {MAX_DEPTH} levels deep.", 400)


def _index_for(
    held: shapes.Loaded, parent_id: uuid.UUID | None, position: int | None, after_step_id: uuid.UUID | None,
    *, moving: uuid.UUID | None = None,
) -> tuple[uuid.UUID | None, int]:
    """The parent and index a step takes: after `after_step_id`, else at `position` under `parent_id`, else last.

    Raises:
        RuleError: 400 when `after_step_id` is not a step of the workflow or lies under another parent than the one named.
    """
    if after_step_id is not None:
        anchor = next((s for s in held.steps if s.id == after_step_id), None)
        if anchor is None or after_step_id == moving:
            raise RuleError("The step to place this one after must be another step of this workflow.", 400)
        if parent_id is not None and anchor.parent_step_id != parent_id:
            raise RuleError("The step to place this one after is not under that parent.", 400)
        siblings = _siblings(held, anchor.parent_step_id, moving)
        return anchor.parent_step_id, 1 + next(i for i, s in enumerate(siblings) if s.id == anchor.id)
    siblings = _siblings(held, parent_id, moving)
    return parent_id, len(siblings) if position is None else min(position, len(siblings))


def _check_place(held: shapes.Loaded, lane_id: uuid.UUID | None, stage_id: uuid.UUID | None) -> None:
    """Rejects a lane or stage that is not the workflow's.

    Raises:
        RuleError: 404.
    """
    if lane_id is not None:
        _get_lane(held, lane_id)
    if stage_id is not None:
        _get_stage(held, stage_id)


def add_step(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: StepCreate,
) -> WorkflowStep:
    """Adds a step to the outline. The caller commits.

    Raises:
        RuleError: 404 if the workflow, lane, stage or parent is absent; 400 for a blank name, a parent that cannot take
            children, a call that is not allowed or too many steps.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    name = payload.name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    held = shapes.load(db, workflow, with_flows=False)
    if len(held.steps) >= MAX_STEPS:
        raise RuleError(f"A workflow holds at most {MAX_STEPS} steps.", 400)
    _check_flow_role(payload.step_type.value, payload.flow_role.value)
    _check_place(held, payload.lane_id, payload.stage_id)
    _check_not_after_end(held, payload)
    parent_id, index = _index_for(held, payload.parent_step_id, payload.position, payload.after_step_id)
    _check_parent(held, parent_id)
    if payload.called_workflow_id is not None:
        calls.check_call(db, owner, actor, workflow, payload.step_type.value, payload.called_workflow_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow) if payload.lane_id is not None else None
    siblings = _siblings(held, parent_id)
    step = WorkflowStep(
        workflow_id=workflow.id, **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
        name=name, description=payload.description, step_type=payload.step_type.value,
        flow_role=payload.flow_role.value, parent_step_id=parent_id, position=len(siblings), lane_id=payload.lane_id,
        stage_id=payload.stage_id, creator_id=actor.id,
        called_workflow_id=payload.called_workflow_id,
    )
    db.add(step)
    db.flush()
    if index < len(siblings):
        _place([*siblings, step], step, index)
    _clear_moved_positions(db, workflow, before)
    made = _connect_new_step(db, workflow, step, payload.connections) if payload.connections else []
    touch(workflow)
    detail: dict[str, Any] = {"workflow_id": str(workflow.id)}
    if made:
        detail["flow_ids"] = [str(f.id) for f in made]
    audit_step(db, step, "created", actor, owner, **detail)
    db.flush()
    return step


def _check_not_after_end(held: shapes.Loaded, payload: StepCreate) -> None:
    """Refuses `after_step_id` naming an event whose role ends the flow when nothing connects into the new step: such an
    event has no exit, so the order would leave the step with no way in.

    Raises:
        RuleError: 400.
    """
    anchor = next((s for s in held.steps if s.id == payload.after_step_id), None)
    if anchor is None or anchor.step_type != StepType.EVENT.value or anchor.flow_role != FlowRole.END.value:
        return
    if any(c.direction == "from" for c in payload.connections):
        return
    raise RuleError(
        f'"{anchor.name}" ends the flow, so a step placed after it would not be connected. Give the step a connection '
        "from another step, or place it by position.",
        400,
    )


def _connect_new_step(
    db: Session, workflow: Workflow, step: WorkflowStep, connections: Sequence[StepConnectionCreate],
) -> list[WorkflowFlow]:
    """Makes the connections of a step added in this request, each checked against the notation as the content will stand.

    Returns:
        The connections made, in the order given.

    Raises:
        RuleError: 400 for an end that is not a step of the workflow, a connection BPMN does not allow, a repeated
            connection or too many connections.
    """
    held = shapes.load(db, workflow)
    if len(held.flows) + len(connections) > MAX_FLOWS:
        raise RuleError(f"A workflow holds at most {MAX_FLOWS} explicit connections.", 400)
    made: list[WorkflowFlow] = []
    for item in connections:
        source, target = (item.step_id, step.id) if item.direction == "from" else (step.id, item.step_id)
        label = item.label.strip()
        problem = _flow_problem(held, item.flow_kind.value, source, target, label, None)
        if problem is not None:
            raise RuleError(problem, 400)
        flow = WorkflowFlow(
            workflow_id=workflow.id, source_step_id=source, target_step_id=target, flow_kind=item.flow_kind.value,
            label=label,
        )
        db.add(flow)
        db.flush()
        held.flows.append(flow)
        made.append(flow)
    return made


def _locked_step(db: Session, owner: RecordOwner, step_id: uuid.UUID) -> tuple[Workflow, WorkflowStep]:
    """The owner's step with its workflow, locked from the workflow down.

    Raises:
        RuleError: 404 if the step is absent or deleted.
    """
    workflow_id = db.scalar(select(WorkflowStep.workflow_id).where(
        WorkflowStep.id == step_id, owner.holds(WorkflowStep), WorkflowStep.removed_at.is_(None),
    ))
    if workflow_id is None:
        raise RuleError("Step not found.", 404)
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    return workflow, get_step(db, owner, step_id, lock=True)


def update_step(
    db: Session, owner: RecordOwner, actor: User, step_id: uuid.UUID, payload: StepUpdate,
) -> WorkflowStep:
    """Applies the fields the payload names. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for an invalid value.
    """
    workflow, step = _locked_step(db, owner, step_id)
    check_version(step, payload.row_version)
    given = payload.model_fields_set
    changes: dict[str, Any] = {}
    if payload.name is not None:
        if not payload.name.strip():
            raise RuleError("A name is required.", 400)
        changes["name"] = payload.name.strip()
    if payload.description is not None:
        changes["description"] = payload.description
    if payload.step_type is not None:
        changes["step_type"] = payload.step_type.value
    if payload.flow_role is not None:
        changes["flow_role"] = payload.flow_role.value
    wants: set[str] = {name for name in ("lane_id", "stage_id", "called_workflow_id") if name in given}
    if payload.step_type is not None:
        wants.add("step_type")
    held = shapes.load(db, workflow) if wants else None
    if held is not None:
        _check_place(
            held, payload.lane_id if "lane_id" in given else None, payload.stage_id if "stage_id" in given else None,
        )
    if "lane_id" in given:
        changes["lane_id"] = payload.lane_id
    if "stage_id" in given:
        changes["stage_id"] = payload.stage_id
    step_type = changes.get("step_type", step.step_type)
    if "flow_role" in changes:
        _check_flow_role(step_type, changes["flow_role"])
    elif step_type != StepType.EVENT.value and step.flow_role != FlowRole.AUTOMATIC.value:
        changes["flow_role"] = FlowRole.AUTOMATIC.value
    has_children = held is not None and str(step.id) in held.resolved.containers
    if payload.step_type is not None and has_children and step_type not in _PARENTS:
        raise RuleError("A step with child steps must stay a task, a transaction or an ad-hoc sub-process.", 400)
    if "called_workflow_id" in given and payload.called_workflow_id != step.called_workflow_id:
        # An unchanged call is not checked again: the editor need not be able to open what it calls.
        if payload.called_workflow_id is not None:
            calls.check_call(
                db, owner, actor, workflow, step_type, payload.called_workflow_id, has_children=has_children,
            )
        changes["called_workflow_id"] = payload.called_workflow_id
    elif step.called_workflow_id is not None and not calls.may_call(step_type):
        changes["called_workflow_id"] = None
    if {"bpmn_x", "bpmn_y"} & given:
        x = payload.bpmn_x if "bpmn_x" in given else step.bpmn_x
        y = payload.bpmn_y if "bpmn_y" in given else step.bpmn_y
        if (x is None) != (y is None):
            raise RuleError("Give both coordinates of a BPMN position, or neither.", 400)
        if x is not None and y is not None and max(abs(x), abs(y)) > _MAX_COORDINATE:
            raise RuleError("That BPMN position is outside the drawing.", 400)
        changes.update(bpmn_x=x, bpmn_y=y)
    # A saved position is not part of the workflow's content, so placing a shape is not a change to review.
    if any(name not in ("bpmn_x", "bpmn_y") for name in _differing(step, changes)):
        transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow) if {"lane_id"} & set(_differing(step, changes)) else None
    changed = _changed(step, changes)
    if "step_type" in changed:
        assert held is not None
        _check_failure_paths(db, step, held, step.step_type)
        if step.step_type in _NOT_HANDLERS:
            forget_handler(workflow, [step.id])
    if "lane_id" in changed:
        _clear_moved_positions(db, workflow, before)
    if changed:
        step.row_version += 1
        touch(workflow)
        audit_step(db, step, "updated", actor, owner, fields=sorted(changed))
    db.flush()
    return step


def move_step(
    db: Session, owner: RecordOwner, actor: User, step_id: uuid.UUID, payload: StepMove,
) -> WorkflowStep:
    """Moves a step to another place in the outline. Its connections name its id and are untouched; the connections the
    outline implies follow the new order. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a parent that cannot take the step.
    """
    workflow, step = _locked_step(db, owner, step_id)
    held = shapes.load(db, workflow)
    _check_parent(held, payload.parent_step_id, moving=step.id)
    parent_id, index = _index_for(held, payload.parent_step_id, payload.position, payload.after_step_id, moving=step.id)
    if parent_id != payload.parent_step_id:
        _check_parent(held, parent_id, moving=step.id)
    new_siblings = _siblings(held, parent_id, step.id)
    index = min(index, len(new_siblings))
    current = next((i for i, s in enumerate(_siblings(held, parent_id)) if s.id == step.id), None)
    if parent_id == step.parent_step_id and current == index:
        return step
    transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow)
    old_parent = step.parent_step_id
    old_siblings = _siblings(held, old_parent, step.id)
    step.parent_step_id = parent_id
    new_siblings.insert(index, step)
    _renumber(new_siblings)
    if old_parent != parent_id:
        _renumber(old_siblings)
    step.row_version += 1
    db.flush()
    _clear_moved_positions(db, workflow, before)
    touch(workflow)
    audit_step(db, step, "moved", actor, owner, parent_step_id=str(parent_id) if parent_id else None)
    db.flush()
    return step


def _delete_steps(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, held: shapes.Loaded, doomed: list[WorkflowStep],
) -> tuple[int, int]:
    """Soft-deletes `doomed` with their links and connections. Returns `(links removed, connections removed)`."""
    ids = {s.id for s in doomed}
    link_count = 0
    for step in doomed:
        found = get_all_links(db, STEP_ARTEFACT_TYPE, step.id, include_cross_project=True)
        link_count += len(found)
        for link in found:
            delete_link(db, link)
    flows = [f for f in held.flows if f.source_step_id in ids or f.target_step_id in ids]
    for flow in flows:
        db.delete(flow)
    forget_handler(workflow, ids)
    now = datetime.now(UTC)
    for step in doomed:
        step.removed_at = now
        step.row_version += 1
        step.parent_step_id = None if step.parent_step_id in ids else step.parent_step_id
    db.flush()
    return link_count, len(flows)


def delete_step(
    db: Session, owner: RecordOwner, actor: User, step_id: uuid.UUID, *, delete_links: bool = False,
    children: ChildrenChoice = "move_up",
) -> None:
    """Soft-deletes a step and removes its connections; its comments and tags stay with the deleted row. A step's child
    steps move up one level, or are deleted with it. The caller commits.

    Args:
        delete_links: Confirms the loss of the links and comments of every step deleted.
        children: What becomes of the child steps: `move_up` (the default) or `delete`.

    Raises:
        RuleError: 404 if absent.
        StepsInUse: A step to be deleted has links or comments and `delete_links` is false.
    """
    workflow, step = _locked_step(db, owner, step_id)
    held = shapes.load(db, workflow)
    below = _descendant_ids(held, step.id)
    doomed = [step, *(s for s in held.steps if s.id in below)] if children == "delete" else [step]
    if not delete_links:
        used = steps_in_use(db, doomed)
        if used:
            raise StepsInUse(used)
    transitions.reopen_for_change(db, owner, actor, workflow)
    before = _saved_pools(db, workflow)
    parent_id = step.parent_step_id
    siblings = _siblings(held, parent_id)
    direct = _siblings(held, step.id)
    links, flows = _delete_steps(db, owner, actor, workflow, held, doomed)
    if children == "move_up":
        for child in direct:
            child.parent_step_id = parent_id
        at = next(i for i, s in enumerate(siblings) if s.id == step.id)
        ordered = [*siblings[:at], *direct, *siblings[at + 1:]]
        _renumber(ordered)
    else:
        _renumber(s for s in siblings if s.id != step.id)
    db.flush()
    _clear_moved_positions(db, workflow, before)
    touch(workflow)
    audit_step(
        db, step, "deleted", actor, owner, links=links, flows=flows, children=children if direct else None,
        steps=len(doomed),
    )
    db.flush()


# --- Flows -----------------------------------------------------------------


def _get_flow(held: shapes.Loaded, flow_id: uuid.UUID) -> WorkflowFlow:
    """An explicit connection of the loaded workflow.

    Raises:
        RuleError: 404 if the workflow has no such connection.
    """
    flow = next((f for f in held.flows if f.id == flow_id), None)
    if flow is None:
        raise RuleError("Flow not found.", 404)
    return flow


def _flow_problem(
    held: shapes.Loaded, kind: str, source_id: uuid.UUID, target_id: uuid.UUID, label: str, flow_id: uuid.UUID | None,
) -> str | None:
    """Why BPMN notation does not allow this connection, or `None`.

    Raises:
        RuleError: 400 if an end is not a step of the workflow.
    """
    steps = {s.id: s for s in held.steps}
    if source_id not in steps or target_id not in steps:
        raise RuleError("Both ends of a connection must be steps of the same workflow.", 400)
    if source_id == target_id and kind == FlowKind.FAILURE.value:
        return "A failure path leads to another step."
    if any(
        f.id != flow_id and (f.source_step_id, f.target_step_id, f.flow_kind) == (source_id, target_id, kind)
        for f in held.flows
    ):
        return "That connection already exists."
    effective = held.resolved.effective
    same_pool = effective[str(source_id)].pool_id == effective[str(target_id)].pool_id
    return link_problem(
        kind, _derived_type(steps[source_id], held), _derived_type(steps[target_id], held), label, same_pool=same_pool,
    )


def add_flow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: FlowCreate,
) -> WorkflowFlow:
    """Connects two steps explicitly. The caller commits.

    Raises:
        RuleError: 404 if the workflow is absent; 400 if an end is not a step of the workflow or BPMN does not allow it.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow)
    if len(held.flows) >= MAX_FLOWS:
        raise RuleError(f"A workflow holds at most {MAX_FLOWS} explicit connections.", 400)
    label = payload.label.strip()
    problem = _flow_problem(
        held, payload.flow_kind.value, payload.source_step_id, payload.target_step_id, label, None,
    )
    if problem is not None:
        raise RuleError(problem, 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    flow = WorkflowFlow(
        workflow_id=workflow.id, source_step_id=payload.source_step_id, target_step_id=payload.target_step_id,
        flow_kind=payload.flow_kind.value, label=label,
    )
    db.add(flow)
    db.flush()
    touch(workflow)
    audit_workflow(db, workflow, "flow_added", actor, owner, flow_id=str(flow.id))
    return flow


def update_flow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, flow_id: uuid.UUID, payload: FlowUpdate,
) -> WorkflowFlow:
    """Changes a connection's ends, kind or label. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 if an end is not a step of the workflow or BPMN does not allow it.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    held = shapes.load(db, workflow)
    flow = _get_flow(held, flow_id)
    changes: dict[str, Any] = {}
    if payload.source_step_id is not None:
        changes["source_step_id"] = payload.source_step_id
    if payload.target_step_id is not None:
        changes["target_step_id"] = payload.target_step_id
    if payload.flow_kind is not None:
        changes["flow_kind"] = payload.flow_kind.value
    if payload.label is not None:
        changes["label"] = payload.label.strip()
    if _differing(flow, changes):
        problem = _flow_problem(
            held, changes.get("flow_kind", flow.flow_kind), changes.get("source_step_id", flow.source_step_id),
            changes.get("target_step_id", flow.target_step_id), changes.get("label", flow.label), flow.id,
        )
        if problem is not None:
            raise RuleError(problem, 400)
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(flow, changes)
    if changed:
        touch(workflow)
        audit_workflow(db, workflow, "flow_updated", actor, owner, flow_id=str(flow.id), fields=sorted(changed))
    db.flush()
    return flow


def delete_flow(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, flow_id: uuid.UUID) -> None:
    """Removes an explicit connection; the outline's implied connections then apply again. The caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    flow = _get_flow(shapes.load(db, workflow), flow_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    audit_workflow(db, workflow, "flow_deleted", actor, owner, flow_id=str(flow.id))
    db.delete(flow)
    touch(workflow)
    db.flush()
