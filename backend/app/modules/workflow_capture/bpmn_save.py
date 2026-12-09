"""
Module: modules.workflow_capture.bpmn_save

Saving the drawing of a BPMN diagram: storing its document and making the diagram's pools, lanes, steps and flows match
it.

Responsibilities:
- `save_drawing`: validate the document, then create, update and delete lanes, steps and flows to match, in one
  transaction.
- `convert_diagram`: turn a written diagram into a BPMN diagram with the drawing the caller made of it.
- `import_diagram`: add a BPMN diagram from a document made elsewhere.

Design decisions:
- An element and a step are the same thing while the element id matches: a rename keeps the step's code and links, a move
  changes no row, and an element that returns brings its deleted step back with its code.
- A step whose element is gone is not silently lost: where it has links or comments the caller says whether to delete it
  with its links, or keep it as a step that is not on the drawing (integrity: a recorded link is evidence that must not
  disappear as a side effect of tidying a diagram).
- The document is parsed with `bpmn_xml`, which treats it as untrusted, and is stored as that parser writes it.
- A connection the notation does not allow is refused when a save introduces it. One that arrived with an imported
  document stays in the document and has no row, so a file from another tool is never rejected for it.
- A conversion keeps a version first, so the written diagram can be restored.
- Rows are read in bulk and compared once; a save that changes nothing writes nothing.
- Audit events hold ids and counts, never the document or the words in it.

Dependencies: `actors`, `bpmn_xml`, `bpmn_write`, `records`, `transitions`, `versions`, `errors`; core `services.relationships`,
`sequences`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import actors, bpmn_write, calls, records, transitions, versions
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, BpmnError, Container, Link, Node
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX
from app.modules.workflow_capture.enums import DiagramKind, VersionEvent
from app.modules.workflow_capture.errors import RuleError, StepsInUse
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowFlow, WorkflowLane, WorkflowStep
from app.modules.workflow_capture.schemas import DiagramCreate, DrawingConvert, DrawingSave
from app.services.relationships import delete_link, get_links_touching_many
from app.services.sequences import generate_unique_code


@dataclass
class _Plan:
    """What a save has to do to the steps."""

    create: list[Node] = field(default_factory=list)
    revive: list[tuple[WorkflowStep, Node]] = field(default_factory=list)
    update: list[tuple[WorkflowStep, Node]] = field(default_factory=list)
    place: list[tuple[WorkflowStep, Node]] = field(default_factory=list)
    remove: list[WorkflowStep] = field(default_factory=list)
    unplace: list[WorkflowStep] = field(default_factory=list)
    #: `{element id: step}` of the steps that exist already and stay on the drawing.
    matched: dict[str, WorkflowStep] = field(default_factory=dict)

    @property
    def changes_steps(self) -> bool:
        return bool(self.create or self.revive or self.update or self.place or self.remove or self.unplace)


@dataclass(frozen=True)
class _Reading:
    """A document with what it draws; `links` are those that become flows."""

    document: BpmnDocument
    nodes: list[Node]
    links: list[Link]
    containers: list[Container]
    broken: dict[str, str]


def _parse(xml: str) -> _Reading:
    """The document with what it draws.

    Raises:
        RuleError: 400 for a document that is refused.
    """
    try:
        document = BpmnDocument.from_text(xml)
        nodes, links, containers = document.nodes(), document.links(), document.containers()
        broken = document.broken_links()
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
    return _Reading(document, nodes, [link for link in links if link.id not in broken], containers, broken)


def _refuse_new_breaks(reading: _Reading, stored: str | None) -> None:
    """Refuses a connection the notation does not allow, unless the stored document already had it broken.

    Raises:
        RuleError: 400.
    """
    if not reading.broken:
        return
    tolerated: set[str] = set()
    if stored:
        try:
            tolerated = set(BpmnDocument.from_text(stored).broken_links())
        except BpmnError:
            tolerated = set()
    for link_id, problem in reading.broken.items():
        if link_id not in tolerated:
            raise RuleError(problem, 400)


def _changed_fields(step: WorkflowStep, node: Node, lane_of: dict[uuid.UUID, str | None]) -> list[str]:
    """Which of a step's name, type and lane the element changes. A document holds a name with single spaces. `lane_of`
    gives each lane row's element."""
    return [
        *(["name"] if " ".join(step.name.split()) != node.name else []),
        *(["step_type"] if step.step_type != node.step_type else []),
        *(["lane_id"] if (lane_of.get(step.lane_id) if step.lane_id else None) != node.lane else []),
    ]


