"""
Module: modules.workflow_capture.records

The rules for workflows, their diagrams, steps, lanes, stages and flows, and the bulk reads behind their API shapes.

Responsibilities:
- Create, edit and delete each of them. Each change validates its references, advances `row_version` where there is one
  and writes one audit event holding ids and field names, never free text.
- Read lists in bulk (`workflow_outs`, `step_outs`, `diagram_outs`): one query per kind of related row.

Design decisions:
- A save of a workflow, diagram or step quotes the `row_version` it was based on (`VersionConflict` otherwise) and the
  row is locked while checked. A change to what a diagram holds locks the diagram and advances its `row_version`.
- Every write finds its record through its owner (`RecordOwner`), so another owner's record looks absent. A project also
  reads its organisation's workflows, but never changes them.
- A step is soft-deleted (`removed_at`) so its code is never reused. Deleting a step that has links or comments, alone or
  with its diagram or workflow, is refused (`StepsInUse`) unless the caller asks for the links to be removed with it
  (integrity: a recorded link is evidence that must not disappear as a side effect of tidying).
- A workflow is deleted only while it is a draft with no version being served.
- A change to a workflow's content first calls `transitions.reopen_for_change`; its accountable owner, tags, links,
  comments and attachments are not content. Locks are taken in the order workflow, diagram, step.
- A failure path starts at an activity and leads to another step. A step with one keeps a type that may have it.
- A workflow's default failure mode may name one of its steps as the handler, which needs the description too.
- A workflow may be derived from one in the same owner, in an ancestor or descendant project the caller can open, or (for
  a project's workflow) from the organisation's; the organisation's own only from the organisation's. A source the
  caller cannot open is shown as a locked reference.
- A step calls another diagram only as `calls` allows; a called diagram is not deleted.
- Events on a workflow's diagrams, lanes and flows are logged against the workflow, so its history shows them.
- A change to the steps or flows of a BPMN diagram is made to its document in the same transaction (`bpmn_write`).
- A new service blueprint starts with one lane for each area and one stage. Its lanes are kept in area order, so the
  three lines of the blueprint stay between the same areas. Deleting a lane or stage leaves its steps off the grid.

- A lane may stand for a record of another module (`actors`). The workflow is linked to every record its lanes name,
  so each change of lanes makes the links agree.

Dependencies: `_shared`, `actors`, `bpmn_write`, `bpmn_xml` (connection rules), `transitions`, `errors`, core `services.sequences`,
`principals`, `relationships`, `tags`, `placements`, `record_comments`, `external_references`, `files`,
`project_hierarchy`, `link_nesting`, `audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.models.file import FileAsset
from app.models.project import Project
from app.models.record_comment import RecordComment
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.workflow_capture import actors, bpmn_write, calls, transitions, versions
from app.modules.workflow_capture._shared import RecordOwner, organization_workflows_enabled, visible_to
from app.modules.workflow_capture.bpmn_xml import link_problem
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import (
    BlueprintArea,
    DiagramKind,
    FlowKind,
    LaneKind,
    StepType,
    WorkflowStatus,
)
from app.modules.workflow_capture.errors import RuleError, StepsInUse, VersionConflict
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFile,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import (
    DiagramCreate,
    DiagramOut,
    DiagramUpdate,
    FlowCreate,
    FlowOut,
    FlowUpdate,
    LaneActorUpdate,
    LaneCreate,
    LaneOut,
    LaneUpdate,
    ProposalOut,
    StageCreate,
    StageOut,
    StageUpdate,
    StepCreate,
    StepOut,
    StepUpdate,
    WorkflowCreate,
    WorkflowOut,
    WorkflowRef,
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
from app.services.principals import label_of, principal_columns, principal_labels, principal_ref, validate_principal
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids
from app.services.relationships import delete_link, get_all_links, get_links_touching_many
from app.services.sequences import generate_unique_code

#: The answer for a source workflow that does not exist and for one that may not be used, which must read the same.
SOURCE_REFUSED = "The source workflow does not exist or cannot be used here."
#: The longest chain of "derived from" followed when looking for a cycle.
_MAX_DERIVATION_DEPTH = 100

#: The step types a failure cannot be handled by.
_NOT_HANDLERS = frozenset({StepType.START_EVENT.value, StepType.ANNOTATION.value, StepType.DATA_OBJECT.value})
#: The fields of a workflow that say who answers for it, not what it says.
_OWNER_FIELDS = ("owner_type", "owner_id")

_Positioned = TypeVar("_Positioned", WorkflowDiagram, WorkflowLane, WorkflowStage, WorkflowStep)

#: Each area's place from the top of a service blueprint.
AREA_ORDER: dict[str | None, int] = {area.value: number for number, area in enumerate(BlueprintArea)}
#: The lanes a new service blueprint starts with.
DEFAULT_BLUEPRINT_LANES: tuple[tuple[BlueprintArea, str], ...] = (
    (BlueprintArea.PHYSICAL_EVIDENCE, "Physical evidence"),
    (BlueprintArea.CUSTOMER_ACTIONS, "Customer actions"),
    (BlueprintArea.FRONTSTAGE_ACTIONS, "Frontstage actions"),
    (BlueprintArea.BACKSTAGE_ACTIONS, "Backstage actions"),
    (BlueprintArea.SUPPORT_PROCESSES, "Support processes"),
)
DEFAULT_STAGE_NAME = "Stage 1"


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


def get_diagram(db: Session, workflow: Workflow, diagram_id: uuid.UUID, *, lock: bool = False) -> WorkflowDiagram:
    """A diagram of `workflow`.

    Raises:
        RuleError: 404 if the workflow has no such diagram.
    """
    query = select(WorkflowDiagram).where(WorkflowDiagram.id == diagram_id, WorkflowDiagram.workflow_id == workflow.id)
    diagram = db.scalar(query.with_for_update() if lock else query)
    if diagram is None:
        raise RuleError("Diagram not found.", 404)
    return diagram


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
        select(WorkflowStep)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowStep.diagram_id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .where(owner.holds(WorkflowStep), WorkflowStep.removed_at.is_(None))
    )
    if workflow_id is not None:
        query = query.where(Workflow.id == workflow_id)
    elif not include_archived:
        query = query.where(Workflow.status != WorkflowStatus.ARCHIVED.value)
    return list(db.scalars(query.order_by(WorkflowStep.unique_code, WorkflowStep.id)))


def diagrams_of(db: Session, workflow_id: uuid.UUID, *, drawings: bool = False) -> list[WorkflowDiagram]:
    """A workflow's diagrams in order, with their documents when `drawings` is set."""
    query = (
        select(WorkflowDiagram).where(WorkflowDiagram.workflow_id == workflow_id)
        .order_by(WorkflowDiagram.position, WorkflowDiagram.created_at, WorkflowDiagram.id)
    )
    return list(db.scalars(query.options(undefer(WorkflowDiagram.diagram_xml)) if drawings else query))


