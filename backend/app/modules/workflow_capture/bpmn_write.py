"""
Module: modules.workflow_capture.bpmn_write

Keeps a BPMN diagram's document in step with changes made to its rows, by the written outline, the step endpoints or a
file import.

Responsibilities:
- `start_drawing`: the empty document a new BPMN diagram has.
- `draw_step`, `redraw_step`, `erase_step`, `draw_flow`, `redraw_flow`, `erase_flow`: the same change on the document.
- `refuse_lanes`: a BPMN diagram has no lanes.
- `carried_drawing`: a document and the rows that arrive with it from outside, made to agree.

Design decisions:
- Every function does nothing for a diagram of another kind, so the record rules call them for any diagram.
- The caller holds the diagram's row lock, which makes reading and replacing the document safe.
- Where a carried document and its rows disagree the rows win, because they hold the records that are linked to.

Dependencies: `bpmn_xml`, `errors`, this module's models.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

from app.modules.workflow_capture.bpmn_xml import TAG_BY_TYPE, BpmnDocument, BpmnError, link_problem
from app.modules.workflow_capture.enums import STEP_TYPE_LABEL, DiagramKind
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import WorkflowDiagram, WorkflowFlow, WorkflowStep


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


def refuse_lanes(diagram: WorkflowDiagram) -> None:
    """Rejects a lane on a BPMN diagram.

    Raises:
        RuleError: 400.
    """
    if is_drawn(diagram):
        raise RuleError("A BPMN diagram has no lanes.", 400)


def _check_type(step: WorkflowStep) -> None:
    if step.step_type not in TAG_BY_TYPE:
        raise RuleError(f"A BPMN diagram has no {STEP_TYPE_LABEL[step.step_type].lower()}.", 400)


def draw_step(diagram: WorkflowDiagram, step: WorkflowStep) -> None:
    """Puts a new step on the drawing and records its element."""
    if not is_drawn(diagram):
        return
    _check_type(step)
    with _editing(diagram) as document:
        step.diagram_element_id = document.add_node(step.step_type, step.name)


def redraw_step(diagram: WorkflowDiagram, step: WorkflowStep) -> None:
    """Writes a step's name and type to its element, if it is on the drawing."""
    if not is_drawn(diagram):
        return
    _check_type(step)
    if step.diagram_element_id is None:
        return
    with _editing(diagram) as document:
        if step.diagram_element_id in document.node_types():
            document.update_node(step.diagram_element_id, name=step.name, step_type=step.step_type)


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


@dataclass(frozen=True)
class CarriedStep:
    """A step arriving with a document: the element it claims, and what it is."""

    element_id: str | None
    step_type: str
    name: str


@dataclass(frozen=True)
class CarriedFlow:
    """A connection arriving with a document; `source` and `target` are positions in the list of steps."""

    element_id: str | None
    source: int
    target: int
    kind: str
    label: str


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


def carried_drawing(xml: str | None, steps: Sequence[CarriedStep], flows: Sequence[CarriedFlow]) -> Carried:
    """Reads an untrusted document and makes it draw the given rows: elements and connections with no row are removed,
    names and types follow the rows, and a connection that is not drawn is added."""
    unreadable = False
    try:
        document = BpmnDocument.from_text(xml) if xml else BpmnDocument.empty()
    except BpmnError:
        document, unreadable = BpmnDocument.empty(), True
    drawn = {node.id: node for node in document.nodes()}
    elements: list[str | None] = []
    for step in steps:
        usable = step.element_id in drawn and step.element_id not in elements and step.step_type in TAG_BY_TYPE
        elements.append(step.element_id if usable else None)

    links = {link.id: link for link in document.links()}
    kept: list[str | None] = []
    for flow in flows:
        found = links.get(flow.element_id or "")
        source, target = elements[flow.source], elements[flow.target]
        agrees = (
            found is not None and found.id not in kept
            and (found.kind, found.source, found.target, found.label) == (flow.kind, source, target, flow.label)
            and link_problem(flow.kind, steps[flow.source].step_type, steps[flow.target].step_type, flow.label) is None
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

    for number, flow in enumerate(flows):
        source, target = elements[flow.source], elements[flow.target]
        if source is None or target is None:
            kept[number] = None
        elif kept[number] is None:
            try:
                kept[number] = document.add_link(flow.kind, source, target, flow.label)
            except BpmnError:
                continue
    return Carried(document.to_text(), elements, kept, unreadable)