def _take(step: WorkflowStep, node: Node, lanes: dict[str, WorkflowLane]) -> None:
    """Gives a step what its element says."""
    if " ".join(step.name.split()) != node.name:
        step.name = node.name
    step.step_type = node.step_type
    if step.called_diagram_id is not None and not calls.may_call(DiagramKind.BPMN.value, node.step_type):
        step.called_diagram_id = None
    lane_id = lanes[node.lane].id if node.lane else None
    if step.lane_id != lane_id:
        step.lane_id = lane_id


def _plan(
    db: Session, steps: list[WorkflowStep], nodes: list[Node], payload: DrawingSave, lane_of: dict[uuid.UUID, str | None],
) -> _Plan:
    """Compares the diagram's steps with the document.

    Raises:
        RuleError: 400 if `placed` names a step or element that cannot be paired.
        StepsInUse: Steps with links or comments would go and `linked_steps` was not given.
    """
    plan = _Plan()
    by_id = {step.id: step for step in steps}
    live = {s.diagram_element_id: s for s in steps if s.removed_at is None and s.diagram_element_id}
    removed = {s.diagram_element_id: s for s in steps if s.removed_at is not None and s.diagram_element_id}
    elements = {node.id for node in nodes}
    placed: dict[str, WorkflowStep] = {}
    for element_id, step_id in payload.placed.items():
        step = by_id.get(step_id)
        if (
            step is None or step.removed_at is not None or step.diagram_element_id is not None
            or element_id not in elements or element_id in live or step in placed.values()
        ):
            raise RuleError("A step cannot be placed on that element.", 400)
        placed[element_id] = step
    for node in nodes:
        if node.id in placed:
            plan.place.append((placed[node.id], node))
        elif node.id in live:
            plan.matched[node.id] = live[node.id]
            if _changed_fields(live[node.id], node, lane_of):
                plan.update.append((live[node.id], node))
        elif node.id in removed:
            plan.revive.append((removed[node.id], node))
        else:
            plan.create.append(node)

    gone = [step for element_id, step in live.items() if element_id not in elements]
    used = records.steps_in_use(db, gone)
    if used and payload.linked_steps is None:
        raise StepsInUse(used, "Save again, choosing whether to keep or delete them.")
    used_ids = {step_id for step_id, _ in used}
    for step in gone:
        if step.id in used_ids and payload.linked_steps == "keep":
            plan.unplace.append(step)
        else:
            plan.remove.append(step)
    return plan


def _apply_steps(
    db: Session, owner: RecordOwner, actor: User, diagram: WorkflowDiagram, steps: list[WorkflowStep], plan: _Plan,
    lanes: dict[str, WorkflowLane], lane_of: dict[uuid.UUID, str | None],
) -> dict[str, WorkflowStep]:
    """Carries out the plan and returns `{element id: step}` of everything now on the drawing."""
    on_drawing = dict(plan.matched)
    for link in get_links_touching_many(db, {STEP_ARTEFACT_TYPE: [step.id for step in plan.remove]}):
        delete_link(db, link)
    for step in plan.remove:
        step.removed_at = datetime.now(UTC)
        step.row_version += 1
        records.audit_step(db, step, "deleted", actor, owner)
    for step in plan.unplace:
        step.diagram_element_id = None
        step.row_version += 1
        records.audit_step(db, step, "updated", actor, owner, fields=["diagram_element_id"])
    for step, node in plan.update:
        fields = _changed_fields(step, node, lane_of)
        _take(step, node, lanes)
        step.row_version += 1
        records.audit_step(db, step, "updated", actor, owner, fields=fields)
    for step, node in plan.place:
        _take(step, node, lanes)
        step.diagram_element_id = node.id
        step.row_version += 1
        on_drawing[node.id] = step
        records.audit_step(db, step, "updated", actor, owner, fields=["diagram_element_id"])

    present = [s for s in steps if s.removed_at is None]
    for step, node in plan.revive:
        _take(step, node, lanes)
        step.removed_at = None
        step.row_version += 1
        present.append(step)
        on_drawing[node.id] = step
        records.audit_step(db, step, "restored", actor, owner)
    # A call a brought-back step still names may no longer be allowed.
    calls.drop_invalid(db, owner, [(step, DiagramKind.BPMN.value) for step, _ in plan.revive])
    for node in plan.create:
        step = WorkflowStep(
            diagram_id=diagram.id, **owner.columns,
            unique_code=generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
            name=node.name, step_type=node.step_type, diagram_element_id=node.id, position=len(present),
            lane_id=lanes[node.lane].id if node.lane else None, creator_id=actor.id,
        )
        db.add(step)
        db.flush()
        present.append(step)
        on_drawing[node.id] = step
        records.audit_step(
            db, step, "created", actor, owner, workflow_id=str(diagram.workflow_id), diagram_id=str(diagram.id),
        )
    # Existing steps keep their order in the outline; those that arrived follow them.
    for position, step in enumerate(present):
        if step.position != position:
            step.position = position
    return on_drawing


