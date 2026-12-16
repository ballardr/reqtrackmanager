"""
Module: modules.workflow_capture.bpmn_xml

Reading a BPMN 2.0 document that came from outside, safely, and saying which steps, pools, lanes and connections it draws
and what it holds that a workflow has no field for.

Responsibilities:
- `BpmnDocument.from_text`: parse an untrusted document within size and element limits.
- `containers`, `nodes` and `links`: the pools, lanes, steps (a step inside a sub-process names it as its parent) and
  connections the document draws, which an import turns into a workflow's content.
- `dropped`: what the document holds that is not carried over, by kind, for the import preview.

Design decisions:
- A document with a DTD or an entity declaration is refused before it is parsed, and the parser resolves no entity and
  reads no network resource. The document is never stored or changed; it is read once.
- Flow nodes are the children of a process or collaboration and of the sub-processes in them. A pool is a participant and a
  lane a lane of a process. A flow node is in the deepest lane that names it, else in its process's pool; a note or data
  object, which no lane names, is in the lane its shape sits in. A step inside a sub-process continues its parent's place.
- Lanes beside each other are ordered by where they are drawn.
- An element with no name is read under its type's label, because a step always has a name. An annotation's text is prose,
  so its step takes the start of a long one. An element's documentation is its step's description.
- An event with exactly one message, timer or conditional definition reads it as its trigger, with the words the
  definition holds; any other definition (a signal, an escalation, several) is not carried and is counted in `dropped`.
- A failure path is an error boundary event on an activity with a sequence flow leaving it; `links` reports it as one
  `failure` connection from the activity.

External dependencies: `lxml`. The browser never reads or writes a BPMN document: it downloads the server's file and
sends a chosen file to the server's preview and import. `bpmnCases.json` in the module's frontend folder holds the
documents the server's tests run against.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from lxml import etree

from app.modules.workflow_capture.bpmn_notation import (
    ACTIVITIES,
    BPMN,
    BPMNDI,
    DC,
    EVENTS,
    TYPE_BY_TAG,
    default_name,
)
from app.modules.workflow_capture.constants import MAX_BPMN_BYTES, NAME_MAX, TEXT_MAX
from app.modules.workflow_capture.enums import FlowKind

#: The most XML elements, steps, connections and pools and lanes a document may hold.
MAX_ELEMENTS = 20_000
MAX_NODES = 500
MAX_LINKS = 1_000
MAX_CONTAINERS = 100
#: Longest element id, which is the length of the column that holds it.
MAX_ID = 255

#: Elements that hold their own flow nodes.
_SUB_PROCESS_TAGS = frozenset({"subProcess", "transaction", "adHocSubProcess"})
#: The event definitions read as a trigger.
_TRIGGER_OF_DEFINITION = {
    "messageEventDefinition": "message", "timerEventDefinition": "timer", "conditionalEventDefinition": "condition",
}
_CONNECTION_KINDS = {"sequenceFlow": "sequence", "messageFlow": "message", "association": "association"}
#: What a kind of element that is read as nothing is called in the import preview.
_DROPPED_WORDS = {
    "boundaryEvent": "boundary events that are not error events", "dataStoreReference": "data stores",
    "group": "groups", "dataStore": "data stores", "dataObject": "data object definitions",
}
Box = tuple[float, float, float, float]


class BpmnError(ValueError):
    """A document that is refused. The message may be shown to the caller."""


@dataclass(frozen=True)
class Node:
    """A step the document draws.

    Attributes:
        id: The element id.
        step_type: A BPMN step type (`call_activity` and `sub_process` included).
        name: The element's name, or its type's label.
        lane: The pool or lane it is in, by element id, for a step that is directly in a process.
        parent: The sub-process element it is inside, or `None`.
        description: The element's documentation, one text.
        called: Whether it is a call activity.
        trigger: An `EventTrigger` value read from an event's one message, timer or conditional definition; `none` for
            any other step and for an event whose definition is not one of those.
        trigger_detail: The words the definition gives (the message's name, the timer's time, the condition), within
            `NAME_MAX`.
    """

    id: str
    step_type: str
    name: str
    lane: str | None = None
    parent: str | None = None
    description: str = ""
    called: bool = False
    trigger: str = "none"
    trigger_detail: str = ""


@dataclass(frozen=True)
class Container:
    """A pool or lane the document draws. `parent` is the lane or pool a lane sits in; `pool` is its pool, if any."""

    id: str
    kind: str
    name: str
    parent: str | None = None
    pool: str | None = None


@dataclass(frozen=True)
class Link:
    """A connection the document draws."""

    id: str
    kind: str
    source: str
    target: str
    label: str


def _q(local: str, namespace: str = BPMN) -> str:
    return f"{{{namespace}}}{local}"


def _local(element: Any) -> str | None:
    """The local name of an element of the BPMN namespace, or `None` for anything else."""
    tag = element.tag
    if not isinstance(tag, str) or not tag.startswith(f"{{{BPMN}}}"):
        return None
    return tag[len(BPMN) + 2:]


def _number(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def _spaced(text: str | None) -> str:
    """Text as one line with single spaces."""
    return " ".join((text or "").split())


def _inside(point: tuple[float, float], box: Box) -> bool:
    return box[0] <= point[0] <= box[0] + box[2] and box[1] <= point[1] <= box[1] + box[3]


class BpmnDocument:
    """One parsed BPMN 2.0 document, read only."""

    def __init__(self, root: Any) -> None:
        self.root = root

    @classmethod
    def from_text(cls, text: str) -> BpmnDocument:
        """Parses an untrusted document.

        Raises:
            BpmnError: It is too large, declares a DTD or an entity, is not well-formed, is not a BPMN document, holds too
                many elements or two with one id, or has too many steps, connections, pools or lanes, or a name too long.
        """
        data = text.encode("utf-8", errors="replace")
        if len(data) > MAX_BPMN_BYTES:
            raise BpmnError("The file is too large.")
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise BpmnError("A BPMN file may not declare a document type or entities.")
        parser = etree.XMLParser(
            encoding="utf-8", resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
            huge_tree=False, remove_pis=True,
        )
        try:
            root = etree.fromstring(data, parser)
        except etree.XMLSyntaxError as exc:
            raise BpmnError("The file is not well-formed XML.") from exc
        if root.tag != _q("definitions"):
            raise BpmnError("The file is not a BPMN 2.0 document.")
        ids: set[str] = set()
        for count, element in enumerate(root.iter(), start=1):
            if count > MAX_ELEMENTS:
                raise BpmnError("The file holds too many elements.")
            found = element.get("id") if isinstance(element.tag, str) else None
            if found is None:
                continue
            if len(found) > MAX_ID:
                raise BpmnError("The file holds an element id that is too long.")
            if found in ids:
                raise BpmnError("Two elements of the file have the same id.")
            ids.add(found)
        document = cls(root)
        document.nodes()
        document.links()
        document.containers()
        return document

    # --- Finding -----------------------------------------------------------

    def _containers(self) -> list[Any]:
        return [child for child in self.root if _local(child) in ("process", "collaboration")]

    def processes(self) -> list[Any]:
        """The process elements."""
        return [child for child in self.root if _local(child) == "process"]

    def participants(self) -> list[Any]:
        """The pools' elements, in document order."""
        found = self.root.find(_q("collaboration"))
        return [] if found is None else [c for c in found if _local(c) == "participant" and c.get("id")]

    def _process_by_id(self, process_id: str | None) -> Any:
        return next((p for p in self.processes() if p.get("id") == process_id), None)

    def _pool_of_process(self, process_id: str | None) -> str | None:
        return next((p.get("id") for p in self.participants() if p.get("processRef") == process_id), None)

    def _scopes(self) -> Iterator[tuple[Any, str | None]]:
        """`(element holding flow nodes, the step it is inside)`: each process and collaboration, then each sub-process in
        them, outer ones first."""
        waiting: list[tuple[Any, str | None]] = [(c, None) for c in self._containers()]
        while waiting:
            scope, owner = waiting.pop(0)
            yield scope, owner
            for child in scope:
                if _local(child) in _SUB_PROCESS_TAGS and child.get("id"):
                    waiting.append((child, child.get("id")))

    def _node_elements(self) -> Iterator[tuple[Any, str, str | None]]:
        """`(element, step type, id of the sub-process it is inside)` of every step."""
        for scope, owner in self._scopes():
            for child in scope:
                step_type = TYPE_BY_TAG.get(_local(child) or "")
                if step_type is not None and child.get("id"):
                    yield child, step_type, owner

    def node_types(self) -> dict[str, str]:
        """`{element id: step type}` of what the document draws."""
        return {element.get("id"): step_type for element, step_type, _ in self._node_elements()}

    # --- Event triggers ------------------------------------------------------

    def _definitions(self, element: Any) -> list[Any]:
        """The event definitions of an event element."""
        return [child for child in element if (_local(child) or "").endswith("EventDefinition")]

    def event_trigger(self, element: Any) -> tuple[str, str]:
        """`(trigger, words)` of an event element: its only definition when that is a message, timer or conditional one,
        else `("none", "")`. The words are the message's name, the timer's time or the condition, else the definition's
        documentation, on one line within `NAME_MAX`."""
        found = self._definitions(element)
        if len(found) != 1:
            return "none", ""
        definition = found[0]
        kind = _TRIGGER_OF_DEFINITION.get(_local(definition) or "")
        if kind is None:
            return "none", ""
        words = ""
        if kind == "message":
            ref = definition.get("messageRef")
            words = next((found.get("name") or "" for found in self.root.iter(_q("message")) if ref and found.get("id") == ref), "")
        elif kind == "timer":
            words = next((
                (child.text or "") for child in definition if _local(child) in ("timeDate", "timeDuration", "timeCycle")
            ), "")
        else:
            words = definition.findtext(_q("condition")) or ""
        if not _spaced(words):
            words = next(((child.text or "") for child in definition if _local(child) == "documentation"), "")
        return kind, _spaced(words)[:NAME_MAX]

    # --- Names and text ----------------------------------------------------

    def _name_of(self, element: Any, step_type: str) -> str:
        if step_type == "annotation":
            return element.findtext(_q("text")) or ""
        return element.get("name") or ""

    def _projected_name(self, element: Any, step_type: str) -> str:
        name = _spaced(self._name_of(element, step_type))
        if step_type == "annotation":
            name = name[:NAME_MAX].rstrip()
        return name or default_name(step_type)

    @staticmethod
    def _documentation(element: Any) -> str:
        """The element's documentation, its paragraphs separated by a blank line, within the text limit."""
        found = [(d.text or "").strip() for d in element if _local(d) == "documentation"]
        return "\n\n".join(text for text in found if text)[:TEXT_MAX]

    # --- Pools and lanes ---------------------------------------------------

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
                lanes_of(self._process_by_id(reference), pool)
        for process in self.processes():
            if process.get("id") not in shown:
                lanes_of(process, None)
        if len(found) > MAX_CONTAINERS:
            raise BpmnError(f"A BPMN file may hold at most {MAX_CONTAINERS} pools and lanes.")
        if any(len(c.name) > NAME_MAX for c in found):
            raise BpmnError(f"A pool or lane name in the file is longer than {NAME_MAX} characters.")
        return found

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
        """`{element id of a step directly in a process: the pool or lane it is in}`."""
        containers = self.containers()
        referenced = self._referenced_lanes()
        boxes = [(c, self.bounds(c.id)) for c in containers]
        found: dict[str, str | None] = {}
        for element, step_type, owner in self._node_elements():
            if owner is not None:
                continue
            element_id = element.get("id")
            parent = element.getparent()
            pool = self._pool_of_process(parent.get("id")) if _local(parent) == "process" else None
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

    # --- Steps and connections --------------------------------------------

    def nodes(self) -> list[Node]:
        """The steps the document draws, an outer step before the steps inside it, otherwise in document order.

        Raises:
            BpmnError: There are too many, or a name is too long.
        """
        lanes = self._lanes_of_elements()
        found = []
        for element, step_type, owner in self._node_elements():
            name = self._projected_name(element, step_type)
            if len(name) > NAME_MAX:
                raise BpmnError(f"A name in the file is longer than {NAME_MAX} characters.")
            trigger, words = self.event_trigger(element) if step_type in EVENTS else ("none", "")
            found.append(Node(
                element.get("id"), step_type, name, lanes.get(element.get("id")), owner, self._documentation(element),
                step_type == "call_activity", trigger, words,
            ))
            if len(found) > MAX_NODES:
                raise BpmnError(f"A BPMN file may hold at most {MAX_NODES} steps.")
        return found

    def _link_elements(self) -> Iterator[tuple[Any, str, str, str]]:
        """`(element, kind, source id, target id)` of every connection with an id."""
        for scope, _ in self._scopes():
            for child in scope:
                kind = _CONNECTION_KINDS.get(_local(child) or "")
                if kind is not None and child.get("id"):
                    yield child, kind, child.get("sourceRef") or "", child.get("targetRef") or ""
        for element, _, _ in self._node_elements():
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
                raise BpmnError(f"A label in the file is longer than {NAME_MAX} characters.")
            found.append(Link(element.get("id"), kind, source, target, label))
            if len(found) > MAX_LINKS:
                raise BpmnError(f"A BPMN file may hold at most {MAX_LINKS} connections.")
        return found

    def _boundary_events(self) -> list[tuple[Any, str]]:
        """`(element, id of the element it is attached to)` of every boundary event."""
        return [
            (child, child.get("attachedToRef") or "") for scope, _ in self._scopes() for child in scope
            if _local(child) == "boundaryEvent" and child.get("id")
        ]

    def error_boundaries(self) -> dict[str, str]:
        """`{boundary event id: activity id}` of the error boundary events on activities."""
        types = self.node_types()
        return {
            event.get("id"): host for event, host in self._boundary_events()
            if types.get(host) in ACTIVITIES and event.find(_q("errorEventDefinition")) is not None
        }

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

    # --- What is not carried ----------------------------------------------

    def bounds(self, element_id: str) -> Box | None:
        """`(x, y, width, height)` of an element's shape, or `None` when it has none."""
        plane = self.root.find(f"{_q('BPMNDiagram', BPMNDI)}/{_q('BPMNPlane', BPMNDI)}")
        if plane is None:
            return None
        for shape in plane:
            if shape.get("bpmnElement") != element_id:
                continue
            box = shape.find(_q("Bounds", DC))
            if box is not None:
                return (
                    _number(box.get("x")), _number(box.get("y")), _number(box.get("width")), _number(box.get("height")),
                )
        return None

    def dropped(self) -> dict[str, int]:
        """`{what: how many}` for what the document holds that a workflow has no field for, in a fixed order of kinds.

        The kinds are: event definitions other than one message, timer or condition (a signal, several), calls to other
        processes, vendor extension elements, boundary events that are not error events and other elements the plane
        draws, and connections left out because an end is not a step.
        """
        counts: Counter[str] = Counter()
        for element, step_type, _ in self._node_elements():
            if step_type in EVENTS and self._definitions(element) and self.event_trigger(element)[0] == "none":
                counts["event definitions"] += 1
        counts["calls to other processes"] = sum(1 for n in self.nodes() if n.called)
        counts["vendor extension elements"] = sum(
            1 for element in self.root.iter(_q("extensionElements")) if len(element)
        )
        errors = self.error_boundaries()
        for scope, _ in self._scopes():
            for child in scope:
                tag = _local(child)
                if tag in _DROPPED_WORDS and child.get("id") and child.get("id") not in errors:
                    counts[_DROPPED_WORDS[tag]] += 1
        kept = {link.id for link in self.links()}
        counts["connections between elements that are not steps"] = sum(
            1 for link in self.connections() if link.id not in kept
            and link.source not in errors
        )
        return {kind: count for kind, count in counts.items() if count}

    def title(self) -> str | None:
        """The name the document gives itself (its definitions, else its first process, else its first pool), or `None`."""
        for found in (self.root, *self.processes(), *self.participants()):
            name = _spaced(found.get("name"))
            if name:
                return name[:NAME_MAX]
        return None

    def has_drawing(self) -> bool:
        """Whether the document carries drawn positions, which an import does not keep."""
        return self.root.find(_q("BPMNDiagram", BPMNDI)) is not None
