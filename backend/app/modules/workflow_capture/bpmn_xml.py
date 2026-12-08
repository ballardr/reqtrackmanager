"""
Module: modules.workflow_capture.bpmn_xml

The BPMN 2.0 document of a diagram: reading it safely, saying which steps and connections it draws, and changing it.

Responsibilities:
- `BpmnDocument.from_text`: parse an untrusted document within size and element limits.
- `nodes`, `links` and `containers`: the steps, connections, pools and lanes the document draws, which the step, flow and
  lane rows are a projection of.
- `others`, `connections` and `error_boundaries`: everything else the plane draws, for the drawing.
- `implicit_paths`: what a process does without a sequence connection, for the flow check.
- `add_node`, `update_node`, `remove_node`, `add_link`, `update_link`, `remove_link`: the same changes the written outline
  makes, including the shapes and edges that place them (`bpmn_lanes` changes pools and lanes).
- `link_problem`: which connections BPMN 2.0 notation allows between two kinds of element.
- `relocate_foreign`: moves elements of other namespaces where the schema permits them, so every editor keeps them.

Design decisions:
- A document with a DTD or an entity declaration is refused before it is parsed, and the parser resolves no entity and
  reads no network resource.
- The tree is changed in place, so an element this module does not know about is kept as it is.
- Flow nodes are the direct children of a process (or collaboration): what is inside a sub-process is kept and not
  projected, and moves with it.
- An element with no name is projected under its type's label, because a step always has a name. An annotation's text is
  prose, so its step takes the start of a long one.
- A pool is a participant and a lane a lane of a process. A flow node is in the deepest lane that names it, else in its
  process's pool; a note or data object, which no lane names, is in the lane its shape sits in.
- Lanes beside each other are ordered by where they are drawn.
- A failure path is an error boundary event on an activity with a sequence flow leaving it. `links` reports it as one
  `failure` connection from the activity, held under the sequence flow's id; `connections` reports what is drawn.

External dependencies: `lxml`, `bpmn_routing`. The browser editor writes the same document with `bpmn-moddle`
(`frontend/src/modules/workflow_capture/bpmnXml.ts`); `bpmnCases.json` there holds documents both are tested against.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from lxml import etree

from app.modules.workflow_capture.bpmn_routing import Box, route
from app.modules.workflow_capture.constants import NAME_MAX
from app.modules.workflow_capture.enums import FLOW_KIND_LABEL, STEP_TYPE_LABEL, FlowKind, StepType

#: Longest document, in bytes of UTF-8, and the most XML elements, steps and connections one may hold.
MAX_XML_BYTES = 1_000_000
MAX_ELEMENTS = 20_000
MAX_NODES = 500
MAX_LINKS = 1_000
MAX_CONTAINERS = 100
#: Longest element id, which is the length of the column that holds it.
MAX_ID = 255

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"
TARGET_NAMESPACE = "http://bpmn.io/schema/bpmn"

TAG_BY_TYPE: dict[str, str] = {
    "task": "task", "user_task": "userTask", "service_task": "serviceTask", "manual_task": "manualTask",
    "send_task": "sendTask", "receive_task": "receiveTask", "script_task": "scriptTask",
    "business_rule_task": "businessRuleTask", "start_event": "startEvent",
    "intermediate_event": "intermediateThrowEvent", "end_event": "endEvent",
    "exclusive_gateway": "exclusiveGateway", "parallel_gateway": "parallelGateway",
    "inclusive_gateway": "inclusiveGateway", "event_based_gateway": "eventBasedGateway",
    "complex_gateway": "complexGateway", "call_activity": "callActivity", "sub_process": "subProcess",
    "transaction": "transaction", "adhoc_sub_process": "adHocSubProcess",
    "data_object": "dataObjectReference", "annotation": "textAnnotation",
}
TYPE_BY_TAG: dict[str, str] = {tag: step_type for step_type, tag in TAG_BY_TYPE.items()} | {
    "intermediateCatchEvent": "intermediate_event",
}

ACTIVITIES = frozenset({
    "task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "script_task",
    "business_rule_task", "call_activity", "sub_process", "transaction", "adhoc_sub_process",
})
EVENTS = frozenset({"start_event", "intermediate_event", "end_event"})
GATEWAYS = frozenset({
    "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway",
})
#: The size a boundary event is drawn at, as (width, height).
BOUNDARY_SIZE = (36, 36)
#: The kinds of end that are not steps: a pool, and an element this module draws as it is without projecting it.
POOL_END = "pool"
OTHER_END = "other"
#: Attributes only some types have, dropped when an element's type changes.
_TYPE_ATTRIBUTES = (
    "scriptFormat", "implementation", "eventGatewayType", "instantiate", "activationCondition", "method", "protocol",
    "ordering", "cancelRemainingInstances", "triggeredByEvent", "calledElement", "operationRef", "messageRef",
)
_ARTIFACT_TAGS = frozenset({"association", "textAnnotation", "group"})
#: What an activity holds ahead of its data associations, in the order the schema requires.
_BEFORE_DATA = ("documentation", "extensionElements", "auditing", "monitoring", "categoryValueRef", "incoming",
                "outgoing", "ioSpecification", "property")
#: What survives a change of an element's type.
_KEPT_CHILDREN = frozenset({
    "documentation", "extensionElements", "incoming", "outgoing", "property", "dataInputAssociation",
    "dataOutputAssociation",
})

#: The size a new element of a type is drawn at, as (width, height).
SIZES: dict[str, tuple[int, int]] = {
    **{step_type: (120, 80) for step_type in ACTIVITIES},
    **{step_type: (36, 36) for step_type in EVENTS},
    **{step_type: (50, 50) for step_type in GATEWAYS},
    "data_object": (36, 50), "annotation": (140, 50),
}
_ORIGIN = (160, 120)
_GAP = 60
_ROW_WIDTH = 1400
#: Shapes whose middles fall in one band of this height are taken to be in one row.
_ROW_BAND = 200


class BpmnError(ValueError):
    """A document, or a change to one, that is refused. The message may be shown to the caller."""


@dataclass(frozen=True)
class Node:
    """A step the document draws."""

    id: str
    step_type: str
    name: str
    #: The pool or lane it is in, by element id.
    lane: str | None = None


@dataclass(frozen=True)
class Container:
    """A pool or lane the document draws. `parent` is the lane or pool a lane sits in; `pool` is its pool, if any."""

    id: str
    kind: str
    name: str
    parent: str | None = None
    pool: str | None = None


@dataclass(frozen=True)
class Other:
    """A shape of the drawing that is no step, pool or lane, kept as it is."""

    id: str
    tag: str
    name: str


@dataclass(frozen=True)
class Link:
    """A connection the document draws."""

    id: str
    kind: str
    source: str
    target: str
    label: str


def link_problem(kind: str, source_type: str, target_type: str, label: str = "", *, same_pool: bool = True) -> str | None:
    """Why BPMN notation does not allow this connection, or `None` when it does. An end is a step type, `pool`, or `other`."""
    ends = {source_type, target_type}
    if kind == FlowKind.SEQUENCE.value:
        if ends & {"annotation", "data_object"}:
            return "An annotation or data object is joined with an association, not a sequence connection."
        if POOL_END in ends or not same_pool:
            return "A sequence connection cannot leave its pool."
        return None
    if kind == FlowKind.MESSAGE.value:
        if same_pool:
            return "A message connection joins two different pools."
        if ends & {"annotation", "data_object"} or ends & GATEWAYS:
            return "A message connection joins activities, events and pools."
        if source_type == "start_event" or target_type == "end_event":
            return "A start event sends no message and an end event receives none."
        return None
    if kind == FlowKind.FAILURE.value:
        if source_type not in ACTIVITIES:
            return "A failure path starts at a task or sub-process."
        if target_type in ("annotation", "data_object", "start_event"):
            return "A failure path cannot lead to a start event, an annotation or a data object."
        if POOL_END in ends or not same_pool:
            return "A failure path cannot leave its pool."
        return None
    if kind == FlowKind.ASSOCIATION.value:
        if label:
            return "BPMN gives an association no label."
        if "annotation" in ends:
            return None
        if "data_object" in ends and ends & ACTIVITIES:
            return None
        return "An association joins an annotation to a step, or a data object to a task or sub-process."
    return f"A BPMN diagram has no {FLOW_KIND_LABEL.get(kind, kind).lower()} connections."


def default_name(step_type: str) -> str:
    """The name a step takes when its element has none."""
    return STEP_TYPE_LABEL[step_type]


def _q(local: str, namespace: str = BPMN) -> str:
    return f"{{{namespace}}}{local}"


def _local(element: Any) -> str | None:
    """The local name of an element of the BPMN namespace, or `None` for anything else."""
    tag = element.tag
    if not isinstance(tag, str) or not tag.startswith(f"{{{BPMN}}}"):
        return None
    return tag[len(BPMN) + 2:]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _number(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def _format(value: float) -> str:
    return str(round(value))


def _spaced(text: str | None) -> str:
    """Text as one line with single spaces."""
    return " ".join((text or "").split())


def _inside(point: tuple[float, float], box: Box) -> bool:
    return box[0] <= point[0] <= box[0] + box[2] and box[1] <= point[1] <= box[1] + box[3]


class BpmnDocument:
    """One parsed BPMN 2.0 document."""

    def __init__(self, root: Any) -> None:
        self.root = root

    # --- Reading and writing the text --------------------------------------

    @classmethod
    def from_text(cls, text: str) -> BpmnDocument:
        """Parses an untrusted document.

        Raises:
            BpmnError: It is too large, declares a DTD or an entity, is not well-formed, is not a BPMN document, or holds
                too many elements or two with one id.
        """
        data = text.encode("utf-8", errors="replace")
        if len(data) > MAX_XML_BYTES:
            raise BpmnError("The diagram is too large.")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise BpmnError("A diagram may not declare a document type or entities.")
        parser = etree.XMLParser(
            encoding="utf-8", resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
            huge_tree=False, remove_pis=True,
        )
        try:
            root = etree.fromstring(data, parser)
        except etree.XMLSyntaxError as exc:
            raise BpmnError("The diagram is not well-formed XML.") from exc
        if root.tag != _q("definitions"):
            raise BpmnError("The diagram is not a BPMN 2.0 document.")
        ids: set[str] = set()
        for count, element in enumerate(root.iter(), start=1):
            if count > MAX_ELEMENTS:
                raise BpmnError("The diagram holds too many elements.")
            found = element.get("id") if isinstance(element.tag, str) else None
            if found is None:
                continue
            if len(found) > MAX_ID:
                raise BpmnError("The diagram holds an element id that is too long.")
            if found in ids:
                raise BpmnError("Two elements of the diagram have the same id.")
            ids.add(found)
        document = cls(root)
        document.nodes()
        document.links()
        return document

    @classmethod
    def empty(cls) -> BpmnDocument:
        """A document with one process and nothing on it."""
        root = etree.Element(_q("definitions"), nsmap={"bpmn": BPMN, "bpmndi": BPMNDI, "dc": DC, "di": DI})
        root.set("id", _new_id("Definitions"))
        root.set("targetNamespace", TARGET_NAMESPACE)
        document = cls(root)
        document._plane()
        return document

    def to_text(self) -> str:
        """The document as XML text."""
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + etree.tostring(self.root, encoding="unicode")

    def relocate_foreign(self) -> int:
        """Moves each element of another namespace that sits directly in a BPMN element into its `extensionElements`,
        where the schema permits it. Returns how many could not be moved, because they sit at the top of the document."""
        bpmn_elements = [e for e in self.root.iter() if _local(e) is not None and _local(e) != "extensionElements"]
        left = 0
        for element in bpmn_elements:
            foreign = [
                child for child in element
                if isinstance(child.tag, str) and not child.tag.startswith((f"{{{BPMN}}}", f"{{{BPMNDI}}}"))
            ]
            if not foreign:
                continue
            if element is self.root:
                left += len(foreign)
                continue
            holder = element.find(_q("extensionElements"))
            if holder is None:
                holder = etree.Element(_q("extensionElements"))
                _insert_after(element, holder, ("documentation",))
            for child in foreign:
                holder.append(child)
        return left

    # --- Finding -----------------------------------------------------------

    def _containers(self) -> list[Any]:
        return [child for child in self.root if _local(child) in ("process", "collaboration")]

    def processes(self) -> list[Any]:
        """The process elements."""
        return [child for child in self.root if _local(child) == "process"]

    def collaboration(self) -> Any:
        """The collaboration element, or `None`."""
        return self.root.find(_q("collaboration"))

    def participants(self) -> list[Any]:
        """The pools' elements, in document order."""
        found = self.collaboration()
        return [] if found is None else [c for c in found if _local(c) == "participant" and c.get("id")]

    def process_by_id(self, process_id: str | None) -> Any:
        return next((p for p in self.processes() if p.get("id") == process_id), None)

    def pool_of_process(self, process_id: str | None) -> str | None:
        """The id of the pool that shows a process, or `None`."""
        return next((p.get("id") for p in self.participants() if p.get("processRef") == process_id), None)

    def _process(self) -> Any:
        found = self.root.find(_q("process"))
        if found is None:
            found = etree.Element(_q("process"), id=_new_id("Process"), isExecutable="false")
            diagram = self.root.find(_q("BPMNDiagram", BPMNDI))
            if diagram is None:
                self.root.append(found)
            else:
                diagram.addprevious(found)
        return found

    def new_process(self) -> Any:
        """Adds an empty process."""
        process = etree.Element(_q("process"), id=_new_id("Process"), isExecutable="false")
        diagram = self.root.find(_q("BPMNDiagram", BPMNDI))
        if diagram is None:
            self.root.append(process)
        else:
            diagram.addprevious(process)
        return process

    def plane(self) -> Any:
        """The plane of the first drawing."""
        return self._plane()

    def _plane(self) -> Any:
        plane = self.root.find(f"{_q('BPMNDiagram', BPMNDI)}/{_q('BPMNPlane', BPMNDI)}")
        if plane is not None:
            return plane
        process = self._process()
        diagram = etree.SubElement(self.root, _q("BPMNDiagram", BPMNDI), id=_new_id("BPMNDiagram"))
        return etree.SubElement(
            diagram, _q("BPMNPlane", BPMNDI), id=_new_id("BPMNPlane"), bpmnElement=process.get("id"),
        )

    @staticmethod
    def new_id(prefix: str) -> str:
        """A new element id with a readable prefix."""
        return _new_id(prefix)

    def main_process(self) -> Any:
        """The first process, created when the document has none."""
        return self._process()

    def node_elements(self) -> list[tuple[Any, str]]:
        """`(element, step type)` of every step."""
        return list(self._node_elements())

    def move_to_process(self, element: Any, process: Any) -> None:
        """Moves a step, and the data object it refers to, into another process."""
        data_id = element.get("dataObjectRef")
        if data_id is not None:
            for found in self.processes():
                for child in list(found):
                    if _local(child) == "dataObject" and child.get("id") == data_id:
                        self._insert_flow_element(process, child)
        if _local(element) == "textAnnotation":
            process.append(element)
        else:
            self._insert_flow_element(process, element)

    def move_link(self, element_id: str, process: Any) -> None:
        """Moves a sequence connection into another process."""
        element = next(e for e, *_ in self._link_elements() if e.get("id") == element_id)
        self._insert_flow_element(process, element)

    def change_flow_kind(self, element_id: str, kind: str) -> None:
        """Makes a sequence connection a message connection or the reverse, keeping its id and label."""
        element, current, source, target = next(f for f in self._link_elements() if f[0].get("id") == element_id)
        if current == kind:
            return
        element.tag = _q("messageFlow" if kind == "message" else "sequenceFlow")
        element.getparent().remove(element)
        ends = {e.get("id"): e for e, _ in self._node_elements()}
        if kind == "message":
            for end in ends.values():
                for child in list(end):
                    if _local(child) in ("incoming", "outgoing") and (child.text or "").strip() == element_id:
                        end.remove(child)
            for child in list(element):
                if _local(child) == "conditionExpression":
                    element.remove(child)
            _insert_after(self.collaboration(), element, ("documentation", "extensionElements", "participant", "messageFlow"))
        else:
            self._insert_flow_element(ends[source].getparent(), element)
            _add_reference(ends[source], "outgoing", element_id)
            _add_reference(ends[target], "incoming", element_id)

    def _node_elements(self) -> Iterator[tuple[Any, str]]:
        for container in self._containers():
            for child in container:
                step_type = TYPE_BY_TAG.get(_local(child) or "")
                if step_type is not None and child.get("id"):
                    yield child, step_type

    def _element(self, element_id: str) -> tuple[Any, str]:
        for element, step_type in self._node_elements():
            if element.get("id") == element_id:
                return element, step_type
        raise BpmnError("The diagram has no such step.")

    def node_types(self) -> dict[str, str]:
        """`{element id: step type}` of what the document draws."""
        return {element.get("id"): step_type for element, step_type in self._node_elements()}

    def _name_of(self, element: Any, step_type: str) -> str:
        if step_type == "annotation":
            return element.findtext(_q("text")) or ""
        return element.get("name") or ""

    @staticmethod
    def size_of(step_type: str) -> tuple[int, int]:
        """The size an element of a type is drawn at when it is new."""
        return SIZES[step_type]

    def annotation_text(self, element: Any) -> str:
        return self._name_of(element, "annotation")

    def projected_name(self, element: Any, step_type: str) -> str:
        """The name a step takes from its element."""
        name = _spaced(self._name_of(element, step_type))
        if step_type == "annotation":
            name = name[:NAME_MAX].rstrip()
        return name or default_name(step_type)

    def _lane_sets(self, process: Any) -> Iterator[tuple[Any, Any]]:
        """`(lane, lane it sits in or None)` of a process, each lane ahead of those inside it, siblings as drawn."""

        def walk(holder: Any, parent: Any) -> Iterator[tuple[Any, Any]]:
            lanes = [
                lane for found in holder if _local(found) in ("laneSet", "childLaneSet")
                for lane in found if _local(lane) == "lane" and lane.get("id")
            ]
            boxes = {lane.get("id"): self.bounds(lane.get("id")) for lane in lanes}

            def place(lane: Any) -> tuple[float, float]:
                box = boxes[lane.get("id")]
                return (box[1], box[0]) if box else (0.0, 0.0)

            for lane in sorted(lanes, key=place):
                yield lane, parent
                yield from walk(lane, lane)

        yield from walk(process, None)

    def containers(self) -> list[Container]:
        """The pools and lanes the document draws: each pool followed by its lanes, then lanes of a process that no pool
        shows.

        Raises:
            BpmnError: There are too many, or a name is too long.
        """
        found: list[Container] = []
        shown: set[str] = set()

        def lanes_of(process: Any, pool: str | None) -> None:
            if process is None:
                return
            for lane, parent in self._lane_sets(process):
                found.append(Container(
                    lane.get("id"), "lane", _spaced(lane.get("name")) or "Lane",
                    parent.get("id") if parent is not None else pool, pool,
                ))

        for participant in self.participants():
            pool = participant.get("id")
            found.append(Container(pool, "pool", _spaced(participant.get("name")) or "Pool", None, pool))
            reference = participant.get("processRef")
            if reference and reference not in shown:
                shown.add(reference)
                lanes_of(self.process_by_id(reference), pool)
        for process in self.processes():
            if process.get("id") not in shown:
                lanes_of(process, None)
        if len(found) > MAX_CONTAINERS:
            raise BpmnError(f"A diagram holds at most {MAX_CONTAINERS} pools and lanes.")
        if any(len(c.name) > NAME_MAX for c in found):
            raise BpmnError(f"A pool or lane name on the diagram is longer than {NAME_MAX} characters.")
        return found

    def lane_element(self, lane_id: str) -> Any:
        """The element of a lane, or `None`."""
        return next(
            (lane for process in self.processes() for lane, _ in self._lane_sets(process) if lane.get("id") == lane_id),
            None,
        )

    def _referenced_lanes(self) -> dict[str, str]:
        """`{flow node id: deepest lane that names it}`."""
        found: dict[str, str] = {}
        for process in self.processes():
            for lane, _ in self._lane_sets(process):
                for child in lane:
                    if _local(child) == "flowNodeRef" and child.text:
                        found[child.text.strip()] = lane.get("id")
        return found

    def _lanes_of_elements(self) -> dict[str, str | None]:
        """`{element id of a step: the pool or lane it is in}`."""
        containers = self.containers()
        referenced = self._referenced_lanes()
        boxes = [(c, self.bounds(c.id)) for c in containers]
        found: dict[str, str | None] = {}
        for element, step_type in self._node_elements():
            element_id = element.get("id")
            parent = element.getparent()
            pool = self.pool_of_process(parent.get("id")) if _local(parent) == "process" else None
            lane = referenced.get(element_id)
            if lane is None and step_type in ("annotation", "data_object"):
                box = self.bounds(element_id)
                if box is not None:
                    middle = (box[0] + box[2] / 2, box[1] + box[3] / 2)
                    holding = [
                        c for c, area in boxes
                        if area is not None and _inside(middle, area) and (_local(parent) != "process" or c.pool == pool)
                    ]
                    # The last of them is the deepest, a lane being listed after what holds it.
                    lane = holding[-1].id if holding else None
            found[element_id] = lane or pool
        return found

    def nodes(self) -> list[Node]:
        """The steps the document draws, in document order.

        Raises:
            BpmnError: There are too many, or a name is too long.
        """
        lanes = self._lanes_of_elements()
        found = []
        for element, step_type in self._node_elements():
            name = self.projected_name(element, step_type)
            if len(name) > NAME_MAX:
                raise BpmnError(f"A name on the diagram is longer than {NAME_MAX} characters.")
            found.append(Node(element.get("id"), step_type, name, lanes[element.get("id")]))
        if len(found) > MAX_NODES:
            raise BpmnError(f"A diagram holds at most {MAX_NODES} steps.")
        return found

    def _link_elements(self) -> Iterator[tuple[Any, str, str, str]]:
        """`(element, kind, source id, target id)` of every connection with an id."""
        kinds = {"sequenceFlow": "sequence", "messageFlow": "message", "association": "association"}
        for container in self._containers():
            for child in container:
                kind = kinds.get(_local(child) or "")
                if kind is not None and child.get("id"):
                    yield child, kind, child.get("sourceRef") or "", child.get("targetRef") or ""
        for element, _ in self._node_elements():
            for child in element:
                tag = _local(child)
                if tag is None or not child.get("id"):
                    continue
                if tag == "dataInputAssociation":
                    yield child, "association", (child.findtext(_q("sourceRef")) or "").strip(), element.get("id")
                elif tag == "dataOutputAssociation":
                    yield child, "association", element.get("id"), (child.findtext(_q("targetRef")) or "").strip()

    def connections(self) -> list[Link]:
        """Every connection of the document, whatever its ends are.

        Raises:
            BpmnError: There are too many, or a label is too long.
        """
        found = []
        for element, kind, source, target in self._link_elements():
            label = _spaced(element.get("name"))
            if len(label) > NAME_MAX:
                raise BpmnError(f"A label on the diagram is longer than {NAME_MAX} characters.")
            found.append(Link(element.get("id"), kind, source, target, label))
            if len(found) > MAX_LINKS:
                raise BpmnError(f"A diagram holds at most {MAX_LINKS} connections.")
        return found

    def links(self) -> list[Link]:
        """The connections between steps the document draws, a failure path as a `failure` connection from its activity.

        Raises:
            BpmnError: As `connections`.
        """
        nodes = self.node_types()
        boundaries = self.error_boundaries()
        found = []
        for link in self.connections():
            if link.target not in nodes:
                continue
            if link.source in nodes:
                found.append(link)
            elif link.kind == FlowKind.SEQUENCE.value and link.source in boundaries:
                found.append(Link(link.id, FlowKind.FAILURE.value, boundaries[link.source], link.target, link.label))
        return found

    def _direct(self) -> dict[str, Any]:
        """`{element id: element}` of everything directly in a process or collaboration."""
        return {
            child.get("id"): child for container in self._containers() for child in container
            if child.get("id") and _local(child) is not None
        }

    def boundary_events(self) -> list[tuple[Any, str]]:
        """`(element, id of the element it is attached to)` of every boundary event."""
        return [
            (element, element.get("attachedToRef") or "") for element in self._direct().values()
            if _local(element) == "boundaryEvent"
        ]

    def attached_to(self, element_id: str) -> list[str]:
        """The ids of the boundary events on an element."""
        return [event.get("id") for event, host in self.boundary_events() if host == element_id]

    def error_boundaries(self) -> dict[str, str]:
        """`{boundary event id: activity id}` of the error boundary events on activities."""
        types = self.node_types()
        return {
            event.get("id"): host for event, host in self.boundary_events()
            if types.get(host) in ACTIVITIES and event.find(_q("errorEventDefinition")) is not None
        }

    def implicit_paths(self) -> tuple[list[tuple[str, str]], set[str], set[str]]:
        """What the notation does without a sequence connection, by step element id.

        Returns:
            `(from, to)` pairs that are followed: the route of a boundary event that is not an error one, from its
            activity, and a link event's throw and catch. The throw events that therefore leave without a connection. And
            the activities that need no connection at all: an event sub-process, which its own event starts, and a
            compensation activity.
        """
        types = self.node_types()
        errors = self.error_boundaries()
        hosts = {event.get("id"): host for event, host in self.boundary_events()}
        pairs = [
            (hosts[link.source], link.target) for link in self.connections()
            if link.kind == FlowKind.SEQUENCE.value and link.source in hosts and link.source not in errors
            and hosts[link.source] in types and link.target in types
        ]
        throws: list[tuple[str, str]] = []
        catches: dict[str, list[str]] = {}
        alone: set[str] = set()
        for element, step_type in self._node_elements():
            element_id = element.get("id")
            if step_type in ACTIVITIES and "true" in (element.get("triggeredByEvent"), element.get("isForCompensation")):
                alone.add(element_id)
            definition = element.find(_q("linkEventDefinition"))
            if definition is None:
                continue
            name = definition.get("name") or ""
            if _local(element) == "intermediateThrowEvent":
                throws.append((element_id, name))
            elif _local(element) == "intermediateCatchEvent":
                catches.setdefault(name, []).append(element_id)
        pairs += [(throw, catch) for throw, name in throws for catch in catches.get(name, [])]
        return pairs, {throw for throw, name in throws if name in catches}, alone

    def pool_of(self, element_id: str) -> str | None:
        """The pool an end is in: itself for a pool, else its process's, or the process id where no pool shows it."""
        if any(p.get("id") == element_id for p in self.participants()):
            return element_id
        element = self._direct().get(element_id)
        if element is None:
            return None
        parent = element.getparent()
        if _local(parent) != "process":
            return None
        return self.pool_of_process(parent.get("id")) or (None if self.participants() else parent.get("id"))

    def end_type(self, element_id: str) -> str:
        """What a connection's end is: a step type, `pool` or `other`."""
        found = self.node_types().get(element_id)
        if found is not None:
            return found
        return POOL_END if any(p.get("id") == element_id for p in self.participants()) else OTHER_END

    def same_pool(self, source: str, target: str) -> bool:
        if not self.participants():
            return True
        return self.pool_of(source) == self.pool_of(target)

    def problem(self, kind: str, source: str, target: str, label: str = "") -> str | None:
        """Why the notation does not allow this connection between two elements of the document, or `None`."""
        if kind == FlowKind.FAILURE.value and source == target:
            return "A failure path leads to another step."
        return link_problem(
            kind, self.end_type(source), self.end_type(target), label, same_pool=self.same_pool(source, target),
        )

    def broken_links(self) -> dict[str, str]:
        """`{connection id: why}` for each connection between steps the notation does not allow."""
        found = {}
        for link in self.links():
            problem = self.problem(link.kind, link.source, link.target, link.label)
            if problem is not None:
                found[link.id] = problem
        return found

    def others(self) -> list[Other]:
        """The shapes of the plane that are no step, pool, lane or error boundary event: a timer boundary event, a data
        store, a group."""
        drawn = set(self.node_types()) | {c.id for c in self.containers()} | set(self.error_boundaries())
        direct = self._direct()
        found = []
        for shape in self._plane():
            element_id = shape.get("bpmnElement")
            element = direct.get(element_id)
            if element is None or element_id in drawn or shape.find(_q("Bounds", DC)) is None:
                continue
            found.append(Other(element_id, _local(element) or "", _spaced(element.get("name"))))
        return found[:MAX_NODES]

    # --- Shapes and edges --------------------------------------------------

    def _di_of(self, element_id: str) -> list[Any]:
        return [child for child in self._plane() if child.get("bpmnElement") == element_id]

    def bounds(self, element_id: str) -> Box | None:
        """`(x, y, width, height)` of an element's shape, or `None` when it has none."""
        for shape in self._di_of(element_id):
            box = shape.find(_q("Bounds", DC))
            if box is not None:
                return (
                    _number(box.get("x")), _number(box.get("y")), _number(box.get("width")), _number(box.get("height")),
                )
        return None

    def is_horizontal(self, element_id: str) -> bool:
        """Whether a pool or lane reads from left to right, which it does unless its shape says otherwise."""
        return all(shape.get("isHorizontal") != "false" for shape in self._di_of(element_id))

    def set_bounds(self, element_id: str, box: Box) -> None:
        """Places an element's shape, adding one if it has none. A label placed beside the shape moves with it."""
        shape = next((s for s in self._di_of(element_id) if s.find(_q("Bounds", DC)) is not None), None)
        if shape is None:
            self._add_shape(element_id, box)
            return
        bounds = shape.find(_q("Bounds", DC))
        dx, dy = box[0] - _number(bounds.get("x")), box[1] - _number(bounds.get("y"))
        for key, value in zip(("x", "y", "width", "height"), box, strict=True):
            bounds.set(key, _format(value))
        label = shape.find(f"{_q('BPMNLabel', BPMNDI)}/{_q('Bounds', DC)}")
        if label is not None and (dx or dy):
            label.set("x", _format(_number(label.get("x")) + dx))
            label.set("y", _format(_number(label.get("y")) + dy))

    def waypoints(self, element_id: str) -> list[tuple[float, float]]:
        for edge in self._di_of(element_id):
            return [(_number(p.get("x")), _number(p.get("y"))) for p in edge.findall(_q("waypoint", DI))]
        return []

    def set_waypoints(self, element_id: str, points: list[tuple[int, int]] | list[tuple[float, float]]) -> None:
        """Gives a connection its path, adding its edge if it has none."""
        edge = next(iter(self._di_of(element_id)), None)
        if edge is None:
            edge = etree.SubElement(self._plane(), _q("BPMNEdge", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        for found in edge.findall(_q("waypoint", DI)):
            edge.remove(found)
        for position, (x, y) in enumerate(points):
            point = etree.Element(_q("waypoint", DI), x=_format(x), y=_format(y))
            edge.insert(position, point)

    def route_of(self, kind: str, source: str, target: str) -> list[tuple[int, int]]:
        """The path a connection between two drawn elements takes."""
        a, b = self.bounds(source) or (0, 0, 0, 0), self.bounds(target) or (0, 0, 0, 0)
        element = self._direct().get(source)
        return route(
            a, b, kind, source_gateway=self.end_type(source) in GATEWAYS,
            target_gateway=self.end_type(target) in GATEWAYS, source_pool=self.end_type(source) == POOL_END,
            target_pool=self.end_type(target) == POOL_END,
            source_boundary=element is not None and _local(element) == "boundaryEvent",
        )

    def reroute(self, element_ids: set[str]) -> None:
        """Routes again every drawn connection that touches one of the elements."""
        for link in self.connections():
            if {link.source, link.target} & element_ids and self._di_of(link.id):
                self.set_waypoints(link.id, self.route_of(link.kind, link.source, link.target))

    def free_position(self, width: int, height: int) -> tuple[float, float]:
        """Where a new shape goes on a diagram without pools: right of the rightmost one of the lowest row, or on a new row
        when that is far from the start."""
        boxes = [found for found in (self.bounds(i) for i in self.node_types()) if found is not None]
        if not boxes:
            return _ORIGIN
        last = max(boxes, key=lambda b: (int((b[1] + b[3] / 2) // _ROW_BAND), b[0] + b[2]))
        x = last[0] + last[2] + _GAP
        if x + width > _ROW_WIDTH:
            return min(b[0] for b in boxes), max(b[1] + b[3] for b in boxes) + _GAP
        return x, last[1] + last[3] / 2 - height / 2

    def _add_shape(self, element_id: str, box: Box) -> None:
        shape = etree.SubElement(self._plane(), _q("BPMNShape", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        bounds = etree.SubElement(shape, _q("Bounds", DC))
        for key, value in zip(("x", "y", "width", "height"), box, strict=True):
            bounds.set(key, _format(value))

    def add_container_shape(self, element_id: str, box: Box) -> None:
        """A shape for a pool or lane, which says that it reads from left to right."""
        self._add_shape(element_id, box)
        self._di_of(element_id)[0].set("isHorizontal", "true")

    def remove_di(self, element_id: str) -> None:
        for found in self._di_of(element_id):
            found.getparent().remove(found)

    def inner_ids(self, element_id: str) -> list[str]:
        """The ids of everything inside an element, such as the content of a sub-process."""
        element = next((e for e, _ in self._node_elements() if e.get("id") == element_id), None)
        if element is None:
            return []
        return [e.get("id") for e in element.iter() if e is not element and isinstance(e.tag, str) and e.get("id")]

    # --- Changing nodes ----------------------------------------------------

    def _insert_flow_element(self, process: Any, element: Any) -> None:
        """Adds a flow element ahead of the process's artifacts, as the schema orders them."""
        for child in process:
            if _local(child) in _ARTIFACT_TAGS:
                child.addprevious(element)
                return
        process.append(element)

    def _set_name(self, element: Any, step_type: str, name: str) -> None:
        if step_type == "annotation":
            text = element.find(_q("text"))
            if text is None:
                text = etree.SubElement(element, _q("text"))
            text.text = name
        else:
            element.set("name", name)

    def _add_data_object(self, element: Any) -> None:
        data = etree.Element(_q("dataObject"), id=_new_id("DataObject"))
        self._insert_flow_element(element.getparent(), data)
        element.set("dataObjectRef", data.get("id"))

    def _drop_data_object(self, element: Any) -> None:
        data_id = element.attrib.pop("dataObjectRef", None)
        if data_id is None:
            return
        for container in self._containers():
            if any(child.get("dataObjectRef") == data_id for child in container):
                return
            for child in list(container):
                if _local(child) == "dataObject" and child.get("id") == data_id:
                    container.remove(child)

    def add_node(
        self, step_type: str, name: str, *, process_id: str | None = None, at: tuple[float, float] | None = None,
    ) -> str:
        """Draws a new step and returns its element id. `process_id` and `at` (its top left corner) say where it goes on a
        diagram with pools (`bpmn_lanes.add_step_node`).

        Raises:
            BpmnError: The type has no BPMN element, or the diagram is full.
        """
        if step_type not in TAG_BY_TYPE:
            raise BpmnError(f"A BPMN diagram has no {STEP_TYPE_LABEL.get(step_type, step_type).lower()}.")
        if len(self.node_types()) >= MAX_NODES:
            raise BpmnError(f"A diagram holds at most {MAX_NODES} steps.")
        width, height = SIZES[step_type]
        x, y = at or self.free_position(width, height)
        element_id = _new_id(TAG_BY_TYPE[step_type][0].upper() + TAG_BY_TYPE[step_type][1:])
        element = etree.Element(_q(TAG_BY_TYPE[step_type]), id=element_id)
        process = self.process_by_id(process_id)
        if process is None:
            process = self._process()
        if step_type == "annotation":
            process.append(element)
        else:
            self._insert_flow_element(process, element)
        self._set_name(element, step_type, name)
        if step_type == "data_object":
            self._add_data_object(element)
        self._add_shape(element_id, (x, y, width, height))
        return element_id

    def update_node(self, element_id: str, *, name: str | None = None, step_type: str | None = None) -> None:
        """Renames a step or changes what it is.

        Raises:
            BpmnError: The step is absent, or its connections or contents do not allow the new type.
        """
        element, current = self._element(element_id)
        if step_type is not None and step_type != current:
            self._retype(element, current, step_type)
            current = step_type
        if name is not None:
            self._set_name(element, current, name)

    def _retype(self, element: Any, old: str, new: str) -> None:
        if new not in TAG_BY_TYPE:
            raise BpmnError(f"A BPMN diagram has no {STEP_TYPE_LABEL.get(new, new).lower()}.")
        element_id = element.get("id")
        types = self.node_types() | {element_id: new}
        for link in self.links():
            if element_id in (link.source, link.target):
                problem = link_problem(
                    link.kind, types[link.source], types[link.target], link.label,
                    same_pool=self.same_pool(link.source, link.target),
                )
                if problem is not None:
                    raise BpmnError(f"{problem} Remove that connection first.")
        if new not in ACTIVITIES and self.attached_to(element_id):
            raise BpmnError("A boundary event is attached to this step, so it stays a task or sub-process.")
        if any(TYPE_BY_TAG.get(_local(child) or "") for child in element):
            raise BpmnError("This sub-process has steps inside it, so its type cannot change.")
        name = self._name_of(element, old)
        if old == "data_object":
            self._drop_data_object(element)
        for child in list(element):
            if _local(child) is not None and _local(child) not in _KEPT_CHILDREN:
                element.remove(child)
        element.attrib.pop("name", None)
        for attribute in _TYPE_ATTRIBUTES:
            element.attrib.pop(attribute, None)
        element.tag = _q(TAG_BY_TYPE[new])
        self._set_name(element, new, name)
        if new == "data_object":
            self._add_data_object(element)
        box = self.bounds(element_id)
        if box is not None and SIZES[old] != SIZES[new]:
            width, height = SIZES[new]
            self.remove_di(element_id)
            self._add_shape(element_id, (box[0] + (box[2] - width) / 2, box[1] + (box[3] - height) / 2, width, height))

    def remove_node(self, element_id: str) -> None:
        """Removes a step with its shape and every connection that touches it."""
        found = next((e for e, _ in self._node_elements() if e.get("id") == element_id), None)
        if found is None:
            return
        gone = {element_id, *self.attached_to(element_id)}
        for element, _, source, target in list(self._link_elements()):
            if source in gone or target in gone:
                self.remove_link(element.get("id"))
        # A boundary event cannot stay without the activity it is attached to.
        for container in self._containers():
            for child in list(container):
                if _local(child) == "boundaryEvent" and child.get("attachedToRef") == element_id:
                    self.remove_di(child.get("id"))
                    container.remove(child)
        self._drop_data_object(found)
        for inner in self.inner_ids(element_id):
            self.remove_di(inner)
        self.remove_lane_references(element_id)
        self.remove_di(element_id)
        found.getparent().remove(found)

    def remove_lane_references(self, element_id: str) -> None:
        """Takes an element out of every lane that names it."""
        for process in self.processes():
            for lane, _ in self._lane_sets(process):
                for child in list(lane):
                    if _local(child) == "flowNodeRef" and (child.text or "").strip() == element_id:
                        lane.remove(child)

    # --- Changing connections ----------------------------------------------

    def add_link(self, kind: str, source: str, target: str, label: str = "") -> str:
        """Draws a connection and returns its element id.

        Raises:
            BpmnError: An end is not on the diagram, or BPMN does not allow the connection.
        """
        types = self.node_types()
        if source not in types or target not in types:
            raise BpmnError("Both ends of a connection must be on the diagram.")
        problem = self.problem(kind, source, target, label)
        if problem is not None:
            raise BpmnError(problem)
        if len(self.links()) >= MAX_LINKS:
            raise BpmnError(f"A diagram holds at most {MAX_LINKS} connections.")
        source_element, target_element = self._element(source)[0], self._element(target)[0]
        if kind == FlowKind.FAILURE.value:
            return self._add_failure_path(source_element, target_element, label)
        if kind == FlowKind.SEQUENCE.value:
            element_id = _new_id("Flow")
            element = etree.Element(_q("sequenceFlow"), id=element_id, sourceRef=source, targetRef=target)
            if label:
                element.set("name", label)
            self._insert_flow_element(source_element.getparent(), element)
            _add_reference(source_element, "outgoing", element_id)
            _add_reference(target_element, "incoming", element_id)
        elif kind == FlowKind.MESSAGE.value:
            element_id = _new_id("Flow")
            element = etree.Element(_q("messageFlow"), id=element_id, sourceRef=source, targetRef=target)
            if label:
                element.set("name", label)
            _insert_after(self.collaboration(), element, ("documentation", "extensionElements", "participant", "messageFlow"))
        elif StepType.DATA_OBJECT.value in (types[source], types[target]) and {types[source], types[target]} & ACTIVITIES:
            element_id = self._add_data_association(source_element, types[source], target_element)
        else:
            element_id = _new_id("Association")
            process = source_element.getparent()
            etree.SubElement(process, _q("association"), id=element_id, sourceRef=source, targetRef=target)
        self.set_waypoints(element_id, self.route_of(kind, source, target))
        return element_id

    def _add_failure_path(self, activity: Any, target: Any, label: str) -> str:
        """An error boundary event on the foot of the activity, with a sequence flow to the target. Returns the flow's
        id."""
        element_id, boundary_id = _new_id("Flow"), _new_id("BoundaryEvent")
        count = len(self.attached_to(activity.get("id")))
        boundary = etree.Element(_q("boundaryEvent"), id=boundary_id, attachedToRef=activity.get("id"))
        etree.SubElement(boundary, _q("errorEventDefinition"), id=_new_id("ErrorEventDefinition"))
        process = activity.getparent()
        self._insert_flow_element(process, boundary)
        flow = etree.Element(_q("sequenceFlow"), id=element_id, sourceRef=boundary_id, targetRef=target.get("id"))
        if label:
            flow.set("name", label)
        self._insert_flow_element(process, flow)
        _add_reference(boundary, "outgoing", element_id)
        _add_reference(target, "incoming", element_id)
        host = self.bounds(activity.get("id")) or (*_ORIGIN, *SIZES["task"])
        width, height = BOUNDARY_SIZE
        # Events on one activity sit side by side from its right.
        x = host[0] + host[2] - width - 8 - (width + 4) * (count % 3)
        self._add_shape(boundary_id, (x, host[1] + host[3] - height / 2, width, height))
        self.set_waypoints(element_id, self.route_of(FlowKind.SEQUENCE.value, boundary_id, target.get("id")))
        return element_id

    def _add_data_association(self, source: Any, source_type: str, target: Any) -> str:
        """The association of a data object with an activity, which the schema holds inside the activity."""
        reading = source_type == "data_object"
        activity, data = (target, source) if reading else (source, target)
        element_id = _new_id("DataInputAssociation" if reading else "DataOutputAssociation")
        element = etree.Element(_q("dataInputAssociation" if reading else "dataOutputAssociation"), id=element_id)
        if reading:
            # The schema requires a target; a placeholder property of the activity stands for it, as other tools write it.
            placeholder = etree.Element(_q("property"), id=_new_id("Property"), name="__targetRef_placeholder")
            _insert_after(activity, placeholder, _BEFORE_DATA)
            etree.SubElement(element, _q("sourceRef")).text = data.get("id")
            etree.SubElement(element, _q("targetRef")).text = placeholder.get("id")
            _insert_after(activity, element, (*_BEFORE_DATA, "dataInputAssociation"))
        else:
            etree.SubElement(element, _q("targetRef")).text = data.get("id")
            _insert_after(activity, element, (*_BEFORE_DATA, "dataInputAssociation", "dataOutputAssociation"))
        return element_id

    def update_link(self, element_id: str, kind: str, source: str, target: str, label: str) -> str:
        """Changes a connection and returns its element id, which changes when it has to be drawn again.

        Raises:
            BpmnError: As `add_link`, or the connection is absent.
        """
        found = next((link for link in self.links() if link.id == element_id), None)
        if found is None:
            raise BpmnError("The diagram has no such connection.")
        types = self.node_types()
        problem = (
            "Both ends of a connection must be on the diagram."
            if source not in types or target not in types
            else self.problem(kind, source, target, label)
        )
        if problem is not None:
            raise BpmnError(problem)
        if (found.kind, found.source, found.target) != (kind, source, target):
            self.remove_link(element_id)
            return self.add_link(kind, source, target, label)
        element = next(e for e, *_ in self._link_elements() if e.get("id") == element_id)
        if label:
            element.set("name", label)
        else:
            element.attrib.pop("name", None)
        return element_id

    def remove_link(self, element_id: str) -> None:
        """Removes a connection with its edge and the references to it."""
        found = next((e for e, *_ in self._link_elements() if e.get("id") == element_id), None)
        if found is None:
            return
        parent = found.getparent()
        boundary_id = found.get("sourceRef") if _local(found) == "sequenceFlow" else None
        boundary_id = boundary_id if boundary_id in self.error_boundaries() else None
        if _local(found) == "dataInputAssociation":
            placeholder = (found.findtext(_q("targetRef")) or "").strip()
            for child in list(parent):
                if _local(child) == "property" and child.get("id") == placeholder:
                    parent.remove(child)
        parent.remove(found)
        for element in self._direct().values():
            for child in list(element):
                if _local(child) in ("incoming", "outgoing") and (child.text or "").strip() == element_id:
                    element.remove(child)
        self.remove_di(element_id)
        # An error boundary event exists for its failure path, so it goes with the last one.
        if boundary_id is not None and not any(source == boundary_id for _, _, source, _ in self._link_elements()):
            event = self._direct()[boundary_id]
            self.remove_lane_references(boundary_id)
            self.remove_di(boundary_id)
            event.getparent().remove(event)


def _insert_after(parent: Any, element: Any, earlier: tuple[str, ...]) -> None:
    """Inserts `element` after the last child whose name is one of `earlier`, or first."""
    position = 0
    for index, child in enumerate(parent):
        if _local(child) in earlier:
            position = index + 1
    parent.insert(position, element)


def _add_reference(element: Any, tag: str, flow_id: str) -> None:
    """Records a sequence flow on one of its ends (`incoming` or `outgoing`). An annotation or data object has neither."""
    reference = etree.Element(_q(tag))
    reference.text = flow_id
    earlier = ("documentation", "extensionElements", "auditing", "monitoring", "categoryValueRef", "incoming")
    _insert_after(element, reference, (*earlier, "outgoing") if tag == "outgoing" else earlier)