def _flow_changes(
    flows: list[WorkflowFlow], links: list[Link], on_drawing: dict[str, WorkflowStep],
) -> tuple[list[WorkflowFlow], list[tuple[WorkflowFlow, Link]], list[Link]]:
    """`(flows to delete, flows to change, links with no flow)`. A link to a step that does not exist yet is new."""
    by_element = {flow.diagram_element_id: flow for flow in flows if flow.diagram_element_id}
    wanted = {link.id for link in links}
    delete = [f for f in flows if f.diagram_element_id not in wanted]
    change: list[tuple[WorkflowFlow, Link]] = []
    add: list[Link] = []
    for link in links:
        flow = by_element.get(link.id)
        if flow is None:
            add.append(link)
            continue
        source, target = on_drawing.get(link.source), on_drawing.get(link.target)
        if (
            source is None or target is None
            or (flow.source_step_id, flow.target_step_id, flow.flow_kind, flow.label)
            != (source.id, target.id, link.kind, link.label)
        ):
            change.append((flow, link))
    return delete, change, add


def _lane_changes(rows: list[WorkflowLane], containers: list[Container]) -> int:
    """How many pools and lanes the document adds, removes, renames or reorders."""
    held = {row.diagram_element_id: (row.name, row.kind, row.position) for row in rows if row.diagram_element_id}
    wanted = {c.id: (c.name, c.kind, position) for position, c in enumerate(containers)}
    unplaced = sum(1 for row in rows if not row.diagram_element_id)
    return unplaced + sum(1 for key in held.keys() | wanted.keys() if held.get(key) != wanted.get(key))


def _store(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, diagram: WorkflowDiagram, reading: _Reading,
    payload: DrawingSave, *, require_step_author: Callable[[], None], action: str = "diagram_drawn",
) -> None:
    """Makes the diagram's rows match a document that has been read, and stores it. The caller holds the diagram's lock."""
    text = reading.document.to_text()
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id == diagram.id)
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.diagram_id == diagram.id)
        .order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ))
    rows = list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id == diagram.id)
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ))
    lane_of = {row.id: row.diagram_element_id for row in rows}
    names_actors = any(row.actor_id is not None for row in rows)  # a lane the drawing drops takes its actor with it
    plan = _plan(db, steps, reading.nodes, payload, lane_of)
    if plan.changes_steps:
        require_step_author()
    lane_changes = _lane_changes(rows, reading.containers)
    delete, change, add = _flow_changes(flows, reading.links, plan.matched)
    if not (plan.changes_steps or lane_changes or delete or change or add or text != diagram.diagram_xml):
        return

    transitions.reopen_for_change(db, owner, actor, workflow)
    lanes = bpmn_write.project_lanes(db, diagram, reading.document, rows, [])
    on_drawing = _apply_steps(db, owner, actor, diagram, steps, plan, lanes, lane_of)
    records.forget_handler(workflow, [step.id for step in plan.remove])
    delete, change, add = _flow_changes(flows, reading.links, on_drawing)
    for flow in delete:
        db.delete(flow)
    for flow, link in change:
        flow.source_step_id, flow.target_step_id = on_drawing[link.source].id, on_drawing[link.target].id
        flow.flow_kind, flow.label = link.kind, link.label
    for link in add:
        db.add(WorkflowFlow(
            diagram_id=diagram.id, source_step_id=on_drawing[link.source].id,
            target_step_id=on_drawing[link.target].id, flow_kind=link.kind, label=link.label,
            diagram_element_id=link.id,
        ))
    diagram.diagram_xml = text
    records.touch_diagram(workflow, diagram)
    records.audit_workflow(
        db, workflow, action, actor, owner, diagram_id=str(diagram.id),
        steps_added=len(plan.create) + len(plan.revive), steps_removed=len(plan.remove),
        steps_changed=len(plan.update) + len(plan.place) + len(plan.unplace),
        connections_changed=len(delete) + len(change) + len(add), lanes_changed=lane_changes, size=len(text),
    )
    db.flush()
    if names_actors:
        actors.sync_links(db, owner, actor, workflow)


