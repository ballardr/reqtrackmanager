"""
Module: regen_drawing_cases

Rewrites the layouts in the shared drawing cases of Workflow Capture from the server's layout code, and adds the cases it
defines when they are missing. The browser's stories and the server's tests compare against these files, so run it after a
deliberate change to a layout rule and review the diff.

Usage (from `backend/`): `PYTHONPATH=. python -m app.modules.workflow_capture.regen_drawing_cases`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.modules.workflow_capture import layout_bpmn
from app.modules.workflow_capture.blueprint_layout import layout as blueprint_layout

_MODULE = Path(__file__).resolve().parents[4] / "frontend" / "src" / "modules" / "workflow_capture"
_BPMN = _MODULE / "bpmnLayoutCases.json"
_BLUEPRINT = _MODULE / "blueprintDrawingCases.json"


def _step(step_id: str, name: str, step_type: str = "task", x: int | None = None, y: int | None = None, **extra: Any) -> dict[str, Any]:
    """A BPMN layout step."""
    return {"id": step_id, "name": name, "type": step_type, "pool_id": None, "lane_id": None, "x": x, "y": y, **extra}


def _flow(flow_id: str, source: str, target: str, kind: str = "sequence", label: str = "") -> dict[str, Any]:
    return {"id": flow_id, "source": source, "target": target, "kind": kind, "label": label}


def _bpmn_cases() -> list[tuple[str, dict[str, Any]]]:
    """Each name with the BPMN layout content of a connection-routing case, in the `merge` and the `separate` routing."""
    found: list[tuple[str, dict[str, Any]]] = []
    contents: dict[str, dict[str, Any]] = {
        "a mutual pair in one row": {
            "pools": [], "lanes": [], "steps": [_step("a", "Request", x=0, y=0), _step("b", "Reply", x=240, y=0)],
            "flows": [_flow("1", "a", "b"), _flow("2", "b", "a")],
        },
        "a mutual pair one above the other": {
            "pools": [], "lanes": [], "steps": [_step("a", "Request", x=0, y=0), _step("b", "Reply", x=0, y=200)],
            "flows": [_flow("1", "a", "b"), _flow("2", "b", "a")],
        },
        "a mutual pair in different rows": {
            "pools": [], "lanes": [], "steps": [_step("a", "Request", x=0, y=0), _step("b", "Reply", x=260, y=200)],
            "flows": [_flow("1", "a", "b"), _flow("2", "b", "a")],
        },
        "a mutual pair in different pools": {
            "pools": [{"id": "p1", "name": "Customer"}, {"id": "p2", "name": "Shop"}], "lanes": [],
            "steps": [
                _step("a", "Order", pool_id="p1", x=40, y=20), _step("b", "Confirm", pool_id="p2", x=40, y=20),
            ],
            "flows": [_flow("1", "a", "b", "message", "order"), _flow("2", "b", "a", "message", "confirmation")],
        },
        "steps placed past the edges and above their pool": {
            "pools": [{"id": "p1", "name": "Shop"}], "lanes": [],
            "steps": [
                _step("a", "Early", pool_id="p1", x=-50, y=-30), _step("b", "Late", pool_id="p1", x=900, y=400),
                _step("c", "Free", x=-50, y=-30),
            ],
            "flows": [_flow("1", "a", "b"), _flow("2", "b", "c")],
        },
        "error boundary events moved to other edges": {
            "pools": [], "lanes": [],
            "steps": [
                _step("a", "Submit", x=100, y=100), _step("t", "Top", x=400, y=-100), _step("r", "Right", x=400, y=100),
                _step("l", "Left", x=-200, y=300), _step("b", "Bottom", x=100, y=300),
            ],
            "flows": [
                {**_flow("1", "a", "t", "failure"), "boundary": {"side": "top", "offset": 40}},
                {**_flow("2", "a", "r", "failure"), "boundary": {"side": "right", "offset": 500}},
                {**_flow("3", "a", "l", "failure"), "boundary": {"side": "left", "offset": 20}},
                _flow("4", "a", "b", "failure"),
            ],
        },
        "error boundary events on every edge of an activity": {
            "pools": [], "lanes": [],
            "steps": [
                _step("a", "Review the pictures after landing", "user_task", x=300, y=200),
                _step("t", "Top", x=300, y=-100), _step("r", "Right", x=600, y=200), _step("l", "Left", x=0, y=200),
                _step("b", "Bottom", x=300, y=420), _step("c", "Corner", x=600, y=420),
            ],
            "flows": [
                {**_flow("1", "a", "t", "failure", "unusable"), "boundary": {"side": "top", "offset": 0}},
                {**_flow("2", "a", "r", "failure"), "boundary": {"side": "right", "offset": 40}},
                {**_flow("3", "a", "l", "failure"), "boundary": {"side": "left", "offset": 40}},
                _flow("4", "a", "b", "failure"), _flow("5", "a", "c", "failure"),
            ],
        },
        "error boundary events outside the edge, with a bolt": {
            "pools": [], "lanes": [], "boundary_position": "outside", "boundary_symbol": "bolt",
            "steps": [
                _step("a", "Review the pictures after landing", "user_task", x=300, y=200),
                _step("t", "Top", x=300, y=-100), _step("r", "Right", x=600, y=200), _step("l", "Left", x=0, y=200),
                _step("b", "Bottom", x=300, y=420),
            ],
            "flows": [
                {**_flow("1", "a", "t", "failure"), "boundary": {"side": "top", "offset": 60}},
                {**_flow("2", "a", "r", "failure"), "boundary": {"side": "right", "offset": 40}},
                {**_flow("3", "a", "l", "failure"), "boundary": {"side": "left", "offset": 40}},
                _flow("4", "a", "b", "failure"),
            ],
        },
        "error boundary events on a sub-process": {
            "pools": [], "lanes": [],
            "steps": [
                _step("a", "Check", "sub_process", x=300, y=100), _step("b", "Fix", x=100, y=360),
                _step("c", "Skip", x=300, y=360), _step("d", "Stop", x=500, y=360),
            ],
            "flows": [_flow("1", "a", "b", "failure"), _flow("2", "a", "c", "failure"), _flow("3", "a", "d", "failure")],
        },
        "automatic events with places": {
            "pools": [{"id": "p1", "name": "Shop"}], "lanes": [],
            "steps": [
                _step("auto-start", "", "start_event", pool_id="p1", x=60, y=200), _step("a", "Pack", pool_id="p1"),
                _step("auto-end", "", "end_event", pool_id="p1", x=700, y=20),
            ],
            "flows": [_flow("1", "auto-start", "a"), _flow("2", "a", "auto-end")],
        },
        "a hub with three arrivals and three departures": {
            "pools": [], "lanes": [],
            "steps": [
                _step("hub", "Review", x=260, y=140),
                _step("i1", "Email", x=0, y=0), _step("i2", "Phone", x=0, y=140), _step("i3", "Letter", x=0, y=280),
                _step("o1", "Approve", x=520, y=0), _step("o2", "Query", x=520, y=140), _step("o3", "Decline", x=520, y=280),
            ],
            "flows": [_flow(str(n), s, "hub") for n, s in enumerate(["i1", "i2", "i3"], 1)]
            + [_flow(str(n), "hub", t) for n, t in enumerate(["o1", "o2", "o3"], 4)],
        },
        "a hub with arrivals from one layer": {
            "pools": [], "lanes": [],
            "steps": [_step(f"s{n}", f"Source {n}", x=0, y=n * 110) for n in range(6)] + [_step("hub", "Collect", x=300, y=220)],
            "flows": [_flow(str(n), f"s{n}", "hub") for n in range(6)],
        },
        "a back connection beside a forward one": {
            "pools": [], "lanes": [],
            "steps": [_step("a", "Draft", x=0, y=0), _step("b", "Check", x=200, y=0), _step("c", "Publish", x=400, y=0)],
            "flows": [_flow("1", "a", "b"), _flow("2", "b", "c"), _flow("3", "c", "a"), _flow("4", "b", "a")],
        },
        "a gateway with two arrivals and two departures": {
            "pools": [], "lanes": [],
            "steps": [
                _step("a", "Check card", x=0, y=0), _step("b", "Check invoice", x=0, y=140),
                _step("g", "Valid?", "exclusive_gateway", x=240, y=70),
                _step("c", "Pay", x=420, y=0), _step("d", "Reject", x=420, y=140),
            ],
            "flows": [_flow("1", "a", "g"), _flow("2", "b", "g"), _flow("3", "g", "c", label="yes"), _flow("4", "g", "d", label="no")],
        },
        "a boundary event and a message pair": {
            "pools": [{"id": "p1", "name": "Customer"}, {"id": "p2", "name": "Shop"}], "lanes": [],
            "steps": [
                _step("a", "Pay", pool_id="p1", x=40, y=20), _step("e", "Retry", pool_id="p1", x=280, y=20),
                _step("b", "Invoice", pool_id="p2", x=40, y=20),
            ],
            "flows": [
                _flow("1", "a", "b", "message"), _flow("2", "b", "a", "message"), _flow("3", "a", "e", "failure", "declined"),
                _flow("4", "a", "e", "failure", "timed out"),
            ],
        },
        "events and a gateway with several connections": {
            "pools": [], "lanes": [],
            "steps": [
                _step("s", "", "start_event", x=0, y=60), _step("g", "Route", "parallel_gateway", x=120, y=55),
                _step("a", "One", x=260, y=0), _step("b", "Two", x=260, y=120),
                _step("j", "Join", "parallel_gateway", x=460, y=55), _step("e", "", "end_event", x=560, y=60),
            ],
            "flows": [
                _flow("1", "s", "g"), _flow("2", "g", "a"), _flow("3", "g", "b"), _flow("4", "a", "j"), _flow("5", "b", "j"),
                _flow("6", "j", "e"), _flow("7", "j", "g"),
            ],
        },
    }
    for name, content in contents.items():
        for routing in ("merge", "separate"):
            found.append((f"{name}, {routing}", {**content, "connection_routing": routing}))
    return found


def _blueprint_cases() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each name with the content and markers of a blueprint connection-routing case, in both routings."""
    base = {
        "areas": [], "lanes": [{"id": "l1", "name": "Customer", "area_id": None}, {"id": "l2", "name": "Staff", "area_id": None}],
        "stages": [{"id": "s1", "name": "One"}, {"id": "s2", "name": "Two"}],
    }

    def step(step_id: str, lane: str, stage: str) -> dict[str, Any]:
        return {"id": step_id, "name": step_id.upper(), "lane_id": lane, "stage_id": stage, "children": 0}

    def flow(flow_id: str, source: str, target: str, label: str = "") -> dict[str, Any]:
        return {"id": flow_id, "source_step_id": source, "target_step_id": target, "flow_kind": "sequence", "label": label}

    contents: dict[str, dict[str, Any]] = {
        "a mutual pair in one cell column": {
            **base, "steps": [step("a", "l1", "s1"), step("b", "l1", "s1")], "flows": [flow("1", "a", "b"), flow("2", "b", "a")],
        },
        "a mutual pair across stages": {
            **base, "steps": [step("a", "l1", "s1"), step("b", "l1", "s2")], "flows": [flow("1", "a", "b"), flow("2", "b", "a")],
        },
        "a mutual pair across lanes and stages": {
            **base, "steps": [step("a", "l1", "s1"), step("b", "l2", "s2")], "flows": [flow("1", "a", "b"), flow("2", "b", "a")],
        },
        "a hub with six connections": {
            **base,
            "steps": [step("h", "l1", "s2")] + [step(f"x{n}", "l1" if n % 2 else "l2", "s1") for n in range(3)]
            + [step(f"y{n}", "l2" if n % 2 else "l1", "s2") for n in range(3)],
            "flows": [flow(f"i{n}", f"x{n}", "h") for n in range(3)] + [flow(f"o{n}", "h", f"y{n}") for n in range(3)],
        },
        "a stack of steps with connections beside the column": {
            **base,
            "steps": [step("a", "l1", "s1"), step("b", "l1", "s1"), step("c", "l1", "s1")],
            "flows": [flow("1", "a", "c"), flow("2", "a", "b"), flow("3", "c", "a", "back")],
        },
        "a very long connection text wraps to three lines and ends with an ellipsis": {
            **base, "steps": [step("a", "l1", "s1"), step("b", "l2", "s2")],
            "flows": [flow("1", "a", "b", "Declined because the card issuer could not confirm the balance within the agreed time")],
        },
        "two parallel connections with words": {
            **base,
            "steps": [step("a", "l1", "s1"), step("b", "l2", "s1"), step("c", "l1", "s2"), step("d", "l2", "s2")],
            "flows": [flow("1", "a", "c", "approved"), flow("2", "b", "d", "declined by the reviewer")],
        },
    }
    found: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for name, content in contents.items():
        for routing in ("merge", "separate"):
            found.append((f"{name}, {routing}", {**content, "connection_routing": routing}, {}))
    return found