def _steps_of_diagram(db: Session, diagram_id: uuid.UUID) -> list[WorkflowStep]:
    """A diagram's live steps in outline order."""
    return list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id == diagram_id, WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))


def _lanes_of_diagram(db: Session, diagram_id: uuid.UUID) -> list[WorkflowLane]:
    """A diagram's lanes in order."""
    return list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id == diagram_id)
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ))


def stages_of_diagram(db: Session, diagram_id: uuid.UUID) -> list[WorkflowStage]:
    """A service blueprint's stages in order."""
    return list(db.scalars(
        select(WorkflowStage).where(WorkflowStage.diagram_id == diagram_id)
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    ))


def is_blueprint(diagram: WorkflowDiagram) -> bool:
    """Whether the diagram is a service blueprint."""
    return diagram.kind == DiagramKind.SERVICE_BLUEPRINT.value


# --- Shared checks ---------------------------------------------------------


def check_version(record: Workflow | WorkflowDiagram | WorkflowStep, row_version: int) -> None:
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


def touch_diagram(workflow: Workflow, diagram: WorkflowDiagram) -> None:
    """Marks a change to what a diagram holds."""
    diagram.row_version += 1
    workflow.updated_at = datetime.now(UTC)


def _place(items: Sequence[_Positioned], item: _Positioned, index: int) -> None:
    """Moves `item` to `index` among `items` and numbers them all from 0."""
    others = [other for other in items if other.id != item.id]
    others.insert(min(index, len(others)), item)
    for position, other in enumerate(others):
        if other.position != position:
            other.position = position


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


def failure_flow_problem(source: WorkflowStep, target: WorkflowStep) -> str | None:
    """Why a failure path cannot run from `source` to `target`, or `None` when it can."""
    if source.id == target.id:
        return "A failure path leads to another step."
    return link_problem(FlowKind.FAILURE.value, source.step_type, target.step_type)


def can_handle_failure(step_type: str) -> bool:
    """Whether a step of this type may handle a failure."""
    return step_type not in _NOT_HANDLERS


def _check_handler(db: Session, workflow: Workflow, step_id: uuid.UUID) -> None:
    """Rejects a default failure handler that is not a step of the workflow able to handle a failure.

    Raises:
        RuleError: 400.
    """
    step_type = db.scalar(
        select(WorkflowStep.step_type).join(WorkflowDiagram, WorkflowDiagram.id == WorkflowStep.diagram_id)
        .where(
            WorkflowStep.id == step_id, WorkflowStep.removed_at.is_(None), WorkflowDiagram.workflow_id == workflow.id,
        )
    )
    if step_type is None:
        raise RuleError("The step that handles failures must be a step of this workflow.", 400)
    if not can_handle_failure(step_type):
        raise RuleError("A start event, an annotation or a data object cannot handle a failure.", 400)


def forget_handler(workflow: Workflow, step_ids: Iterable[uuid.UUID]) -> None:
    """Clears the default failure handler when it is among the steps being deleted."""
    if workflow.default_failure_step_id in set(step_ids):
        workflow.default_failure_step_id = None
        workflow.row_version += 1


def _check_failure_paths(db: Session, step: WorkflowStep, step_type: str) -> None:
    """Rejects a change of type that a failure path or the default failure mode of the step does not allow.

    Raises:
        RuleError: 400.
    """
    flows = db.scalars(select(WorkflowFlow).where(
        (WorkflowFlow.source_step_id == step.id) | (WorkflowFlow.target_step_id == step.id),
        WorkflowFlow.flow_kind == FlowKind.FAILURE.value,
    ).order_by(WorkflowFlow.id))
    for flow in flows:
        starts = flow.source_step_id == step.id
        problem = link_problem(
            FlowKind.FAILURE.value, step_type if starts else StepType.TASK.value,
            StepType.TASK.value if starts else step_type,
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


def _forget_steps(db: Session, diagram_ids: Sequence[uuid.UUID], *, delete_links: bool) -> int:
    """Prepares the deletion of every step of the diagrams, deleted ones included.

    Returns:
        How many steps will go.

    Raises:
        StepsInUse: A live step has links or comments and `delete_links` is false.
    """
    if not diagram_ids:
        return 0
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id.in_(diagram_ids)).order_by(WorkflowStep.id)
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
    """Deletes a draft workflow with its diagrams, steps, lanes, flows and attachments. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 if it is not a draft.
        StepsInUse: A step has links or comments and `delete_links` is false.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    if workflow.status != WorkflowStatus.DRAFT.value:
        raise RuleError("Only a draft workflow can be deleted.", 409)
    if workflow.active_version_id is not None:
        raise RuleError("An active version is still in use: discard the revision or archive the workflow first.", 409)
    diagram_ids = [d.id for d in diagrams_of(db, workflow.id)]
    calls.require_not_called(
        db, actor, owner, diagram_ids, remedy="deleting the workflow", within_workflow=workflow.id,
    )
    step_count = _forget_steps(db, diagram_ids, delete_links=delete_links)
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


# --- Diagrams --------------------------------------------------------------


def _clean_diagram_name(db: Session, workflow_id: uuid.UUID, name: str, diagram_id: uuid.UUID | None) -> str:
    """A diagram name that is not blank and not used by another diagram of the workflow."""
    name = name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    query = select(WorkflowDiagram.id).where(
        WorkflowDiagram.workflow_id == workflow_id, func.lower(WorkflowDiagram.name) == name.lower(),
    )
    if diagram_id is not None:
        query = query.where(WorkflowDiagram.id != diagram_id)
    if db.scalar(query) is not None:
        raise RuleError("This workflow already has a diagram with that name.", 400)
    return name


def _make_primary(db: Session, diagram: WorkflowDiagram) -> None:
    """Makes `diagram` the workflow's only primary diagram."""
    for other in diagrams_of(db, diagram.workflow_id):
        other.is_primary = other.id == diagram.id


