"""
Module: modules.workflow_capture.bpmn_write

Keeps a BPMN diagram's document in step with changes made to its rows, by the written outline, the step and lane
endpoints or a file import.

Responsibilities:
- `start_drawing`: the empty document a new BPMN diagram has.
- `draw_step`, `redraw_step`, `move_step`, `erase_step`, `draw_flow`, `redraw_flow`, `erase_flow`, `draw_lane`,
  `redraw_lane`, `reorder_lane`, `erase_lane`: the same change on the document.
- `project_lanes`: makes the lane rows, and the lane of each step on the drawing, those the document shows.
- `carried_drawing`: a document and the rows that arrive with it from outside, made to agree.

Design decisions:
- Every change function does nothing for a diagram of another kind, so the record rules call them for any diagram.
- The caller holds the diagram's row lock, which makes reading and replacing the document safe.
- Pools and lanes are read back from the document after a change, since one change (a first pool or lane, a removed lane)
  can alter several of them.
- Where a carried document and its rows disagree about steps and connections the rows win, because they hold the records
  that are linked to; a pool or lane the document has and the rows do not is kept and given a row.

Dependencies: `bpmn_xml`, `bpmn_lanes`, `errors`, this module's models.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.modules.workflow_capture import bpmn_lanes
from app.modules.workflow_capture.bpmn_xml import TAG_BY_TYPE, BpmnDocument, BpmnError, Container
from app.modules.workflow_capture.enums import STEP_TYPE_LABEL, DiagramKind, LaneKind
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import WorkflowDiagram, WorkflowFlow, WorkflowLane, WorkflowStep


def is_drawn(diagram: WorkflowDiagram) -> bool:
    """Whether the diagram has a BPMN document."""
    return diagram.kind == DiagramKind.BPMN.value


def document_of(diagram: WorkflowDiagram) -> BpmnDocument:
    """The diagram's document, an empty one when it has none.

    Raises:
        RuleError: 400 if the stored document cannot be read.
    """
    try:
        return BpmnDocument.from_text(diagram.diagram_xml) if diagram.diagram_xml else BpmnDocument.empty()
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc


@contextmanager
def _editing(diagram: WorkflowDiagram) -> Iterator[BpmnDocument]:
    """The diagram's document, written back when the block succeeds; a refused change is a `RuleError`."""
    document = document_of(diagram)
    try:
        yield document
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
    diagram.diagram_xml = document.to_text()


def empty_document() -> str:
    """The text of a document with nothing drawn on it."""
    return BpmnDocument.empty().to_text()


def start_drawing(diagram: WorkflowDiagram) -> None:
    """Gives a new BPMN diagram an empty document."""
    if is_drawn(diagram):
        diagram.diagram_xml = empty_document()


def _check_type(step: WorkflowStep) -> None:
    if step.step_type not in TAG_BY_TYPE:
        raise RuleError(f"A BPMN diagram has no {STEP_TYPE_LABEL[step.step_type].lower()}.", 400)


def draw_step(diagram: WorkflowDiagram, step: WorkflowStep, lane: WorkflowLane | None = None) -> None:
    """Puts a new step on the drawing, in `lane` when given, and records its element."""
    if not is_drawn(diagram):
        return
    _check_type(step)
    with _editing(diagram) as document:
        step.diagram_element_id = bpmn_lanes.add_step_node(
            document, step.step_type, step.name, lane.diagram_element_id if lane is not None else None,
        )


def redraw_step(diagram: WorkflowDiagram, step: WorkflowStep) -> None:
    """Writes a step's name and type to its element, if it is on the drawing. A name the element already gives is left as
    the element has it, so text longer than a step's name is not cut."""
    if not is_drawn(diagram):
        return
    _check_type(step)
    if step.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        found = next((n for n in document.nodes() if n.id == step.diagram_element_id), None)
        if found is not None:
            name = None if " ".join(step.name.split()) == found.name else step.name
            document.update_node(step.diagram_element_id, name=name, step_type=step.step_type)


def move_step(diagram: WorkflowDiagram, step: WorkflowStep, lane: WorkflowLane | None) -> dict[str, str]:
    """Moves a step on the drawing to a pool or lane. Returns `{connection element id: kind}` of those whose kind changed."""
    if not is_drawn(diagram) or step.diagram_element_id is None:
        return {}
    with _editing(diagram) as document:
        return bpmn_lanes.move_node(document, step.diagram_element_id, lane.diagram_element_id if lane else None)


def erase_step(diagram: WorkflowDiagram, step: WorkflowStep) -> None:
    """Takes a step off the drawing with the connections that touch it."""
    if not is_drawn(diagram) or step.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        document.remove_node(step.diagram_element_id)


def _ends(source: WorkflowStep, target: WorkflowStep) -> tuple[str, str]:
    if source.diagram_element_id is None or target.diagram_element_id is None:
        raise RuleError("Both steps must be on the diagram to be connected.", 400)
    return source.diagram_element_id, target.diagram_element_id


