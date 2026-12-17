"""
Module: modules.workflow_capture.bpmn_export

A workflow written as a standard BPMN 2.0 file, from its steps and the layout, for download.

Responsibilities: `export_bpmn` writes the pools and lanes, every step as its BPMN element (a step with children as an open
sub-process holding them), the explicit and implied connections, the error boundary events of failure paths, and the shapes
and waypoints of the layout.

Design decisions:
- Nothing is stored: the file is written from the steps each time, so it can never disagree with the outline.
- Positions are the layout's (`layout_bpmn`), saved positions included; a sub-process is drawn open, large enough for its
  own layout.
- The file holds names, descriptions and structure only: no actor, link, comment, tag, code or call target. A call
  activity is written without a called element.
- An event's trigger is written as the BPMN event definition BPMN allows on the element it is drawn as: a wait (an
  intermediate event with a trigger) is a catch event, and a throw or end event keeps only a message, so a timer or a
  condition on an event that ends the flow is left out of the file.
- An event is written as the element it is drawn as. BPMN forbids a start event that sends a message and an end event that
  receives one, so those are written as an intermediate throw event and an intermediate catch event; the file stays valid.
- The automatic start and end events of a process are written as events whose ids begin `auto-`, so an import of this file
  leaves them automatic.
- Every id is derived from record ids and is a valid XML name; every text goes in as XML text.

External dependencies: `lxml`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from lxml import etree

from app.modules.workflow_capture import layout_bpmn
from app.modules.workflow_capture.bpmn_notation import (
    BPMN,
    BPMNDI,
    DC,
    DI,
    EVENTS,
    TAG_BY_TYPE,
    TARGET_NAMESPACE,
)
from app.modules.workflow_capture.drawing_content import AUTO_PREFIX, bpmn_content
from app.modules.workflow_capture.enums import EventTrigger
from app.modules.workflow_capture.schemas import ContentOut

#: Space an open sub-process leaves around the layout of its steps: left and top (for its name), and in total.
_INSET_X, _INSET_Y = 20, 40
_EXTRA_W, _EXTRA_H = 40, 60
#: The event definition that writes each trigger.
_DEFINITION_OF_TRIGGER = {"message": "messageEventDefinition", "timer": "timerEventDefinition", "condition": "conditionalEventDefinition"}
#: The triggers BPMN allows on each kind of event element: a throw or end event can only send a message.
_TRIGGERS_OF_TAG = {
    "startEvent": {"message", "timer", "condition"}, "intermediateCatchEvent": {"message", "timer", "condition"},
    "intermediateThrowEvent": {"message"}, "endEvent": {"message"},
}
_NSMAP = {"bpmn": BPMN, "bpmndi": BPMNDI, "dc": DC, "di": DI}
#: What the ids of the automatic start and end events written here begin with; an import leaves such events automatic.
AUTOMATIC_ID_PREFIXES = (f"Step_{AUTO_PREFIX}start", f"Step_{AUTO_PREFIX}end")


def _q(local: str, namespace: str = BPMN) -> str:
    return f"{{{namespace}}}{local}"


def _xml_id(prefix: str, key: str) -> str:
    """A valid XML name for a record or a layout id: the prefix, then the id with anything unsafe made `_`."""
    return f"{prefix}_{''.join(c if c.isalnum() or c in '-_' else '_' for c in key)}"


def _shift(box: Sequence[int], dx: int, dy: int) -> tuple[int, int, int, int]:
    return box[0] + dx, box[1] + dy, box[2], box[3]


Holder = Callable[[str | None], Any]


def _holding(element: Any) -> Holder:
    """A holder that always answers `element`, for a level whose steps all go in one element."""
    return lambda _pool: element


class _Writer:
    """Writes one workflow into a `definitions` element."""

    def __init__(self, content: ContentOut, root: Any) -> None:
        self.content = content
        self.root = root
        self.parents = {s.parent_step_id for s in content.steps if s.parent_step_id}
        self.real = {str(s.id): s for s in content.steps}
        self.sizes: dict[str, tuple[int, int]] = {}
        self.inner: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        self.plane: Any = None
        self.collaboration: Any = None

    def _level(self, parent: uuid.UUID | None) -> tuple[dict[str, Any], dict[str, Any]]:
        """`(the layout's input, its layout)` of one level, its sub-processes at the sizes already worked out."""
        given = bpmn_content(self.content, None, parent)
        for step in given["steps"]:
            if step["id"] in self.sizes:
                step["width"], step["height"] = self.sizes[step["id"]]
        return given, layout_bpmn.layout(given)

    def _prepare(self) -> None:
        """Lays out every level, an inner one before the step that holds it, so a sub-process can be sized to its steps."""
        for step in reversed(self.content.steps):
            if step.id in self.parents:
                given, laid = self._level(step.id)
                self.inner[str(step.id)] = (given, laid)
                self.sizes[str(step.id)] = (laid["width"] + _EXTRA_W, laid["height"] + _EXTRA_H)

    def _node(self, scope: Any, step: Mapping[str, Any], sending: set[str], receiving: set[str]) -> Any:
        """Writes one step as an element of `scope`; `sending` and `receiving` are the steps at the ends of a message."""
        real = self.real.get(step["id"])
        tag = TAG_BY_TYPE[step["type"]]
        if step["type"] == "start_event" and step["id"] in sending:
            tag = TAG_BY_TYPE["intermediate_event"]
        elif step["type"] == "end_event" and step["id"] in receiving:
            tag = "intermediateCatchEvent"
        trigger = real.trigger if real is not None and step["type"] in EVENTS else EventTrigger.NONE.value
        if (
            step["type"] == "intermediate_event" and trigger != EventTrigger.NONE.value
            and not (trigger == EventTrigger.MESSAGE.value and step["id"] in sending)
        ):
            tag = "intermediateCatchEvent"
        element = etree.SubElement(scope, _q(tag), id=_xml_id("Step", step["id"]))
        if real is None:
            return element
        if trigger != EventTrigger.NONE.value and trigger in _TRIGGERS_OF_TAG[tag]:
            self._definition(element, trigger, real.trigger_detail)
        if step["type"] == "annotation":
            etree.SubElement(element, _q("text")).text = real.name
        elif real.name:
            element.set("name", real.name)
        if real.description:
            etree.SubElement(element, _q("documentation")).text = real.description
        return element

    @staticmethod
    def _definition(element: Any, trigger: str, words: str) -> None:
        """Adds the event definition of a trigger to an event element, with its words: a condition's text is its
        expression, and the words of a message or a timer are the definition's documentation."""
        definition = etree.SubElement(element, _q(_DEFINITION_OF_TRIGGER[trigger]))
        if trigger == EventTrigger.CONDITION.value:
            etree.SubElement(definition, _q("condition")).text = words
        elif words:
            etree.SubElement(definition, _q("documentation")).text = words

    def _shape(self, element_id: str, box: Sequence[int], *, expanded: bool = False, horizontal: bool = False) -> None:
        shape = etree.SubElement(self.plane, _q("BPMNShape", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        if expanded:
            shape.set("isExpanded", "true")
        if horizontal:
            shape.set("isHorizontal", "true")
        etree.SubElement(
            shape, _q("Bounds", DC), x=str(box[0]), y=str(box[1]), width=str(box[2]), height=str(box[3]),
        )

    def _edge(self, element_id: str, points: Sequence[Sequence[int]], dx: int, dy: int) -> None:
        edge = etree.SubElement(self.plane, _q("BPMNEdge", BPMNDI), id=f"{element_id}_di", bpmnElement=element_id)
        for x, y in points:
            etree.SubElement(edge, _q("waypoint", DI), x=str(x + dx), y=str(y + dy))

    def _level_into(
        self, holder: Holder, given: Mapping[str, Any], laid: Mapping[str, Any], dx: int, dy: int,
    ) -> None:
        """Writes one level's steps and shapes, then its connections and edges. `holder` finds the element a pool's steps
        go in; `dx`, `dy` move the level's layout into the page."""
        boxes = {s["id"]: s for s in laid["steps"]}
        pool_of = {s["id"]: s["pool_id"] for s in given["steps"]}
        messages = [f for f in given["flows"] if f["kind"] == "message"]
        sending, receiving = {f["source"] for f in messages}, {f["target"] for f in messages}
        for step in given["steps"]:
            element = self._node(holder(step["pool_id"]), step, sending, receiving)
            box = boxes[step["id"]]
            absolute = _shift((box["x"], box["y"], box["width"], box["height"]), dx, dy)
            real = self.real.get(step["id"])
            opened = real is not None and real.id in self.parents
            self._shape(_xml_id("Step", step["id"]), absolute, expanded=opened)
            if opened:
                assert real is not None
                inner_given, inner_laid = self.inner[str(real.id)]
                self._level_into(
                    _holding(element), inner_given, inner_laid, absolute[0] + _INSET_X,
                    absolute[1] + _INSET_Y,
                )
        placed = {f["id"]: f for f in laid["flows"]}
        for flow in given["flows"]:
            if flow["id"] not in placed:
                continue
            source, target = flow["source"], flow["target"]
            scope = holder(pool_of[source])
            flow_id = _xml_id("Flow", flow["id"])
            kind = flow["kind"]
            source_ref, target_ref = _xml_id("Step", source), _xml_id("Step", target)
            if kind == "message":
                if self.collaboration is None or pool_of[source] == pool_of[target]:
                    continue
                element = etree.SubElement(
                    self.collaboration, _q("messageFlow"), id=flow_id, sourceRef=source_ref, targetRef=target_ref,
                )
            elif kind == "failure":
                event_id = _xml_id("Boundary", flow["id"])
                event = etree.SubElement(scope, _q("boundaryEvent"), id=event_id, attachedToRef=source_ref)
                etree.SubElement(event, _q("errorEventDefinition"))
                element = etree.SubElement(scope, _q("sequenceFlow"), id=flow_id, sourceRef=event_id, targetRef=target_ref)
                for found in laid["boundaries"]:
                    if found["flow_id"] == flow["id"]:
                        self._shape(event_id, _shift((found["x"], found["y"], found["width"], found["height"]), dx, dy))
            elif kind == "association":
                element = etree.SubElement(scope, _q("association"), id=flow_id, sourceRef=source_ref, targetRef=target_ref)
            else:
                element = etree.SubElement(scope, _q("sequenceFlow"), id=flow_id, sourceRef=source_ref, targetRef=target_ref)
            if flow["label"] and kind != "association":
                element.set("name", flow["label"])
            self._edge(flow_id, placed[flow["id"]]["points"], dx, dy)

    def write(self) -> None:
        """Writes the whole workflow."""
        self._prepare()
        given, laid = bpmn_content(self.content, None, None), None
        for step in given["steps"]:
            if step["id"] in self.sizes:
                step["width"], step["height"] = self.sizes[step["id"]]
        laid = layout_bpmn.layout(given)
        pools = {p["id"]: p["name"] for p in given["pools"]}
        if pools:
            self.collaboration = etree.SubElement(self.root, _q("collaboration"), id="Collaboration_1")
        diagram = etree.SubElement(self.root, _q("BPMNDiagram", BPMNDI), id="BPMNDiagram_1")
        main = not pools or any(s["pool_id"] is None for s in given["steps"]) or any(
            lane["pool_id"] is None for lane in given["lanes"]
        )
        self.plane = etree.SubElement(
            diagram, _q("BPMNPlane", BPMNDI), id="BPMNPlane_1", bpmnElement="Collaboration_1" if pools else "Process_main",
        )
        processes: dict[str | None, Any] = {}
        for pool in ([None] if main else []) + list(pools):
            process = etree.Element(
                _q("process"), id="Process_main" if pool is None else _xml_id("Process", pool), isExecutable="false",
            )
            diagram.addprevious(process)
            processes[pool] = process
            if pool is not None:
                etree.SubElement(
                    self.collaboration, _q("participant"), id=_xml_id("Participant", pool), name=pools[pool],
                    processRef=process.get("id") or "",
                )
        for pool, process in processes.items():
            own = [lane for lane in given["lanes"] if lane["pool_id"] == pool]
            if not own:
                continue
            lane_set = etree.SubElement(process, _q("laneSet"), id=_xml_id("LaneSet", pool or "main"))
            for lane in own:
                element = etree.SubElement(lane_set, _q("lane"), id=_xml_id("Lane", lane["id"]), name=lane["name"])
                for step in given["steps"]:
                    if step["lane_id"] == lane["id"]:
                        etree.SubElement(element, _q("flowNodeRef")).text = _xml_id("Step", step["id"])
        for pool in laid["pools"]:
            self._shape(
                _xml_id("Participant", pool["id"]), (pool["x"], pool["y"], pool["width"], pool["height"]), horizontal=True,
            )
        for lane in laid["lanes"]:
            self._shape(
                _xml_id("Lane", lane["id"]), (lane["x"], lane["y"], lane["width"], lane["height"]), horizontal=True,
            )
        self._level_into(lambda pool: processes[pool if pool in processes else None], given, laid, 0, 0)


def export_bpmn(content: ContentOut, title: str) -> str:
    """The workflow as a BPMN 2.0 document.

    Args:
        content: The workflow's content as a reader is shown it.
        title: The workflow's title, which names the definitions.

    Returns:
        The document as XML text.
    """
    root = etree.Element(_q("definitions"), nsmap=_NSMAP)
    root.set("id", "Definitions_1")
    root.set("targetNamespace", TARGET_NAMESPACE)
    root.set("name", title)
    _Writer(content, root).write()
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + etree.tostring(root, encoding="unicode")