def _start_blueprint(db: Session, diagram: WorkflowDiagram) -> None:
    """Gives a new service blueprint its starting lanes and stage."""
    for position, (area, name) in enumerate(DEFAULT_BLUEPRINT_LANES):
        db.add(WorkflowLane(
            diagram_id=diagram.id, name=name, kind=LaneKind.LANE.value, area=area.value, position=position,
        ))
    db.add(WorkflowStage(diagram_id=diagram.id, name=DEFAULT_STAGE_NAME, position=0))
    db.flush()


def add_diagram(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, payload: DiagramCreate,
) -> WorkflowDiagram:
    """Adds a diagram after the existing ones; the first one is the primary. The caller commits.

    Raises:
        RuleError: 404 if the workflow is absent; 400 for a blank or repeated name.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    existing = diagrams_of(db, workflow.id)
    name = _clean_diagram_name(db, workflow.id, payload.name, None)
    transitions.reopen_for_change(db, owner, actor, workflow)
    diagram = WorkflowDiagram(workflow_id=workflow.id, name=name, kind=payload.kind.value, position=len(existing))
    bpmn_write.start_drawing(diagram)
    db.add(diagram)
    db.flush()
    if is_blueprint(diagram):
        _start_blueprint(db, diagram)
    if payload.is_primary or not existing:
        _make_primary(db, diagram)
    workflow.updated_at = datetime.now(UTC)
    audit_workflow(db, workflow, "diagram_added", actor, owner, diagram_id=str(diagram.id), kind=diagram.kind)
    db.flush()
    return diagram


def update_diagram(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DiagramUpdate,
) -> WorkflowDiagram:
    """Renames, reorders or makes primary. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for an invalid name.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    diagram = get_diagram(db, workflow, diagram_id, lock=True)
    check_version(diagram, payload.row_version)
    changed: list[str] = []
    name = None if payload.name is None else _clean_diagram_name(db, workflow.id, payload.name, diagram.id)
    if (
        (name is not None and name != diagram.name)
        or (payload.position is not None and payload.position != diagram.position)
        or (payload.is_primary is not None and payload.is_primary != diagram.is_primary)
    ):
        transitions.reopen_for_change(db, owner, actor, workflow)
    if name is not None:
        changed += _changed(diagram, {"name": name})
    if payload.position is not None and payload.position != diagram.position:
        _place(diagrams_of(db, workflow.id), diagram, payload.position)
        changed.append("position")
    if payload.is_primary is not None and payload.is_primary != diagram.is_primary:
        if payload.is_primary:
            _make_primary(db, diagram)
        else:
            diagram.is_primary = False
        changed.append("is_primary")
    if changed:
        touch_diagram(workflow, diagram)
        audit_workflow(db, workflow, "diagram_updated", actor, owner, diagram_id=str(diagram.id), fields=sorted(changed))
    db.flush()
    return diagram


def delete_diagram(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, *,
    delete_links: bool = False,
) -> None:
    """Deletes a diagram with what it holds; the next one becomes primary if it was. The caller commits.

    Raises:
        RuleError: 404 if absent.
        StepsInUse: A step has links or comments and `delete_links` is false.
    """
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    diagram = get_diagram(db, workflow, diagram_id, lock=True)
    calls.require_not_called(
        db, actor, owner, [diagram.id], remedy="deleting the diagram", within_diagrams=[diagram.id],
    )
    transitions.reopen_for_change(db, owner, actor, workflow)
    step_count = _forget_steps(db, [diagram.id], delete_links=delete_links)
    forget_handler(workflow, db.scalars(
        select(WorkflowStep.id).where(WorkflowStep.diagram_id == diagram.id).order_by(WorkflowStep.id)
    ))
    was_primary = diagram.is_primary
    audit_workflow(db, workflow, "diagram_deleted", actor, owner, diagram_id=str(diagram.id), steps=step_count)
    db.delete(diagram)
    db.flush()
    actors.sync_links(db, owner, actor, workflow)
    remaining = diagrams_of(db, workflow.id)
    for position, other in enumerate(remaining):
        other.position = position
    if was_primary and remaining:
        remaining[0].is_primary = True
    workflow.updated_at = datetime.now(UTC)
    db.flush()


def open_diagram(
    db: Session, owner: RecordOwner, workflow_id: uuid.UUID, diagram_id: uuid.UUID,
) -> tuple[Workflow, WorkflowDiagram]:
    """The owner's workflow and one of its diagrams, both locked for a change to what the diagram holds."""
    workflow = get_workflow(db, owner, workflow_id, lock=True)
    return workflow, get_diagram(db, workflow, diagram_id, lock=True)


# --- Lanes -----------------------------------------------------------------


def _follow_drawing(
    db: Session, diagram: WorkflowDiagram, lanes: Sequence[WorkflowLane], steps: Sequence[WorkflowStep] | None = None,
) -> None:
    """On a BPMN diagram, makes the lane rows and the lane of the steps those the drawing shows."""
    if not bpmn_write.is_drawn(diagram):
        return
    db.flush()
    bpmn_write.project_lanes(
        db, diagram, bpmn_write.document_of(diagram), lanes,
        _steps_of_diagram(db, diagram.id) if steps is None else steps,
    )