def draw_flow(diagram: WorkflowDiagram, flow: WorkflowFlow, source: WorkflowStep, target: WorkflowStep) -> None:
    """Draws a new connection and records its element."""
    if not is_drawn(diagram):
        return
    start, end = _ends(source, target)
    with _editing(diagram) as document:
        flow.diagram_element_id = document.add_link(flow.flow_kind, start, end, flow.label)


def redraw_flow(diagram: WorkflowDiagram, flow: WorkflowFlow, source: WorkflowStep, target: WorkflowStep) -> None:
    """Writes a connection's ends, kind and label to the drawing."""
    if not is_drawn(diagram):
        return
    start, end = _ends(source, target)
    with _editing(diagram) as document:
        if flow.diagram_element_id is None:
            flow.diagram_element_id = document.add_link(flow.flow_kind, start, end, flow.label)
        else:
            flow.diagram_element_id = document.update_link(
                flow.diagram_element_id, flow.flow_kind, start, end, flow.label,
            )


def erase_flow(diagram: WorkflowDiagram, flow: WorkflowFlow) -> None:
    """Takes a connection off the drawing."""
    if not is_drawn(diagram) or flow.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        document.remove_link(flow.diagram_element_id)


def draw_lane(diagram: WorkflowDiagram, lane: WorkflowLane) -> None:
    """Draws a new pool, or a lane at the foot of the last pool, and records its element. A diagram with no pool is given
    one under the diagram's name."""
    if not is_drawn(diagram):
        return
    with _editing(diagram) as document:
        lane.diagram_element_id = (
            bpmn_lanes.add_pool(document, lane.name) if lane.kind == LaneKind.POOL.value
            else bpmn_lanes.add_lane(document, lane.name, diagram.name)
        )


def redraw_lane(diagram: WorkflowDiagram, lane: WorkflowLane) -> None:
    """Writes a pool's or lane's name to the drawing."""
    if not is_drawn(diagram) or lane.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        bpmn_lanes.rename(document, lane.diagram_element_id, lane.name)


def reorder_lane(diagram: WorkflowDiagram, lane: WorkflowLane, other: WorkflowLane) -> None:
    """Moves a lane to where a lane beside it is drawn.

    Raises:
        RuleError: 400 for a pool, or a lane of another pool.
    """
    if not is_drawn(diagram) or lane.diagram_element_id is None or other.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        parents = {c.id: (c.kind, c.parent) for c in document.containers()}
        mine, theirs = parents.get(lane.diagram_element_id), parents.get(other.diagram_element_id)
        if mine is None or mine[0] != LaneKind.LANE.value or mine != theirs:
            raise RuleError("On a BPMN diagram a lane moves only among the lanes beside it.", 400)
        bpmn_lanes.reorder(document, lane.diagram_element_id, other.diagram_element_id)


def erase_lane(diagram: WorkflowDiagram, lane: WorkflowLane) -> None:
    """Takes a pool or lane off the drawing."""
    if not is_drawn(diagram) or lane.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        if lane.diagram_element_id in {c.id for c in document.containers()}:
            bpmn_lanes.remove(document, lane.diagram_element_id)


def project_lanes(
    db: Session, diagram: WorkflowDiagram, document: BpmnDocument, rows: Sequence[WorkflowLane],
    steps: Sequence[WorkflowStep],
) -> dict[str, WorkflowLane]:
    """Makes the diagram's lane rows those the document draws, and puts each step on the drawing in the lane it is drawn
    in. A step that is not on the drawing is left as it is. Returns `{element id: row}`."""
    by_element = {row.diagram_element_id: row for row in rows if row.diagram_element_id}
    found: dict[str, WorkflowLane] = {}
    for position, container in enumerate(document.containers()):
        row = by_element.get(container.id)
        if row is None:
            row = WorkflowLane(diagram_id=diagram.id, diagram_element_id=container.id)
            db.add(row)
        for name, value in (("name", container.name), ("kind", container.kind), ("position", position)):
            if getattr(row, name) != value:
                setattr(row, name, value)
        found[container.id] = row
    db.flush()
    where = {node.id: node.lane for node in document.nodes()}
    for step in steps:
        if step.diagram_element_id not in where:
            continue
        lane = where[step.diagram_element_id]
        wanted = found[lane].id if lane else None
        if step.lane_id != wanted:
            step.lane_id = wanted
    db.flush()
    kept = {row.id for row in found.values()}
    for row in rows:
        if row.id not in kept:
            db.delete(row)
    db.flush()
    return found


@dataclass(frozen=True)
class CarriedStep:
    """A step arriving with a document: the element it claims, what it is, and its lane as a position in the list of
    lanes."""

    element_id: str | None
    step_type: str
    name: str
    lane: int | None = None


@dataclass(frozen=True)
class CarriedFlow:
    """A connection arriving with a document; `source` and `target` are positions in the list of steps."""

    element_id: str | None
    source: int
    target: int
    kind: str
    label: str


