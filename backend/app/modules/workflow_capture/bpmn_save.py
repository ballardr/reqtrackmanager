"""
Module: modules.workflow_capture.bpmn_save

Saving the drawing of a BPMN diagram: storing its document and making the diagram's steps and flows match it.

Responsibilities:
- `save_drawing`: validate the document, then create, update and delete steps and flows to match, in one transaction.

Design decisions:
- An element and a step are the same thing while the element id matches: a rename keeps the step's code and links, a move
  changes no row, and an element that returns brings its deleted step back with its code.
- A step whose element is gone is not silently lost: where it has links or comments the caller says whether to delete it
  with its links, or keep it as a step that is not on the drawing (integrity: a recorded link is evidence that must not
  disappear as a side effect of tidying a diagram).
- The document is parsed with `bpmn_xml`, which treats it as untrusted, and is stored as that parser writes it.
- Rows are read in bulk and compared once; a save that changes nothing writes nothing.
- Audit events hold ids and counts, never the document or the words in it.

Dependencies: `bpmn_xml`, `records`, `transitions`, `errors`; core `services.relationships`, `sequences`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import records, transitions
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, BpmnError, Link, Node, link_problem
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX
from app.modules.workflow_capture.enums import DiagramKind
from app.modules.workflow_capture.errors import RuleError, StepsInUse
from app.modules.workflow_capture.models import WorkflowDiagram, WorkflowFlow, WorkflowStep
from app.modules.workflow_capture.schemas import DrawingSave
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


def _read(xml: str) -> tuple[BpmnDocument, list[Node], list[Link]]:
    """The document with what it draws.

    Raises:
        RuleError: 400 for a document or a connection that is refused.
    """
    try:
        document = BpmnDocument.from_text(xml)
        nodes, links = document.nodes(), document.links()
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
    types = {node.id: node.step_type for node in nodes}
    for link in links:
        problem = link_problem(link.kind, types[link.source], types[link.target], link.label)
        if problem is not None:
            raise RuleError(problem, 400)
    return document, nodes, links


def _changed_fields(step: WorkflowStep, node: Node) -> list[str]:
    """Which of a step's name and type the element changes. A document holds a name with single spaces."""
    return [
        *(["name"] if " ".join(step.name.split()) != node.name else []),
        *(["step_type"] if step.step_type != node.step_type else []),
    ]


def _take(step: WorkflowStep, node: Node) -> None:
    """Gives a step what its element says."""
    for name in _changed_fields(step, node):
        setattr(step, name, getattr(node, name))


def _plan(
    db: Session, steps: list[WorkflowStep], nodes: list[Node], payload: DrawingSave,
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
            if _changed_fields(live[node.id], node):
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
        fields = _changed_fields(step, node)
        _take(step, node)
        step.row_version += 1
        records.audit_step(db, step, "updated", actor, owner, fields=fields)
    for step, node in plan.place:
        _take(step, node)
        step.diagram_element_id = node.id
        step.row_version += 1
        on_drawing[node.id] = step
        records.audit_step(db, step, "updated", actor, owner, fields=["diagram_element_id"])

    present = [s for s in steps if s.removed_at is None]
    for step, node in plan.revive:
        _take(step, node)
        step.removed_at = None
        step.row_version += 1
        present.append(step)
        on_drawing[node.id] = step
        records.audit_step(db, step, "restored", actor, owner)
    for node in plan.create:
        step = WorkflowStep(
            diagram_id=diagram.id, **owner.columns,
            unique_code=generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
            name=node.name, step_type=node.step_type, diagram_element_id=node.id, position=len(present),
            creator_id=actor.id,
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


def save_drawing(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DrawingSave,
    *, require_step_author: Callable[[], None],
) -> None:
    """Stores a BPMN diagram's document and makes its steps and flows match. The caller commits.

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
    document, nodes, links = _read(payload.xml)
    text = document.to_text()

    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id == diagram.id)
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.diagram_id == diagram.id)
        .order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ))
    plan = _plan(db, steps, nodes, payload)
    if plan.changes_steps:
        require_step_author()
    delete, change, add = _flow_changes(flows, links, plan.matched)
    if not (plan.changes_steps or delete or change or add or text != diagram.diagram_xml):
        return

    transitions.reopen_for_change(db, owner, actor, workflow)
    on_drawing = _apply_steps(db, owner, actor, diagram, steps, plan)
    delete, change, add = _flow_changes(flows, links, on_drawing)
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
        db, workflow, "diagram_drawn", actor, owner, diagram_id=str(diagram.id),
        steps_added=len(plan.create) + len(plan.revive), steps_removed=len(plan.remove),
        steps_changed=len(plan.update) + len(plan.place) + len(plan.unplace),
        connections_changed=len(delete) + len(change) + len(add), size=len(text),
    )
    db.flush()