def _get_lane(db: Session, diagram: WorkflowDiagram, lane_id: uuid.UUID) -> WorkflowLane:
    """A lane of `diagram`.

    Raises:
        RuleError: 404 if the diagram has no such lane.
    """
    lane = db.scalar(select(WorkflowLane).where(WorkflowLane.id == lane_id, WorkflowLane.diagram_id == diagram.id))
    if lane is None:
        raise RuleError("Lane not found.", 404)
    return lane


def _check_area(diagram: WorkflowDiagram, kind: str, area: str | None) -> None:
    """Rejects an area where there is none to have, and a service blueprint lane without one.

    Raises:
        RuleError: 400.
    """
    if not is_blueprint(diagram):
        if area is not None:
            raise RuleError("Only a lane of a service blueprint has an area.", 400)
        return
    if kind != LaneKind.LANE.value:
        raise RuleError("A service blueprint has lanes, not pools.", 400)
    if area is None:
        raise RuleError("Choose the area of the service blueprint the lane belongs to.", 400)


def order_by_area(lanes: Sequence[WorkflowLane]) -> None:
    """Numbers a service blueprint's lanes from the top: by area, keeping their order within each."""
    ordered = sorted(lanes, key=lambda lane: (AREA_ORDER.get(lane.area, 0), lane.position))
    for position, lane in enumerate(ordered):
        if lane.position != position:
            lane.position = position


def add_lane(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: LaneCreate,
) -> WorkflowLane:
    """Adds a lane after the existing ones, on a service blueprint after those of its area. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name or a wrong area.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    name = payload.name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    area = payload.area.value if payload.area else None
    _check_area(diagram, payload.kind.value, area)
    transitions.reopen_for_change(db, owner, actor, workflow)
    existing = _lanes_of_diagram(db, diagram.id)
    lane = WorkflowLane(diagram_id=diagram.id, name=name, kind=payload.kind.value, area=area, position=len(existing))
    bpmn_write.draw_lane(diagram, lane)
    db.add(lane)
    db.flush()
    if is_blueprint(diagram):
        order_by_area([*existing, lane])
    _follow_drawing(db, diagram, [*existing, lane])
    touch_diagram(workflow, diagram)
    audit_workflow(db, workflow, "lane_added", actor, owner, diagram_id=str(diagram.id), lane_id=str(lane.id))
    db.flush()
    return lane


def update_lane(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, lane_id: uuid.UUID,
    payload: LaneUpdate,
) -> WorkflowLane:
    """Renames, retypes or reorders a lane. On a service blueprint a lane moves only within its area; changing the area
    moves it to that area. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name, a wrong area, a change of kind on a BPMN diagram, or a move the
            drawing does not allow.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    lane = _get_lane(db, diagram, lane_id)
    changes: dict[str, Any] = {}
    if payload.name is not None:
        if not payload.name.strip():
            raise RuleError("A name is required.", 400)
        changes["name"] = payload.name.strip()
    if payload.kind is not None:
        if bpmn_write.is_drawn(diagram) and payload.kind.value != lane.kind:
            raise RuleError("On a BPMN diagram a pool cannot become a lane, or a lane a pool.", 400)
        changes["kind"] = payload.kind.value
    if payload.area is not None:
        changes["area"] = payload.area.value
    _check_area(diagram, changes.get("kind", lane.kind), changes.get("area", lane.area))
    if _differing(lane, changes) or (payload.position is not None and payload.position != lane.position):
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(lane, changes)
    if "name" in changed:
        bpmn_write.redraw_lane(diagram, lane)
    if payload.position is not None and payload.position != lane.position:
        lanes = _lanes_of_diagram(db, diagram.id)
        if bpmn_write.is_drawn(diagram):
            other = lanes[min(payload.position, len(lanes) - 1)]
            bpmn_write.reorder_lane(diagram, lane, other)
            _follow_drawing(db, diagram, lanes)
        else:
            _place(lanes, lane, payload.position)
        changed.append("position")
    if is_blueprint(diagram) and {"area", "position"} & set(changed):
        order_by_area(_lanes_of_diagram(db, diagram.id))
    if changed:
        touch_diagram(workflow, diagram)
        audit_workflow(db, workflow, "lane_updated", actor, owner, lane_id=str(lane.id), fields=sorted(changed))
    db.flush()
    return lane