def save_drawing(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DrawingSave,
    *, require_step_author: Callable[[], None],
) -> None:
    """Stores a BPMN diagram's document and makes its lanes, steps and flows match. The caller commits.

    Args:
        require_step_author: Called, before anything is written, when the save would change any step.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for a refused document or a diagram of another kind.
        StepsInUse: Steps with links or comments would go and `linked_steps` was not given.
        HTTPException: 403.
    """
    workflow, diagram = records.open_diagram(db, owner, workflow_id, diagram_id)
    if diagram.kind != DiagramKind.BPMN.value:
        raise RuleError("Only a BPMN diagram has a drawing.", 400)
    records.check_version(diagram, payload.row_version)
    reading = _parse(payload.xml)
    _refuse_new_breaks(reading, diagram.diagram_xml)
    _store(db, owner, actor, workflow, diagram, reading, payload, require_step_author=require_step_author)


def convert_diagram(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DrawingConvert,
) -> None:
    """Makes a written diagram a BPMN diagram with the given drawing. `placed` and `placed_lanes` say which elements stand
    for which of the diagram's steps and lanes. A connection the drawing does not hold is removed. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for a diagram that is not written, a refused document
            or a lane that cannot be paired.
    """
    workflow, diagram = records.open_diagram(db, owner, workflow_id, diagram_id)
    if diagram.kind != DiagramKind.WRITTEN.value:
        raise RuleError("Only a written diagram can be converted to BPMN.", 400)
    records.check_version(diagram, payload.row_version)
    reading = _parse(payload.xml)
    _refuse_new_breaks(reading, None)
    rows = {row.id: row for row in db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id == diagram.id).order_by(WorkflowLane.id)
    )}
    containers = {c.id: c.kind for c in reading.containers}
    paired = list(payload.placed_lanes.values())
    if len(set(paired)) != len(paired) or any(
        element_id not in containers or lane_id not in rows for element_id, lane_id in payload.placed_lanes.items()
    ):
        raise RuleError("A lane cannot be placed on that element.", 400)
    versions.keep(db, workflow, actor.id, VersionEvent.BEFORE_CONVERSION)
    transitions.reopen_for_change(db, owner, actor, workflow)
    diagram.kind = DiagramKind.BPMN.value
    diagram.diagram_xml = None
    for element_id, lane_id in payload.placed_lanes.items():
        rows[lane_id].diagram_element_id = element_id
    db.flush()
    _store(
        db, owner, actor, workflow, diagram, reading,
        DrawingSave(row_version=diagram.row_version, xml=payload.xml, placed=payload.placed),
        require_step_author=lambda: None, action="diagram_converted",
    )


def import_diagram(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, name: str, xml: str,
) -> tuple[uuid.UUID, list[str]]:
    """Adds a BPMN diagram from a document made elsewhere, creating its lanes, steps and flows. The caller commits.

    Returns:
        The diagram's id, and what the import could not carry over, in words that hold no content of the document.

    Raises:
        RuleError: 404 if the workflow is absent; 400 for a refused document or a repeated name.
    """
    reading = _parse(xml)
    try:
        left = reading.document.relocate_foreign()
        others = len(reading.document.others())
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
    diagram = records.add_diagram(db, owner, actor, workflow_id, DiagramCreate(name=name, kind=DiagramKind.BPMN))
    workflow = records.get_workflow(db, owner, workflow_id)
    diagram.diagram_xml = None
    _store(
        db, owner, actor, workflow, diagram, reading, DrawingSave(row_version=diagram.row_version, xml=xml),
        require_step_author=lambda: None, action="diagram_imported",
    )
    warnings = []
    if reading.broken:
        warnings.append(f"{len(reading.broken)} connections the notation does not allow stay in the file and are not "
                        "listed as connections.")
    if others:
        warnings.append(f"{others} elements outside the supported set are drawn in grey and are not steps.")
    if left:
        warnings.append(f"{left} elements of other namespaces at the top of the file may be lost on the next save.")
    return diagram.id, warnings