def _implicit_cases() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Each name with the content and markers of a case where a step has no lane or no stage in effect."""
    lanes = [{"id": "l1", "name": "Customer", "area_id": None}, {"id": "l2", "name": "Staff", "area_id": None}]
    stages = [{"id": "s1", "name": "One"}, {"id": "s2", "name": "Two"}]

    def step(step_id: str, lane: str | None, stage: str | None, children: int = 0) -> dict[str, Any]:
        return {"id": step_id, "name": step_id.upper(), "lane_id": lane, "stage_id": stage, "children": children}

    def flow(flow_id: str, source: str, target: str, label: str = "") -> dict[str, Any]:
        return {"id": flow_id, "source_step_id": source, "target_step_id": target, "flow_kind": "sequence", "label": label}

    base: dict[str, Any] = {"areas": [], "flows": [flow("1", "a", "b"), flow("2", "b", "c", "then")]}
    contents: dict[str, dict[str, Any]] = {
        "implicit: lanes and no stages": {
            **base, "lanes": lanes, "stages": [], "steps": [step("a", "l1", None), step("b", "l2", None), step("c", "l1", None)],
        },
        "implicit: stages and no lanes": {
            **base, "lanes": [], "stages": stages, "steps": [step("a", None, "s1"), step("b", None, "s2"), step("c", None, "s1", 2)],
        },
        "implicit: neither lanes nor stages": {
            **base, "lanes": [], "stages": [], "steps": [step("a", None, None), step("b", None, None), step("c", None, None)],
        },
        "implicit: a lane with no stage and a stage with no lane": {
            **base, "lanes": lanes, "stages": stages, "steps": [step("a", "l1", "s1"), step("b", "l2", None), step("c", None, "s2")],
        },
        "implicit: every step has a real lane and stage": {
            **base, "lanes": lanes, "stages": stages, "steps": [step("a", "l1", "s1"), step("b", "l2", "s1"), step("c", "l1", "s2")],
        },
        "implicit: a real stage added later leaves the unplaced steps in the implicit column": {
            **base, "lanes": lanes, "stages": stages[:1], "steps": [step("a", "l1", "s1"), step("b", "l1", None), step("c", "l2", None)],
        },
        "implicit: an area with a line, and a lane with a line left at the bottom": {
            "areas": [{"id": "a1", "name": "Front", "line_above": True, "line_label": "Line of visibility"}],
            "lanes": [{"id": "l1", "name": "Front lane", "area_id": "a1"}], "stages": stages[:1],
            "steps": [step("a", "l1", "s1"), step("b", None, "s1")], "flows": [flow("1", "a", "b")],
        },
    }
    return [(name, content, {}) for name, content in contents.items()]


def _write(path: Path, cases: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps({"cases": cases}, indent=1) + "\n")


def main() -> None:
    """Recomputes every layout in both case files and adds the missing cases."""
    bpmn = json.loads(_BPMN.read_text())["cases"]
    known = {case["name"] for case in bpmn}
    bpmn += [{"name": name, "content": content, "layout": None} for name, content in _bpmn_cases() if name not in known]
    for case in bpmn:
        case["layout"] = layout_bpmn.layout(case["content"])
    _write(_BPMN, bpmn)
    blueprint = json.loads(_BLUEPRINT.read_text())["cases"]
    known = {case["name"] for case in blueprint}
    blueprint += [
        {"name": name, "content": content, "markers": markers, "layout": None}
        for name, content, markers in [*_blueprint_cases(), *_implicit_cases()] if name not in known
    ]
    for case in blueprint:
        case["layout"] = blueprint_layout(case["content"], case["markers"])
    _write(_BLUEPRINT, blueprint)


if __name__ == "__main__":
    main()