def set_lane_actor(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, lane_id: uuid.UUID,
    payload: LaneActorUpdate,
) -> WorkflowLane:
    """Names the record a lane stands for, or clears it, and keeps the workflow's links in step. The diagram's drawing
    and `row_version` stay as they are, as the actor is no part of the drawing. The caller commits.

    Raises:
        RuleError: 404 if the lane is absent or the record may not be named here.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    lane = _get_lane(db, diagram, lane_id)
    wanted = None if payload.actor is None else (payload.actor.type, payload.actor.id)
    held = None if lane.actor_id is None else (lane.actor_type, lane.actor_id)
    if wanted == held:
        return lane
    if wanted is not None:
        actors.require_nameable(db, actor, owner, wanted)
    transitions.reopen_for_change(db, owner, actor, workflow)
    lane.actor_type, lane.actor_id = wanted if wanted is not None else (None, None)
    workflow.updated_at = datetime.now(UTC)
    audit_workflow(db, workflow, "lane_updated", actor, owner, lane_id=str(lane.id), fields=["actor"])
    actors.sync_links(db, owner, actor, workflow)
    return lane


def delete_lane(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, lane_id: uuid.UUID,
) -> None:
    """Deletes a lane; its steps stay, in no lane, or on a BPMN diagram in the lane or pool that takes its room. The caller
    commits.

    Raises:
        RuleError: 404 if absent; 400 for a pool of a BPMN diagram that has steps in it and is not the only one.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    lane = _get_lane(db, diagram, lane_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    named = lane.actor_id is not None
    audit_workflow(db, workflow, "lane_deleted", actor, owner, diagram_id=str(diagram.id), lane_id=str(lane.id))
    if bpmn_write.is_drawn(diagram):
        existing = _lanes_of_diagram(db, diagram.id)
        bpmn_write.erase_lane(diagram, lane)
        _follow_drawing(db, diagram, existing)
    else:
        db.delete(lane)
        db.flush()
        for position, other in enumerate(_lanes_of_diagram(db, diagram.id)):
            other.position = position
    touch_diagram(workflow, diagram)
    db.flush()
    if named:
        actors.sync_links(db, owner, actor, workflow)


# --- Stages ----------------------------------------------------------------


def _get_stage(db: Session, diagram: WorkflowDiagram, stage_id: uuid.UUID) -> WorkflowStage:
    """A stage of `diagram`.

    Raises:
        RuleError: 404 if the diagram has no such stage.
    """
    stage = db.scalar(select(WorkflowStage).where(WorkflowStage.id == stage_id, WorkflowStage.diagram_id == diagram.id))
    if stage is None:
        raise RuleError("Stage not found.", 404)
    return stage


def add_stage(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: StageCreate,
) -> WorkflowStage:
    """Adds a stage to a service blueprint, after the existing ones. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name or a diagram of another kind.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    name = payload.name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    if not is_blueprint(diagram):
        raise RuleError("Only a service blueprint has stages.", 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    stage = WorkflowStage(diagram_id=diagram.id, name=name, position=len(stages_of_diagram(db, diagram.id)))
    db.add(stage)
    db.flush()
    touch_diagram(workflow, diagram)
    audit_workflow(db, workflow, "stage_added", actor, owner, diagram_id=str(diagram.id), stage_id=str(stage.id))
    db.flush()
    return stage


def update_stage(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, stage_id: uuid.UUID,
    payload: StageUpdate,
) -> WorkflowStage:
    """Renames or reorders a stage. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for a blank name.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    stage = _get_stage(db, diagram, stage_id)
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
        _place(stages_of_diagram(db, diagram.id), stage, payload.position)
        changed.append("position")
    if changed:
        touch_diagram(workflow, diagram)
        audit_workflow(db, workflow, "stage_updated", actor, owner, stage_id=str(stage.id), fields=sorted(changed))
    db.flush()
    return stage


def delete_stage(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, stage_id: uuid.UUID,
) -> None:
    """Deletes a stage; its steps stay, in no stage. The caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    stage = _get_stage(db, diagram, stage_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    audit_workflow(db, workflow, "stage_deleted", actor, owner, diagram_id=str(diagram.id), stage_id=str(stage.id))
    db.delete(stage)
    db.flush()
    for position, other in enumerate(stages_of_diagram(db, diagram.id)):
        other.position = position
    touch_diagram(workflow, diagram)
    db.flush()


# --- Steps -----------------------------------------------------------------


def add_step(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: StepCreate,
) -> WorkflowStep:
    """Adds a step. The caller commits.

    Raises:
        RuleError: 404 if the workflow, diagram, lane or stage is absent; 400 for a blank name.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    name = payload.name.strip()
    if not name:
        raise RuleError("A name is required.", 400)
    lane = _get_lane(db, diagram, payload.lane_id) if payload.lane_id is not None else None
    if payload.stage_id is not None:
        _get_stage(db, diagram, payload.stage_id)
    if payload.called_diagram_id is not None:
        calls.check_call(db, owner, actor, workflow, diagram, payload.step_type.value, payload.called_diagram_id)
    existing = _steps_of_diagram(db, diagram.id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    step = WorkflowStep(
        diagram_id=diagram.id, **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
        name=name, description=payload.description, step_type=payload.step_type.value, position=len(existing),
        lane_id=payload.lane_id, stage_id=payload.stage_id, creator_id=actor.id,
        called_diagram_id=payload.called_diagram_id,
    )
    bpmn_write.draw_step(diagram, step, lane)
    db.add(step)
    db.flush()
    if bpmn_write.is_drawn(diagram):
        _follow_drawing(db, diagram, _lanes_of_diagram(db, diagram.id), [step])
    if payload.position is not None and payload.position < len(existing):
        _place([*existing, step], step, payload.position)
    touch_diagram(workflow, diagram)
    audit_step(db, step, "created", actor, owner, workflow_id=str(workflow.id), diagram_id=str(diagram.id))
    db.flush()
    return step


def _locked_step(
    db: Session, owner: RecordOwner, step_id: uuid.UUID,
) -> tuple[Workflow, WorkflowDiagram, WorkflowStep]:
    """The owner's step with its workflow and diagram, locked from the workflow down.

    Raises:
        RuleError: 404 if the step is absent or deleted.
    """
    # query-order-ok: one row, the step id being unique
    found = db.execute(
        select(WorkflowDiagram.workflow_id, WorkflowDiagram.id)
        .join(WorkflowStep, WorkflowStep.diagram_id == WorkflowDiagram.id)
        .where(WorkflowStep.id == step_id, owner.holds(WorkflowStep), WorkflowStep.removed_at.is_(None))
    ).first()
    if found is None:
        raise RuleError("Step not found.", 404)
    workflow, diagram = open_diagram(db, owner, found[0], found[1])
    return workflow, diagram, get_step(db, owner, step_id, lock=True)


def update_step(
    db: Session, owner: RecordOwner, actor: User, step_id: uuid.UUID, payload: StepUpdate,
) -> WorkflowStep:
    """Applies the fields the payload names. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for an invalid value.
    """
    workflow, diagram, step = _locked_step(db, owner, step_id)
    check_version(step, payload.row_version)
    changes: dict[str, Any] = {}
    if payload.name is not None:
        if not payload.name.strip():
            raise RuleError("A name is required.", 400)
        changes["name"] = payload.name.strip()
    if payload.description is not None:
        changes["description"] = payload.description
    if payload.step_type is not None:
        changes["step_type"] = payload.step_type.value
    lane: WorkflowLane | None = None
    if "lane_id" in payload.model_fields_set:
        if payload.lane_id is not None:
            lane = _get_lane(db, diagram, payload.lane_id)
        changes["lane_id"] = payload.lane_id
    if "stage_id" in payload.model_fields_set:
        if payload.stage_id is not None:
            _get_stage(db, diagram, payload.stage_id)
        changes["stage_id"] = payload.stage_id
    step_type = changes.get("step_type", step.step_type)
    if "called_diagram_id" in payload.model_fields_set and payload.called_diagram_id != step.called_diagram_id:
        # An unchanged call is not checked again: the editor need not be able to open what it calls.
        if payload.called_diagram_id is not None:
            calls.check_call(db, owner, actor, workflow, diagram, step_type, payload.called_diagram_id)
        changes["called_diagram_id"] = payload.called_diagram_id
    elif step.called_diagram_id is not None and not calls.may_call(diagram.kind, step_type):
        changes["called_diagram_id"] = None
    if _differing(step, changes) or (payload.position is not None and payload.position != step.position):
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(step, changes)
    if "step_type" in changed:
        _check_failure_paths(db, step, step.step_type)
        if step.step_type in _NOT_HANDLERS:
            forget_handler(workflow, [step.id])
    if {"name", "step_type"} & set(changed):
        bpmn_write.redraw_step(diagram, step)
    if "lane_id" in changed and bpmn_write.is_drawn(diagram) and step.diagram_element_id is not None:
        for element_id, kind in bpmn_write.move_step(diagram, step, lane).items():
            for flow in db.scalars(select(WorkflowFlow).where(
                WorkflowFlow.diagram_id == diagram.id, WorkflowFlow.diagram_element_id == element_id,
            ).order_by(WorkflowFlow.id)):
                flow.flow_kind = kind
        db.flush()
        _follow_drawing(db, diagram, _lanes_of_diagram(db, diagram.id), [step])
    if payload.position is not None and payload.position != step.position:
        _place(_steps_of_diagram(db, diagram.id), step, payload.position)
        changed.append("position")
    if changed:
        step.row_version += 1
        if changed == ["called_diagram_id"]:
            # A call is not part of the diagram's drawing, so an editor of the drawing is not made out of date by it.
            workflow.updated_at = datetime.now(UTC)
        else:
            touch_diagram(workflow, diagram)
        audit_step(db, step, "updated", actor, owner, fields=sorted(changed))
    db.flush()
    return step


def delete_step(
    db: Session, owner: RecordOwner, actor: User, step_id: uuid.UUID, *, delete_links: bool = False,
) -> None:
    """Soft-deletes a step and removes its flows; its comments and tags stay with the deleted row. The caller commits.

    Raises:
        RuleError: 404 if absent.
        StepsInUse: It has links or comments and `delete_links` is false.
    """
    workflow, diagram, step = _locked_step(db, owner, step_id)
    if not delete_links:
        used = steps_in_use(db, [step])
        if used:
            raise StepsInUse(used)
    transitions.reopen_for_change(db, owner, actor, workflow)
    links = get_all_links(db, STEP_ARTEFACT_TYPE, step.id, include_cross_project=True)
    for link in links:
        delete_link(db, link)
    flows = list(db.scalars(
        select(WorkflowFlow)
        .where((WorkflowFlow.source_step_id == step.id) | (WorkflowFlow.target_step_id == step.id))
        .order_by(WorkflowFlow.id)
    ))
    for flow in flows:
        db.delete(flow)
    bpmn_write.erase_step(diagram, step)
    forget_handler(workflow, [step.id])
    step.removed_at = datetime.now(UTC)
    step.row_version += 1
    db.flush()
    for position, other in enumerate(_steps_of_diagram(db, diagram.id)):
        other.position = position
    touch_diagram(workflow, diagram)
    audit_step(db, step, "deleted", actor, owner, links=len(links), flows=len(flows))
    db.flush()


# --- Flows -----------------------------------------------------------------


def _get_flow(db: Session, diagram: WorkflowDiagram, flow_id: uuid.UUID) -> WorkflowFlow:
    """A flow of `diagram`.

    Raises:
        RuleError: 404 if the diagram has no such flow.
    """
    flow = db.scalar(select(WorkflowFlow).where(WorkflowFlow.id == flow_id, WorkflowFlow.diagram_id == diagram.id))
    if flow is None:
        raise RuleError("Flow not found.", 404)
    return flow


def _check_ends(db: Session, diagram: WorkflowDiagram, ends: set[uuid.UUID]) -> dict[uuid.UUID, WorkflowStep]:
    """The steps at the ends of a flow, by id.

    Raises:
        RuleError: 400 if an end is not a live step of `diagram`.
    """
    found = {step.id: step for step in db.scalars(select(WorkflowStep).where(
        WorkflowStep.id.in_(ends), WorkflowStep.diagram_id == diagram.id, WorkflowStep.removed_at.is_(None),
    ).order_by(WorkflowStep.id))}
    if set(found) != ends:
        raise RuleError("Both ends of a flow must be steps of the same diagram.", 400)
    return found


def add_flow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: FlowCreate,
) -> WorkflowFlow:
    """Connects two steps of a diagram. The caller commits.

    Raises:
        RuleError: 404 if the workflow or diagram is absent; 400 if an end is not a step of the diagram.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    ends = _check_ends(db, diagram, {payload.source_step_id, payload.target_step_id})
    if payload.flow_kind == FlowKind.FAILURE:
        problem = failure_flow_problem(ends[payload.source_step_id], ends[payload.target_step_id])
        if problem is not None:
            raise RuleError(problem, 400)
    transitions.reopen_for_change(db, owner, actor, workflow)
    flow = WorkflowFlow(
        diagram_id=diagram.id, source_step_id=payload.source_step_id, target_step_id=payload.target_step_id,
        flow_kind=payload.flow_kind.value, label=payload.label.strip(),
    )
    bpmn_write.draw_flow(diagram, flow, ends[payload.source_step_id], ends[payload.target_step_id])
    db.add(flow)
    db.flush()
    touch_diagram(workflow, diagram)
    audit_workflow(db, workflow, "flow_added", actor, owner, diagram_id=str(diagram.id), flow_id=str(flow.id))
    db.flush()
    return flow


def update_flow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, flow_id: uuid.UUID,
    payload: FlowUpdate,
) -> WorkflowFlow:
    """Changes a flow's ends, kind or label. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 if an end is not a step of the diagram.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    flow = _get_flow(db, diagram, flow_id)
    changes: dict[str, Any] = {}
    if payload.source_step_id is not None:
        changes["source_step_id"] = payload.source_step_id
    if payload.target_step_id is not None:
        changes["target_step_id"] = payload.target_step_id
    source_id = changes.get("source_step_id", flow.source_step_id)
    target_id = changes.get("target_step_id", flow.target_step_id)
    ends = _check_ends(db, diagram, {source_id, target_id}) if changes else {}
    if payload.flow_kind is not None:
        changes["flow_kind"] = payload.flow_kind.value
    if (
        changes.get("flow_kind", flow.flow_kind) == FlowKind.FAILURE.value
        and {"source_step_id", "target_step_id", "flow_kind"} & set(_differing(flow, changes))
    ):
        ends = ends or _check_ends(db, diagram, {source_id, target_id})
        problem = failure_flow_problem(ends[source_id], ends[target_id])
        if problem is not None:
            raise RuleError(problem, 400)
    if payload.label is not None:
        changes["label"] = payload.label.strip()
    if _differing(flow, changes):
        transitions.reopen_for_change(db, owner, actor, workflow)
    changed = _changed(flow, changes)
    if changed:
        if bpmn_write.is_drawn(diagram):
            ends = _check_ends(db, diagram, {flow.source_step_id, flow.target_step_id})
            bpmn_write.redraw_flow(diagram, flow, ends[flow.source_step_id], ends[flow.target_step_id])
        touch_diagram(workflow, diagram)
        audit_workflow(db, workflow, "flow_updated", actor, owner, flow_id=str(flow.id), fields=sorted(changed))
    db.flush()
    return flow


def delete_flow(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, flow_id: uuid.UUID,
) -> None:
    """Removes a flow. The caller commits.

    Raises:
        RuleError: 404 if absent.
    """
    workflow, diagram = open_diagram(db, owner, workflow_id, diagram_id)
    flow = _get_flow(db, diagram, flow_id)
    transitions.reopen_for_change(db, owner, actor, workflow)
    audit_workflow(db, workflow, "flow_deleted", actor, owner, diagram_id=str(diagram.id), flow_id=str(flow.id))
    bpmn_write.erase_flow(diagram, flow)
    db.delete(flow)
    touch_diagram(workflow, diagram)
    db.flush()


# --- API shapes ------------------------------------------------------------


def workflow_refs(db: Session, user: User, workflow_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, WorkflowRef]:
    """`{id: reference}` for the workflows that exist, locked where the caller cannot open the owner."""
    ids = set(workflow_ids)
    if not ids:
        return {}
    # query-order-ok: collected into a mapping keyed by workflow
    found = db.execute(
        select(Workflow, Project.code).outerjoin(Project, Project.id == Workflow.project_id).where(Workflow.id.in_(ids))
    ).all()
    openable = {
        project_id: can_open_project(db, user.id, project_id)
        for project_id in {w.project_id for w, _ in found if w.project_id}
    }
    return {
        w.id: WorkflowRef(id=w.id, locked=True) if w.project_id is not None and not openable[w.project_id] else WorkflowRef(
            id=w.id, unique_code=w.unique_code, title=w.title, project_id=w.project_id, organization_id=w.organization_id,
            from_project_code=project_code,
        )
        for w, project_code in found
    }


def _proposal_openable(
    workflow: Workflow, projects: Mapping[uuid.UUID, bool], organisations: Mapping[uuid.UUID, bool],
) -> bool:
    """Whether a derived workflow's owner is open to the viewer (project or organisation level)."""
    if workflow.project_id is not None:
        return projects[workflow.project_id]
    return workflow.organization_id is not None and organisations[workflow.organization_id]


def proposals_of(db: Session, user: User, workflow: Workflow) -> list[ProposalOut]:
    """The workflows drawn up from `workflow` that `user` may open, in code order: those of a project the person can open
    where the module is on, and the organisation's while its workflows are on."""
    found = list(db.scalars(
        select(Workflow).where(Workflow.derived_from_workflow_id == workflow.id).order_by(Workflow.unique_code, Workflow.id)
    ))
    if not found:
        return []
    projects = {w.project_id: w for w in found if w.project_id is not None}
    # query-order-ok: collected into a mapping keyed by project
    codes = {
        project_id: code for project_id, code in db.execute(select(Project.id, Project.code).where(Project.id.in_(projects)))
    } if projects else {}
    openable = {
        project_id: can_open_project(db, user.id, project_id)
        and is_module_subcomponent_enabled(db, project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
        for project_id in sorted(projects)
    }
    organisation_on = {
        w.organization_id: organization_workflows_enabled(db, w.organization_id) for w in found if w.organization_id
    }
    return [
        ProposalOut(
            id=w.id, unique_code=w.unique_code, title=w.title, project_id=w.project_id,
            organization_id=w.organization_id, from_project_code=codes.get(w.project_id) if w.project_id else None,
            status=w.status, perspective=w.perspective, adopted_at=w.adopted_at,
        )
        for w in found
        if _proposal_openable(w, openable, organisation_on)
    ]


def source_refs(db: Session, user: User, workflows: Sequence[Workflow]) -> dict[uuid.UUID, WorkflowRef]:
    """`{source id: reference}` for the workflows' sources."""
    return workflow_refs(db, user, [w.derived_from_workflow_id for w in workflows if w.derived_from_workflow_id])


def counts(db: Session, workflow_ids: Iterable[uuid.UUID]) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """Diagrams and live steps per workflow."""
    ids = list(workflow_ids)
    # query-order-ok: fills a dict keyed by workflow id
    diagrams = {
        workflow_id: count for workflow_id, count in db.execute(
            select(WorkflowDiagram.workflow_id, func.count()).where(WorkflowDiagram.workflow_id.in_(ids))
            .group_by(WorkflowDiagram.workflow_id)
        ).all()
    }
    # query-order-ok: fills a dict keyed by workflow id
    steps = {
        workflow_id: count for workflow_id, count in db.execute(
            select(WorkflowDiagram.workflow_id, func.count())
            .join(WorkflowStep, WorkflowStep.diagram_id == WorkflowDiagram.id)
            .where(WorkflowDiagram.workflow_id.in_(ids), WorkflowStep.removed_at.is_(None))
            .group_by(WorkflowDiagram.workflow_id)
        ).all()
    }
    return diagrams, steps


def workflow_outs(db: Session, user: User, workflows: Sequence[Workflow]) -> list[WorkflowOut]:
    """The API shapes of several workflows in a fixed number of statements."""
    if not workflows:
        return []
    owners = principal_labels(db, [principal_ref(w.owner_type, w.owner_id) for w in workflows])
    diagrams, steps = counts(db, (w.id for w in workflows))
    sources = source_refs(db, user, workflows)
    return [
        WorkflowOut(
            id=w.id, project_id=w.project_id, organization_id=w.organization_id, unique_code=w.unique_code, title=w.title,
            purpose=w.purpose, description=w.description, perspective=w.perspective,
            default_failure_description=w.default_failure_description,
            default_failure_step_id=w.default_failure_step_id, lane_label=w.lane_label,
            derived_from=sources.get(w.derived_from_workflow_id) if w.derived_from_workflow_id else None,
            adopted_at=w.adopted_at, status=w.status, has_pending_revision=w.active_version_id is not None,
            owner=label_of(owners, w.owner_type, w.owner_id), diagram_count=diagrams.get(w.id, 0),
            step_count=steps.get(w.id, 0), row_version=w.row_version, created_at=w.created_at, updated_at=w.updated_at,
        )
        for w in workflows
    ]


def step_outs(db: Session, steps: Sequence[WorkflowStep]) -> list[StepOut]:
    """The API shapes of several steps, each with its lane, stage, diagram and workflow, in a fixed number of
    statements."""
    if not steps:
        return []
    diagrams = {
        d.id: d for d in db.scalars(select(WorkflowDiagram).where(WorkflowDiagram.id.in_({s.diagram_id for s in steps})))
    }
    workflows = {
        w.id: w for w in db.scalars(select(Workflow).where(Workflow.id.in_({d.workflow_id for d in diagrams.values()})))
    }
    lane_ids = {s.lane_id for s in steps if s.lane_id}
    lanes = {
        lane.id: lane.name for lane in db.scalars(select(WorkflowLane).where(WorkflowLane.id.in_(lane_ids)))
    } if lane_ids else {}
    stage_ids = {s.stage_id for s in steps if s.stage_id}
    stages = {
        stage.id: stage.name for stage in db.scalars(select(WorkflowStage).where(WorkflowStage.id.in_(stage_ids)))
    } if stage_ids else {}
    out = []
    for step in steps:
        diagram = diagrams[step.diagram_id]
        workflow = workflows[diagram.workflow_id]
        out.append(StepOut(
            id=step.id, project_id=step.project_id, organization_id=step.organization_id, unique_code=step.unique_code,
            name=step.name, description=step.description, step_type=step.step_type, position=step.position,
            lane_id=step.lane_id, lane_name=lanes.get(step.lane_id) if step.lane_id else None,
            stage_id=step.stage_id, stage_name=stages.get(step.stage_id) if step.stage_id else None,
            diagram_element_id=step.diagram_element_id, diagram_id=diagram.id,
            call_target_id=step.called_diagram_id, diagram_name=diagram.name, workflow_id=workflow.id, workflow_code=workflow.unique_code,
            workflow_title=workflow.title, row_version=step.row_version, created_at=step.created_at,
            updated_at=step.updated_at,
        ))
    return out


def lane_out(lane: WorkflowLane) -> LaneOut:
    """The API shape of a lane, with its actor not yet resolved (`actors.fill` does that for a reader)."""
    actor_ref = None if lane.actor_type is None or lane.actor_id is None else (lane.actor_type, lane.actor_id)
    return LaneOut(
        id=lane.id, name=lane.name, kind=lane.kind, area=lane.area, position=lane.position,
        diagram_element_id=lane.diagram_element_id, actor_ref=actor_ref,
    )


def stage_out(stage: WorkflowStage) -> StageOut:
    """The API shape of a stage."""
    return StageOut(id=stage.id, name=stage.name, position=stage.position)


def flow_out(flow: WorkflowFlow) -> FlowOut:
    """The API shape of a flow."""
    return FlowOut(
        id=flow.id, source_step_id=flow.source_step_id, target_step_id=flow.target_step_id, flow_kind=flow.flow_kind,
        label=flow.label, diagram_element_id=flow.diagram_element_id,
    )


def diagram_outs(db: Session, workflow: Workflow) -> list[DiagramOut]:
    """A workflow's diagrams with their lanes, stages, live steps and flows, in a fixed number of statements."""
    diagrams = diagrams_of(db, workflow.id)
    if not diagrams:
        return []
    ids = [d.id for d in diagrams]
    lanes: dict[uuid.UUID, list[LaneOut]] = {i: [] for i in ids}
    for lane in db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id.in_(ids))
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ):
        lanes[lane.diagram_id].append(lane_out(lane))
    stages: dict[uuid.UUID, list[StageOut]] = {i: [] for i in ids}
    blueprints = [d.id for d in diagrams if is_blueprint(d)]
    if blueprints:
        for stage in db.scalars(
            select(WorkflowStage).where(WorkflowStage.diagram_id.in_(blueprints))
            .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
        ):
            stages[stage.diagram_id].append(stage_out(stage))
    steps: dict[uuid.UUID, list[StepOut]] = {i: [] for i in ids}
    rows = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    for step in step_outs(db, rows):
        steps[step.diagram_id].append(step)
    flows: dict[uuid.UUID, list[FlowOut]] = {i: [] for i in ids}
    for flow in db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.diagram_id.in_(ids)).order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ):
        flows[flow.diagram_id].append(flow_out(flow))
    return [
        DiagramOut(
            id=d.id, workflow_id=d.workflow_id, name=d.name, kind=d.kind, position=d.position, is_primary=d.is_primary,
            row_version=d.row_version, lane_label=workflow.lane_label, lanes=lanes[d.id], stages=stages[d.id],
            steps=steps[d.id], flows=flows[d.id],
        )
        for d in diagrams
    ]