@dataclass(frozen=True)
class CarriedLane:
    """A pool or lane arriving with a document."""

    element_id: str | None
    kind: str
    name: str


@dataclass(frozen=True)
class DrawnLane:
    """A pool or lane the agreed document draws; `source` is the position of the arriving one it is, if any."""

    element_id: str
    kind: str
    name: str
    source: int | None


@dataclass(frozen=True)
class Carried:
    """A document that agrees with its rows."""

    xml: str
    #: For each step, its element, or `None` when it is not on the drawing.
    steps: list[str | None]
    #: For each connection, its element, or `None` when the drawing cannot hold it, so it has no row either.
    flows: list[str | None]
    #: The document given could not be read, so an empty one stands in its place.
    unreadable: bool = False
    #: The pools and lanes, in order.
    lanes: list[DrawnLane] = field(default_factory=list)
    #: For each step on the drawing, the position in `lanes` of the one it is drawn in.
    step_lanes: list[int | None] = field(default_factory=list)


def _matching_lanes(document: BpmnDocument, lanes: Sequence[CarriedLane]) -> list[str | None]:
    """The element of each arriving pool or lane, drawing those the document does not have."""
    drawn: dict[str, Container] = {c.id: c for c in document.containers()}
    elements: list[str | None] = []
    for lane in lanes:
        found = drawn.get(lane.element_id or "")
        usable = found is not None and found.kind == lane.kind and found.id not in elements
        elements.append(lane.element_id if usable else None)
    for number, lane in enumerate(lanes):
        element_id = elements[number]
        try:
            if element_id is None:
                elements[number] = (
                    bpmn_lanes.add_pool(document, lane.name) if lane.kind == LaneKind.POOL.value
                    else bpmn_lanes.add_lane(document, lane.name, "Pool")
                )
            elif drawn[element_id].name != " ".join(lane.name.split()):
                bpmn_lanes.rename(document, element_id, lane.name)
        except BpmnError:
            elements[number] = None
    return elements


def carried_drawing(
    xml: str | None, steps: Sequence[CarriedStep], flows: Sequence[CarriedFlow], lanes: Sequence[CarriedLane] = (),
) -> Carried:
    """Reads an untrusted document and makes it draw the given rows: elements and connections with no row are removed,
    names, types and lanes follow the rows, and a connection that is not drawn is added."""
    unreadable = False
    try:
        document = BpmnDocument.from_text(xml) if xml else BpmnDocument.empty()
        document.relocate_foreign()
        document.containers()
    except BpmnError:
        document, unreadable = BpmnDocument.empty(), True
    drawn = {node.id: node for node in document.nodes()}
    elements: list[str | None] = []
    for step in steps:
        usable = step.element_id in drawn and step.element_id not in elements and step.step_type in TAG_BY_TYPE
        elements.append(step.element_id if usable else None)

    links = {link.id: link for link in document.links()}
    broken = document.broken_links()
    kept: list[str | None] = []
    for flow in flows:
        found = links.get(flow.element_id or "")
        source, target = elements[flow.source], elements[flow.target]
        agrees = (
            found is not None and found.id not in kept and found.id not in broken
            and (found.kind, found.source, found.target, found.label) == (flow.kind, source, target, flow.label)
        )
        kept.append(flow.element_id if agrees else None)
    for link_id in links:
        if link_id not in kept:
            document.remove_link(link_id)
    for drawn_id in drawn:
        if drawn_id not in elements:
            document.remove_node(drawn_id)

    for number, step in enumerate(steps):
        element_id = elements[number]
        if element_id is None:
            continue
        node = drawn[element_id]
        new_name = None if " ".join(step.name.split()) == node.name else step.name
        try:
            document.update_node(element_id, name=new_name, step_type=step.step_type)
        except BpmnError:
            document.remove_node(element_id)
            elements[number] = None

    lane_elements = _matching_lanes(document, lanes)
    for number, step in enumerate(steps):
        element_id = elements[number]
        wanted = lane_elements[step.lane] if step.lane is not None else None
        if element_id is None or wanted is None:
            continue
        if next(n.lane for n in document.nodes() if n.id == element_id) != wanted:
            try:
                bpmn_lanes.move_node(document, element_id, wanted)
            except BpmnError:
                continue

    for number, flow in enumerate(flows):
        source, target = elements[flow.source], elements[flow.target]
        if source is None or target is None:
            kept[number] = None
        elif kept[number] is None:
            try:
                kept[number] = document.add_link(flow.kind, source, target, flow.label)
            except BpmnError:
                continue

    containers = document.containers()
    drawn_lanes = [
        DrawnLane(c.id, c.kind, c.name, lane_elements.index(c.id) if c.id in lane_elements else None)
        for c in containers
    ]
    order = {c.id: number for number, c in enumerate(containers)}
    where = {node.id: node.lane for node in document.nodes()}
    step_lanes = [order.get(where.get(element_id or "") or "") for element_id in elements]
    return Carried(document.to_text(), elements, kept, unreadable, drawn_lanes, step_lanes)
