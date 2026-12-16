"""
Module: modules.workflow_capture.drawing_content

What the layouts take: a workflow's content (`ContentOut`, with every step's effective place and the connections the
outline implies) turned into the plain values of `layout_bpmn.layout` and `blueprint_layout.layout`.

Responsibilities:
- `bpmn_content`: one level of the outline with its pools, lanes and connections, and the automatic start and end events
  of each process.
- `blueprint_content`: the top-level steps with their lanes, areas and stages.

Design decisions:
- Pure functions of the content, so a download, a report and a bundle read it the same way; the words written on lanes and
  pools are passed in (`actors.drawing_labels`) because they depend on who is reading.
- Automatic start and end events get ids that begin `auto-` and are never stored as records; an id is built from the
  process it belongs to (`drawing_places.auto_key`), so the place a person gave an event (`ContentOut.drawing_places`) is
  found again after a re-layout. An event drawn as a start in the first place of its process replaces the automatic
  start, and one drawn as an end in the last place replaces the automatic end (`outline.Resolved.event_looks`; `validation`
  reads the same rule). An event drawn as a start elsewhere is a further entry and the automatic start stays.
- A failure connection carries the place of its error boundary event (`boundary`) when a person moved it.
- An implied connection has no id of its own; it is named by its two ends.

Dependencies: `outline`, this module's enums and schemas.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from app.modules.workflow_capture import drawing_places, outline
from app.modules.workflow_capture.enums import DrawnEvent, LaneKind
from app.modules.workflow_capture.schemas import ContentOut, StepOut

#: What an automatic start or end event's id begins with.
AUTO_PREFIX = drawing_places.AUTO_PREFIX


def _is_pool(kind: str) -> bool:
    return kind == LaneKind.POOL.value


def _type_of(step: StepOut) -> str:
    """The BPMN type a step is drawn as."""
    return outline.derived_type(
        step.step_type, calls=step.call_target_id is not None, has_children=step.has_children, event_look=step.event_look,
    )


def bpmn_content(
    content: ContentOut, labels: Mapping[uuid.UUID, str] | None = None, parent: uuid.UUID | None = None,
) -> dict[str, Any]:
    """The input of `layout_bpmn.layout` for the steps of one parent.

    Args:
        content: The workflow's content as a reader is shown it.
        labels: `{lane id: words}` to write on each pool and lane instead of its name.
        parent: The step whose children to draw; `None` for the top level.

    Returns:
        `pools`, `lanes`, `steps` and `flows`. A process (the steps of this parent in one pool) is led by an automatic start
        event unless its first step is an event drawn as a start, and closed by an automatic end event unless its last step
        is an event drawn as an end.
    """
    words = labels or {}
    nested = parent is not None
    pools = [] if nested else [
        {"id": str(lane.id), "name": words.get(lane.id, lane.name)} for lane in content.lanes if _is_pool(lane.kind)
    ]
    lanes = [] if nested else [
        {"id": str(lane.id), "name": words.get(lane.id, lane.name), "pool_id": str(lane.pool_id) if lane.pool_id else None}
        for lane in content.lanes if not _is_pool(lane.kind)
    ]
    level = [s for s in content.steps if s.parent_step_id == parent]
    by_pool: dict[uuid.UUID | None, list[StepOut]] = {}
    for step in level:
        by_pool.setdefault(None if nested else step.effective_pool_id, []).append(step)

    def lane_of(step: StepOut | None) -> str | None:
        return str(step.effective_lane_id) if step is not None and step.effective_lane_id and not nested else None

    def entry(step: StepOut) -> dict[str, Any]:
        return {
            "id": str(step.id), "name": step.name, "type": _type_of(step), "trigger": step.trigger,
            "pool_id": None if nested or not step.effective_pool_id else str(step.effective_pool_id),
            "lane_id": lane_of(step), "x": step.bpmn_x, "y": step.bpmn_y,
        }

    flows: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    places = content.drawing_places
    scope = str(parent) if parent else None

    def automatic_entry(kind: str, pool: uuid.UUID | None, step_type: str, lane: str | None) -> dict[str, Any]:
        """An automatic event with the place a person gave it, if any."""
        key = drawing_places.auto_key(kind, scope, str(pool) if pool else None)
        place = places.get(key) or {}
        return {
            "id": key, "name": "", "type": step_type, "x": place.get("x"), "y": place.get("y"),
            "pool_id": str(pool) if pool else None, "lane_id": lane,
        }

    for pool, group in by_pool.items():
        taking_part = [s for s in group if s.step_type not in outline.OUTSIDE_THE_FLOW]
        first, last = (taking_part[0], taking_part[-1]) if taking_part else (None, None)
        for step in group:
            if step is first and step.event_look != DrawnEvent.START.value:
                begin = automatic_entry("start", pool, "start_event", lane_of(first))
                start = begin["id"]
                steps.append(begin)
                flows.append({"id": f"{start}-flow", "source": start, "target": str(step.id), "kind": "sequence", "label": ""})
            steps.append(entry(step))
            if step is last and step.event_look != DrawnEvent.END.value:
                finish = automatic_entry("end", pool, "end_event", lane_of(step))
                end = finish["id"]
                steps.append(finish)
                flows.append({"id": f"{end}-flow", "source": str(step.id), "target": end, "kind": "sequence", "label": ""})

    drawn = {s["id"] for s in steps}
    for flow in content.flows:
        if str(flow.source_step_id) in drawn and str(flow.target_step_id) in drawn:
            source, target = str(flow.source_step_id), str(flow.target_step_id)
            drawn_flow: dict[str, Any] = {
                "id": str(flow.id), "source": source, "target": target, "kind": flow.flow_kind, "label": flow.label,
            }
            moved = places.get(drawing_places.boundary_key(source, target))
            if flow.flow_kind == "failure" and moved:
                drawn_flow["boundary"] = {"side": moved["side"], "offset": moved["offset"]}
            flows.append(drawn_flow)
    for implied in content.implied_flows:
        source, target = str(implied.source_step_id), str(implied.target_step_id)
        if source in drawn and target in drawn:
            flows.append({
                "id": f"implied-{source}-{target}", "source": source, "target": target, "kind": implied.flow_kind,
                "label": "",
            })
    return {
        "pools": pools, "lanes": lanes, "steps": steps, "flows": flows, "connection_routing": content.connection_routing,
        "boundary_symbol": content.boundary_symbol, "boundary_position": content.boundary_position,
    }


def blueprint_content(content: ContentOut, labels: Mapping[uuid.UUID, str] | None = None) -> dict[str, Any]:
    """The input of `blueprint_layout.layout`: the lanes (pools are not rows) with their areas, the stages, the top-level
    steps with where each sits and how many children it has, and the connections between them.

    Args:
        content: The workflow's content as a reader is shown it; its `line_names` says where the lines are named.
        labels: `{lane id: words}` to write on each lane instead of its name.
    """
    words = labels or {}
    top = [s for s in content.steps if s.parent_step_id is None]
    children: dict[uuid.UUID, int] = {}
    for step in content.steps:
        if step.parent_step_id is not None:
            children[step.parent_step_id] = children.get(step.parent_step_id, 0) + 1
    shown = {str(s.id) for s in top}
    flows = [
        {
            "id": str(f.id), "source_step_id": str(f.source_step_id), "target_step_id": str(f.target_step_id),
            "flow_kind": f.flow_kind, "label": f.label,
        }
        for f in content.flows if str(f.source_step_id) in shown and str(f.target_step_id) in shown
    ]
    flows += [
        {
            "id": f"implied-{i.source_step_id}-{i.target_step_id}", "source_step_id": str(i.source_step_id),
            "target_step_id": str(i.target_step_id), "flow_kind": i.flow_kind, "label": "",
        }
        for i in content.implied_flows if str(i.source_step_id) in shown and str(i.target_step_id) in shown
    ]
    return {
        "line_names": content.line_names,
        "connection_routing": content.connection_routing,
        "areas": [
            {"id": str(a.id), "name": a.name, "line_above": a.line_above, "line_label": a.line_label}
            for a in content.areas
        ],
        "lanes": [
            {"id": str(lane.id), "name": words.get(lane.id, lane.name), "area_id": str(lane.area_id) if lane.area_id else None}
            for lane in content.lanes if not _is_pool(lane.kind)
        ],
        "stages": [{"id": str(s.id), "name": s.name} for s in content.stages],
        "steps": [
            {
                "id": str(s.id), "name": s.name,
                "lane_id": str(s.effective_lane_id) if s.effective_lane_id else None,
                "stage_id": str(s.effective_stage_id) if s.effective_stage_id else None,
                "children": children.get(s.id, 0),
            }
            for s in top
        ],
        "flows": flows,
    }

