"""
Module: modules.workflow_capture.bpmn_xml

The BPMN 2.0 document of a diagram: reading it safely, saying which steps and connections it draws, and changing it.

Responsibilities:
- `BpmnDocument.from_text`: parse an untrusted document within size and element limits.
- `nodes` and `links`: what the document draws, which the step and flow rows are a projection of.
- `add_node`, `update_node`, `remove_node`, `add_link`, `update_link`, `remove_link`: the same changes the written outline
  makes, including the shapes and edges that place them.
- `link_problem`: which connections BPMN 2.0 notation allows between two kinds of element.

Design decisions:
- A document with a DTD or an entity declaration is refused before it is parsed, and the parser resolves no entity and
  reads no network resource.
- The tree is changed in place, so an element this module does not know about is kept as it is.
- Flow nodes are the direct children of a process (or collaboration): what is inside a sub-process is kept and not
  projected.
- An element with no name is projected under its type's label, because a step always has a name.

External dependencies: `lxml`. The browser editor writes the same document with `bpmn-moddle`
(`frontend/src/modules/workflow_capture/bpmnXml.ts`); `bpmnCases.json` there holds documents both are tested against.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from lxml import etree

from app.modules.workflow_capture.constants import NAME_MAX
from app.modules.workflow_capture.enums import FLOW_KIND_LABEL, STEP_TYPE_LABEL, FlowKind, StepType

#: Longest document, in bytes of UTF-8, and the most XML elements, steps and connections one may hold.
MAX_XML_BYTES = 1_000_000
MAX_ELEMENTS = 20_000
MAX_NODES = 500
MAX_LINKS = 1_000
#: Longest element id, which is the length of the column that holds it.
MAX_ID = 255

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"
TARGET_NAMESPACE = "http://bpmn.io/schema/bpmn"

TAG_BY_TYPE: dict[str, str] = {
    "task": "task", "user_task": "userTask", "service_task": "serviceTask", "manual_task": "manualTask",
    "send_task": "sendTask", "receive_task": "receiveTask", "start_event": "startEvent",
    "intermediate_event": "intermediateThrowEvent", "end_event": "endEvent",
    "exclusive_gateway": "exclusiveGateway", "parallel_gateway": "parallelGateway",
    "inclusive_gateway": "inclusiveGateway", "call_activity": "callActivity", "sub_process": "subProcess",
    "data_object": "dataObjectReference", "annotation": "textAnnotation",
}
TYPE_BY_TAG: dict[str, str] = {tag: step_type for step_type, tag in TAG_BY_TYPE.items()} | {
    "intermediateCatchEvent": "intermediate_event",
}

ACTIVITIES = frozenset({
    "task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "call_activity", "sub_process",
})
EVENTS = frozenset({"start_event", "intermediate_event", "end_event"})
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
    "exclusive_gateway": (50, 50), "parallel_gateway": (50, 50), "inclusive_gateway": (50, 50),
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


@dataclass(frozen=True)
class Link:
    """A connection the document draws."""

    id: str
    kind: str
    source: str
    target: str
    label: str


def link_problem(kind: str, source_type: str, target_type: str, label: str = "") -> str | None:
    """Why BPMN notation does not allow this connection, or `None` when it does."""
    ends = {source_type, target_type}
    if kind == FlowKind.SEQUENCE.value:
        if ends & {"annotation", "data_object"}:
            return "An annotation or data object is joined with an association, not a sequence connection."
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

    # --- Finding -----------------------------------------------------------

    def _containers(self) -> list[Any]:
        return [child for child in self.root if _local(child) in ("process", "collaboration")]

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

    def _plane(self) -> Any:
        plane = self.root.find(f"{_q('BPMNDiagram', BPMNDI)}/{_q('BPMNPlane', BPMNDI)}")
        if plane is not None:
            return plane
        process = self._process()
        diagram = etree.SubElement(self.root, _q("BPMNDiagram", BPMNDI), id=_new_id("BPMNDiagram"))
        return etree.SubElement(
            diagram, _q("BPMNPlane", BPMNDI), id=_new_id("BPMNPlane"), bpmnElement=process.get("id"),
        )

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

    def nodes(self) -> list[Node]:
        """The steps the document draws, in document order.

        Raises:
            BpmnError: There are too many, or a name is too long.
        """
        found = []
        for element, step_type in self._node_elements():
            name = " ".join(self._name_of(element, step_type).split())
            if len(name) > NAME_MAX:
                raise BpmnError(f"A name on the diagram is longer than {NAME_MAX} characters.")
            found.append(Node(element.get("id"), step_type, name or default_name(step_type)))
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

    def links(self) -> list[Link]:
        """The connections between steps the document draws.

        Raises:
            BpmnError: There are too many, or a label is too long.
        """
        nodes = self.node_types()
        found = []
        for element, kind, source, target in self._link_elements():
            if source not in nodes or target not in nodes:
                continue
            label = " ".join((element.get("name") or "").split())
            if len(label) > NAME_MAX:
                raise BpmnError(f"A label on the diagram is longer than {NAME_MAX} characters.")
            found.append(Link(element.get("id"), kind, source, target, label))
        if len(found) > MAX_LINKS:
            raise BpmnError(f"A diagram holds at most {MAX_LINKS} connections.")
        return found

    # --- Shapes and edges --------------------------------------------------

    def _di_of(self, element_id: str) -> list[Any]:
        return [child for child in self._plane() if child.get("bpmnElement") == element_id]

    def bounds(self, element_id: str) -> tuple[float, float, float, float] | None:
        """`(x, y, width, height)` of an element's shape, or `None` when it has none."""
        for shape in self._di_of(element_id):
            box = shape.find(_q("Bounds", DC))
            if box is not None:
                return (
                    _number(box.get("x")), _number(box.get("y")), _number(box.get("width")), _number(box.get("height")),
                )
        return None

    def _free_position(self, width: int, height: int) -> tuple[float, float]:
        """Where a new shape goes: right of the rightmost one of the lowest row, or on a new row when that is far from
        the start."""
        boxes = [found for found in (self.bounds(i) for i in self.node_types()) if found is not None]
        if not boxes:
            return _ORIGIN
        last = max(boxes, key=lambda b: (int((b[1] + b[3] / 2) // _ROW_BAND), b[0] + b[2]))
        x = last[0] + last[2] + _GAP
        if x + width > _ROW_WIDTH:
            return min(b[0] for b in boxes), max(b[1] + b[3] for b in boxes) + _GAP
        return x, last[1] + last[3] / 2 - height / 2

    def _add_shape(self, element_id: str, box: tuple[float, float, float, float]) -> None:
        shape = etree.SubElement(self._plane(), _q("BPMNShape", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        bounds = etree.SubElement(shape, _q("Bounds", DC))
        for key, value in zip(("x", "y", "width", "height"), box, strict=True):
            bounds.set(key, _format(value))

    def _add_edge(self, element_id: str, source: str, target: str) -> None:
        edge = etree.SubElement(self._plane(), _q("BPMNEdge", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        a, b = self.bounds(source) or (0, 0, 0, 0), self.bounds(target) or (0, 0, 0, 0)
        for x, y in _facing_points(a, b):
            etree.SubElement(edge, _q("waypoint", DI), x=_format(x), y=_format(y))

    def _remove_di(self, element_id: str) -> None:
        for found in self._di_of(element_id):
            found.getparent().remove(found)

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

    def add_node(self, step_type: str, name: str) -> str:
        """Draws a new step and returns its element id.

        Raises:
            BpmnError: The type has no BPMN element, or the diagram is full.
        """
        if step_type not in TAG_BY_TYPE:
            raise BpmnError(f"A BPMN diagram has no {STEP_TYPE_LABEL.get(step_type, step_type).lower()}.")
        if len(self.node_types()) >= MAX_NODES:
            raise BpmnError(f"A diagram holds at most {MAX_NODES} steps.")
        width, height = SIZES[step_type]
        x, y = self._free_position(width, height)
        element_id = _new_id(TAG_BY_TYPE[step_type][0].upper() + TAG_BY_TYPE[step_type][1:])
        element = etree.Element(_q(TAG_BY_TYPE[step_type]), id=element_id)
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
                problem = link_problem(link.kind, types[link.source], types[link.target], link.label)
                if problem is not None:
                    raise BpmnError(f"{problem} Remove that connection first.")
        if any(TYPE_BY_TAG.get(_local(child) or "") for child in element):
            raise BpmnError("This sub-process has steps inside it, so its type cannot change.")
        name = self._name_of(element, old)
        if old == "data_object":
            self._drop_data_object(element)
        for child in list(element):
            if _local(child) is not None and _local(child) not in _KEPT_CHILDREN:
                element.remove(child)
        element.attrib.pop("name", None)
        element.tag = _q(TAG_BY_TYPE[new])
        self._set_name(element, new, name)
        if new == "data_object":
            self._add_data_object(element)
        box = self.bounds(element_id)
        if box is not None and SIZES[old] != SIZES[new]:
            width, height = SIZES[new]
            self._remove_di(element_id)
            self._add_shape(element_id, (box[0] + (box[2] - width) / 2, box[1] + (box[3] - height) / 2, width, height))

    def remove_node(self, element_id: str) -> None:
        """Removes a step with its shape and every connection that touches it."""
        found = next((e for e, _ in self._node_elements() if e.get("id") == element_id), None)
        if found is None:
            return
        for element, _, source, target in list(self._link_elements()):
            if element_id in (source, target):
                self.remove_link(element.get("id"))
        # A boundary event cannot stay without the activity it is attached to.
        for container in self._containers():
            for child in list(container):
                if _local(child) == "boundaryEvent" and child.get("attachedToRef") == element_id:
                    self._remove_di(child.get("id"))
                    container.remove(child)
        self._drop_data_object(found)
        self._remove_di(element_id)
        found.getparent().remove(found)

    # --- Changing connections ----------------------------------------------

    def add_link(self, kind: str, source: str, target: str, label: str = "") -> str:
        """Draws a connection and returns its element id.

        Raises:
            BpmnError: An end is not on the diagram, or BPMN does not allow the connection.
        """
        types = self.node_types()
        if source not in types or target not in types:
            raise BpmnError("Both ends of a connection must be on the diagram.")
        problem = link_problem(kind, types[source], types[target], label)
        if problem is not None:
            raise BpmnError(problem)
        if len(self.links()) >= MAX_LINKS:
            raise BpmnError(f"A diagram holds at most {MAX_LINKS} connections.")
        source_element, target_element = self._element(source)[0], self._element(target)[0]
        if kind == FlowKind.SEQUENCE.value:
            element_id = _new_id("Flow")
            element = etree.Element(_q("sequenceFlow"), id=element_id, sourceRef=source, targetRef=target)
            if label:
                element.set("name", label)
            self._insert_flow_element(source_element.getparent(), element)
            _add_reference(source_element, "outgoing", element_id)
            _add_reference(target_element, "incoming", element_id)
        elif StepType.DATA_OBJECT.value in (types[source], types[target]) and {types[source], types[target]} & ACTIVITIES:
            element_id = self._add_data_association(source_element, types[source], target_element)
        else:
            element_id = _new_id("Association")
            etree.SubElement(self._process(), _q("association"), id=element_id, sourceRef=source, targetRef=target)
        self._add_edge(element_id, source, target)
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
        if (found.kind, found.source, found.target) != (kind, source, target):
            types = self.node_types()
            problem = (
                "Both ends of a connection must be on the diagram."
                if source not in types or target not in types
                else link_problem(kind, types[source], types[target], label)
            )
            if problem is not None:
                raise BpmnError(problem)
            self.remove_link(element_id)
            return self.add_link(kind, source, target, label)
        types = self.node_types()
        problem = link_problem(kind, types[source], types[target], label)
        if problem is not None:
            raise BpmnError(problem)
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
        if _local(found) == "dataInputAssociation":
            placeholder = (found.findtext(_q("targetRef")) or "").strip()
            for child in list(parent):
                if _local(child) == "property" and child.get("id") == placeholder:
                    parent.remove(child)
        parent.remove(found)
        for element, _ in self._node_elements():
            for child in list(element):
                if _local(child) in ("incoming", "outgoing") and (child.text or "").strip() == element_id:
                    element.remove(child)
        self._remove_di(element_id)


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


def _facing_points(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> list[tuple[float, float]]:
    """The ends of a straight line between two boxes: the middles of the sides that face each other."""
    ax, ay, bx, by = a[0] + a[2] / 2, a[1] + a[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    if abs(bx - ax) >= abs(by - ay):
        right = bx >= ax
        return [(a[0] + a[2] if right else a[0], ay), (b[0] if right else b[0] + b[2], by)]
    down = by >= ay
    return [(ax, a[1] + a[3] if down else a[1]), (bx, b[1] if down else b[1] + b[3])]
