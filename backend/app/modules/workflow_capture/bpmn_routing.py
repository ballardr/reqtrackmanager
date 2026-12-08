"""
Module: modules.workflow_capture.bpmn_routing

The path of a connection between two shapes of a BPMN drawing, as the list of its waypoints.

Responsibilities:
- `route`: right-angled paths for sequence and message flows, a straight line for an association.

Design decisions:
- A sequence flow leaves and arrives on the left and right where the target is ahead, above and below where it is in
  another row, and runs beneath both shapes where it goes back. A gateway turns at its point.
- A flow from a boundary event leaves from the event's foot, so it does not cross the activity the event sits on.
- A message flow runs top to bottom, since pools are stacked; at a pool's end it meets the pool in line with the other end.
- Coordinates are whole numbers, rounded half up as the browser rounds them.
- No obstacle avoidance: a person adjusts a path that crosses a shape.

The browser routes the same way (`frontend/src/modules/workflow_capture/bpmnRouting.ts`); `bpmnDrawingCases.json` there
holds the cases both are tested against.
"""

from __future__ import annotations

import math

Box = tuple[float, float, float, float]
Point = tuple[int, int]

#: The clear distance ahead a target needs for a sequence flow to run straight on to it.
_GAP = 20
#: How far below both shapes a connection that goes back runs.
_UNDER = 30


def whole(value: float) -> int:
    """A coordinate rounded half up."""
    return math.floor(value + 0.5)


def _points(*pairs: tuple[float, float]) -> list[Point]:
    """Rounded points without immediate repeats."""
    found: list[Point] = []
    for x, y in pairs:
        point = (whole(x), whole(y))
        if not found or found[-1] != point:
            found.append(point)
    return found


def facing_points(a: Box, b: Box) -> list[Point]:
    """A straight line between the middles of the sides that face each other."""
    ax, ay, bx, by = a[0] + a[2] / 2, a[1] + a[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    if abs(bx - ax) >= abs(by - ay):
        right = bx >= ax
        return _points((a[0] + a[2] if right else a[0], ay), (b[0] if right else b[0] + b[2], by))
    down = by >= ay
    return _points((ax, a[1] + a[3] if down else a[1]), (bx, b[1] if down else b[1] + b[3]))


def route(
    a: Box, b: Box, kind: str, *, source_gateway: bool = False, target_gateway: bool = False,
    source_pool: bool = False, target_pool: bool = False, source_boundary: bool = False,
) -> list[Point]:
    """The waypoints of a connection from the shape `a` to the shape `b`, each `(x, y, width, height)`."""
    if kind == "association":
        return facing_points(a, b)
    ax, ay, bx, by = a[0] + a[2] / 2, a[1] + a[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    a_right, a_bottom, b_bottom = a[0] + a[2], a[1] + a[3], b[1] + b[3]
    if a == b:
        return _points((a_right, ay), (a_right + _GAP, ay), (a_right + _GAP, a[1] - _GAP), (ax, a[1] - _GAP), (ax, a[1]))
    if kind == "message":
        x1 = bx if source_pool else ax
        x2 = ax if target_pool else bx
        if b[1] >= a_bottom:
            middle = (a_bottom + b[1]) / 2
            return _points((x1, a_bottom), (x1, middle), (x2, middle), (x2, b[1])) if whole(x1) != whole(x2) else _points(
                (x1, a_bottom), (x2, b[1]))
        if a[1] >= b_bottom:
            middle = (a[1] + b_bottom) / 2
            return _points((x1, a[1]), (x1, middle), (x2, middle), (x2, b_bottom)) if whole(x1) != whole(x2) else _points(
                (x1, a[1]), (x2, b_bottom))
        return facing_points(a, b)
    if source_boundary:
        if b[1] >= a_bottom + _GAP:
            if b[0] >= ax + _GAP:
                return _points((ax, a_bottom), (ax, by), (b[0], by))
            if ax - _GAP >= b[0] + b[2]:
                return _points((ax, a_bottom), (ax, by), (b[0] + b[2], by))
            middle = (a_bottom + b[1]) / 2
            return _points((ax, a_bottom), (ax, middle), (bx, middle), (bx, b[1]))
        under = max(a_bottom, b_bottom) + _UNDER
        return _points((ax, a_bottom), (ax, under), (bx, under), (bx, b_bottom))
    if b[0] >= a_right + _GAP:
        if whole(ay) == whole(by):
            return _points((a_right, ay), (b[0], by))
        if source_gateway:
            return _points((ax, a_bottom if by > ay else a[1]), (ax, by), (b[0], by))
        if target_gateway:
            return _points((a_right, ay), (bx, ay), (bx, b[1] if by > ay else b_bottom))
        middle = (a_right + b[0]) / 2
        return _points((a_right, ay), (middle, ay), (middle, by), (b[0], by))
    if b[1] >= a_bottom + _GAP or a[1] >= b_bottom + _GAP:
        down = b[1] > a[1]
        start, end = (a_bottom, b[1]) if down else (a[1], b_bottom)
        if whole(ax) == whole(bx):
            return _points((ax, start), (bx, end))
        middle = (start + end) / 2
        return _points((ax, start), (ax, middle), (bx, middle), (bx, end))
    under = max(a_bottom, b_bottom) + _UNDER
    return _points((ax, a_bottom), (ax, under), (bx, under), (bx, b_bottom))
