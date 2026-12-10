"""
Module: modules.workflow_capture.connection_separation

Keeps the connections of a drawing apart where they meet a shape and where they run side by side.

Responsibilities:
- `separate`: takes the routed path of every connection of one drawing and returns paths in which connections that arrive
  at or leave from one side of a shape have their own points on it, and no two connections run along each other.
- `line_overlaps`: lists the pairs of connections that still share a stretch of line, for a test or a check.

Design decisions:
- Two routings, the workflow's `connection_routing` setting. `merge` lets the connections that leave one side of a shape
  share a point and a stretch of line, and likewise those that arrive on one side; `separate` gives each connection its
  own point. In both, a side that carries departures and arrivals keeps them apart (departures on one half, arrivals on the
  other, by the right-hand rule of travel so that the two ends of a connection between facing sides line up), which also
  keeps two connections between one pair of shapes in opposite directions on separate lines.
- Points on a side are spread evenly about its middle, `SLOT` apart at most and closer on a short side. On a diamond or a
  circle the end is drawn on the outline, so it is pulled in by what the outline leaves out.
- A connection with a point of its own keeps the route it had: its first and last stretch move to the point. A straight
  connection whose two points differ turns by a 45 degree angle between them, and so does a jog of at most `JOG` made by a
  move, leaving at least `MARGIN` of straight line before the arrow head; a longer jog, or one with no room, stays at right
  angles.
- A connection back along the pair of shapes of an earlier one is turned onto the other axis (leaving and arriving on the
  sides the earlier connection does not use) where the shapes are clear of each other by `GAP` along that axis and no other
  shape is in the way, so the two
  meet each shape on different sides. Where they are not, both share sides and are kept apart by their points.
- Where connections share a side they are ordered by where their other end lies along it (so they do not cross), then
  departures before arrivals by the right-hand rule, then by drawing order.
- The middle stretch of a connection with three stretches moves along `TRACK` steps until it shares no stretch with a
  connection placed before it (a back connection moves further out only), so the tracks in one corridor are parallel.
  Connections that share a source or a target may share a stretch under `merge`.
- Every coordinate is a whole number, and every choice is a function of the input order, so the browser
  (`connectionSeparation.ts`) and this module give the same paths; `connectionSeparationCases.json` holds the cases both
  are tested against.
- A shared stretch that cannot be avoided (a side too short for its connections, a corridor with no free track) is left and
  is listed by `line_overlaps`; nothing is raised.

Dependencies: none.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

Point = tuple[int, int]
Box = tuple[int, int, int, int]

ROUTINGS = ("merge", "separate")
#: The most space between two points on one side, a track and the next, and the largest jog drawn at an angle.
SLOT = 12
TRACK = 6
JOG = 24
#: The least a stretch next to a moved track keeps, and the most tracks tried.
MARGIN = 4
TRACKS = 8
#: The clear distance between two shapes a connection turned onto other sides needs to run between them.
GAP = 20

_NORMAL = {"right": (1, 0), "left": (-1, 0), "bottom": (0, 1), "top": (0, -1)}
_FACE = {normal: face for face, normal in _NORMAL.items()}
#: The side of a face (the sign along it) on which the connections that leave it travel on their right hand.
_DEPARTURE_SIDE = {"right": 1, "left": -1, "bottom": -1, "top": 1}


@dataclass(frozen=True)
class Connection:
    """One connection of a drawing: its routed path and the two shapes it joins.

    `source` and `target` name the shapes (two connections that share one may share a stretch under `merge`);
    `origin_key` and `destination_key` name what each end is on (a failure path starts on its own boundary event); `origin`
    and `destination` are those shapes' boxes `(x, y, width, height)` and the outlines are `rect`, `diamond` or `circle`.
    `fixed` marks a connection that is left as routed.
    """

    id: str
    source: str
    target: str
    points: Sequence[Point]
    origin: Box
    destination: Box
    origin_key: str
    destination_key: str
    origin_outline: str = "rect"
    destination_outline: str = "rect"
    fixed: bool = False


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def _direction(a: Point, b: Point) -> Point | None:
    """The unit step from `a` to `b` when they differ along exactly one axis, else `None`."""
    dx, dy = _sign(b[0] - a[0]), _sign(b[1] - a[1])
    return (dx, dy) if (dx == 0) != (dy == 0) else None


def _along(direction: Point) -> Point:
    """The positive unit step across a direction: the way a point on a side is offset."""
    return abs(direction[1]), abs(direction[0])


def _add(point: Point, step: Point, amount: int) -> Point:
    return point[0] + step[0] * amount, point[1] + step[1] * amount


def _whole(value: float) -> int:
    """A coordinate rounded half up."""
    return math.floor(value + 0.5)


def _offsets(count: int, length: int) -> list[int]:
    """The offsets from the middle of a side of `length` for `count` points spread evenly about it."""
    if count < 2:
        return [0] * count
    spacing = min(SLOT, (length // (count + 1)) // 2 * 2)
    return [(2 * number - (count - 1)) * (spacing // 2) for number in range(count)]


def _inset(outline: str, box: Box, face: str, offset: int) -> int:
    """How far inside its box the outline of a shape is at `offset` along `face`."""
    if outline == "rect" or offset == 0:
        return 0
    across = box[2] if face in ("left", "right") else box[3]
    along = box[3] if face in ("left", "right") else box[2]
    reach, side = across / 2, along / 2
    if abs(offset) >= side:
        return _whole(reach)
    if outline == "diamond":
        return _whole(reach * abs(offset) / side)
    ratio = reach / side
    return _whole(reach - math.sqrt(max(0.0, reach * reach - offset * offset * ratio * ratio)))


def _ends(connections: Sequence[Connection]) -> dict[tuple[str, str], list[tuple[int, str]]]:
    """The ends on each side of each shape, `{(shape, face): [(connection number, "dep" or "arr")]}`, in connection order."""
    found: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for number, c in enumerate(connections):
        if c.fixed or len(c.points) < 2 or c.origin_key == c.destination_key:
            continue
        first, last = _direction(c.points[0], c.points[1]), _direction(c.points[-2], c.points[-1])
        if first is None or last is None:
            continue
        found.setdefault((c.origin_key, _FACE[first]), []).append((number, "dep"))
        found.setdefault((c.destination_key, _FACE[(-last[0], -last[1])]), []).append((number, "arr"))
    return found


def _slot_offsets(connections: Sequence[Connection], merging: bool) -> dict[tuple[int, str], int]:
    """The offset along its side of each end that has its own point, `{(connection number, role): offset}`."""
    chosen: dict[tuple[int, str], int] = {}
    for (_, face), members in _ends(connections).items():
        def side(role: str, face: str = face) -> int:
            return _DEPARTURE_SIDE[face] if role == "dep" else -_DEPARTURE_SIDE[face]

        def order(member: tuple[int, str], face: str = face) -> tuple[int, int, int]:
            number, role = member
            c = connections[number]
            other = c.destination if role == "dep" else c.origin
            where = 2 * other[1] + other[3] if face in ("left", "right") else 2 * other[0] + other[2]
            return where, side(role), number

        ranked = sorted(members, key=order)
        groups: list[list[tuple[int, str]]] = []
        if merging:
            for role in dict.fromkeys(m[1] for m in ranked):
                groups.append([m for m in ranked if m[1] == role])
        else:
            groups = [[m] for m in ranked]
        first = connections[members[0][0]]
        box = first.origin if members[0][1] == "dep" else first.destination
        offsets = _offsets(len(groups), box[3] if face in ("left", "right") else box[2])
        for group, offset in zip(groups, offsets, strict=True):
            for member in group:
                chosen[member] = offset
    return chosen


def _moved(c: Connection, start: int, end: int) -> list[Point]:
    """The path of `c` with its first end moved `start` and its last end moved `end` along their sides."""
    points = list(c.points)
    first, last = _direction(points[0], points[1]), _direction(points[-2], points[-1])
    if first is None or last is None:
        return points
    across_start, across_end = _along(first), _along(last)
    face_start, face_end = _FACE[first], _FACE[(-last[0], -last[1])]
    pull_start = _inset(c.origin_outline, c.origin, face_start, start)
    pull_end = _inset(c.destination_outline, c.destination, face_end, end)
    if len(points) == 2:
        a = _add(_add(points[0], across_start, start), first, -pull_start)
        b = _add(_add(points[1], across_end, end), last, pull_end)
        if start == end:
            return [a, b]
        length = (b[0] - a[0]) * first[0] + (b[1] - a[1]) * first[1]
        jog = end - start
        if length - abs(jog) >= 2 * MARGIN:
            before = _add(a, first, (length - abs(jog)) // 2)
            return [a, before, _add(_add(before, first, abs(jog)), across_start, jog), b]
        middle = _add(a, first, length // 2)
        return [a, middle, _add(middle, across_start, jog), b]
    points[0] = _add(_add(points[0], across_start, start), first, -pull_start)
    points[1] = _add(points[1], across_start, start)
    points[-1] = _add(_add(points[-1], across_end, end), last, pull_end)
    points[-2] = _add(points[-2], across_end, end)
    return points


def _segments(points: Sequence[Point]) -> list[tuple[Point, Point]]:
    """The straight stretches of a path that run along an axis."""
    return [(a, b) for a, b in zip(points, points[1:], strict=False) if a != b and (a[0] == b[0] or a[1] == b[1])]


def _shares(a: tuple[Point, Point], b: tuple[Point, Point]) -> bool:
    """Whether two stretches lie on one line and cover some of the same length."""
    if a[0][0] == a[1][0] and b[0][0] == b[1][0] and a[0][0] == b[0][0]:
        return min(max(a[0][1], a[1][1]), max(b[0][1], b[1][1])) > max(min(a[0][1], a[1][1]), min(b[0][1], b[1][1]))
    if a[0][1] == a[1][1] and b[0][1] == b[1][1] and a[0][1] == b[0][1]:
        return min(max(a[0][0], a[1][0]), max(b[0][0], b[1][0])) > max(min(a[0][0], a[1][0]), min(b[0][0], b[1][0]))
    return False


def _excused(a: Connection, b: Connection, merging: bool) -> bool:
    """Whether two connections may share a stretch: under `merge`, when they leave or reach one shape together."""
    return merging and (a.source == b.source or a.target == b.target)


def _has_track(points: Sequence[Point]) -> bool:
    """Whether a path has three stretches at right angles, the first and last along one axis (a middle stretch to move)."""
    if len(points) != 4:
        return False
    out, back = _direction(points[0], points[1]), _direction(points[2], points[3])
    return out is not None and back is not None and _direction(points[1], points[2]) is not None and back in (
        out, (-out[0], -out[1]))


def _shifted_track(points: Sequence[Point], amount: int) -> list[Point]:
    out = _direction(points[0], points[1])
    assert out is not None
    return [points[0], _add(points[1], out, amount), _add(points[2], out, amount), points[3]]


def _tracks(
    connections: Sequence[Connection], paths: list[list[Point]], merging: bool,
) -> None:
    """Moves the middle stretch of each connection that has one until it shares no stretch with one placed before it."""
    movable = [number for number, path in enumerate(paths) if not connections[number].fixed and _has_track(path)]
    waiting = set(movable)
    placed = {number for number in range(len(paths)) if number not in waiting}
    for number in movable:
        path = paths[number]
        out = _direction(path[0], path[1])
        back = _direction(path[2], path[3])
        assert out is not None and back is not None
        first = abs(path[1][0] - path[0][0]) + abs(path[1][1] - path[0][1])
        last = abs(path[3][0] - path[2][0]) + abs(path[3][1] - path[2][1])
        tries = [0]
        for step in range(1, TRACKS + 1):
            tries.append(step * TRACK)
            if back == out:
                tries.append(-step * TRACK)
        for amount in tries:
            if back == out and (first + amount < MARGIN or last - amount < MARGIN):
                continue
            candidate = _shifted_track(path, amount)
            if not any(
                _shares(mine, theirs) and not _excused(connections[number], connections[other], merging)
                for other in placed for mine in _segments(candidate) for theirs in _segments(paths[other])
            ):
                paths[number] = candidate
                break
        placed.add(number)


def _angled(path: list[Point]) -> list[Point]:
    """A three-stretch path whose middle stretch is a short jog, with the jog drawn at 45 degrees where the stretches
    either side are long enough."""
    if len(path) != 4:
        return path
    out, back = _direction(path[0], path[1]), _direction(path[2], path[3])
    jog = abs(path[2][0] - path[1][0]) + abs(path[2][1] - path[1][1])
    if out is None or back != out or _direction(path[1], path[2]) is None or jog > JOG:
        return path
    before = abs(path[1][0] - path[0][0]) + abs(path[1][1] - path[0][1])
    after = abs(path[3][0] - path[2][0]) + abs(path[3][1] - path[2][1])
    if before < jog // 2 or after < jog - jog // 2 + MARGIN:
        return path
    return [path[0], _add(path[1], out, -(jog // 2)), _add(path[2], out, jog - jog // 2), path[3]]


def _tidy(points: Sequence[Point]) -> list[Point]:
    """A path without repeated points or points in the middle of a straight run."""
    found: list[Point] = []
    for point in points:
        if not found or found[-1] != point:
            found.append(point)
    kept = [found[0]] if found else []
    for index in range(1, len(found) - 1):
        before, here, after = kept[-1], found[index], found[index + 1]
        step_in, step_out = _direction(before, here), _direction(here, after)
        if step_in is None or step_in != step_out:
            kept.append(here)
    return kept + found[-1:] if len(found) > 1 else found


def _faces(c: Connection) -> tuple[str, str] | None:
    """The side a connection leaves its origin from and the side it arrives on, or `None` where either is not along an axis."""
    if c.fixed or len(c.points) < 2 or c.origin_key == c.destination_key:
        return None
    first, last = _direction(c.points[0], c.points[1]), _direction(c.points[-2], c.points[-1])
    if first is None or last is None:
        return None
    return _FACE[first], _FACE[(-last[0], -last[1])]


def _turned_path(c: Connection, earlier: tuple[str, str]) -> list[Point] | None:
    """The path of `c` on the axis the earlier connection between the same shapes does not use, or `None` without room.

    Both shapes are met at the middle of a side; the path is straight where the middles line up and a Z otherwise.
    """
    horizontal = earlier[0] in ("left", "right")
    a, b = c.origin, c.destination
    if horizontal:
        # Along the vertical axis: leave the origin's top or bottom, arrive on the destination's facing side.
        if b[1] + b[3] + GAP <= a[1]:
            y0, y1 = a[1], b[1] + b[3]
        elif a[1] + a[3] + GAP <= b[1]:
            y0, y1 = a[1] + a[3], b[1]
        else:
            return None
        x0, x1 = a[0] + a[2] // 2, b[0] + b[2] // 2
        if x0 == x1:
            return [(x0, y0), (x1, y1)]
        middle = (y0 + y1) // 2
        return [(x0, y0), (x0, middle), (x1, middle), (x1, y1)]
    if b[0] + b[2] + GAP <= a[0]:
        x0, x1 = a[0], b[0] + b[2]
    elif a[0] + a[2] + GAP <= b[0]:
        x0, x1 = a[0] + a[2], b[0]
    else:
        return None
    y0, y1 = a[1] + a[3] // 2, b[1] + b[3] // 2
    if y0 == y1:
        return [(x0, y0), (x1, y1)]
    middle = (x0 + x1) // 2
    return [(x0, y0), (middle, y0), (middle, y1), (x1, y1)]


def _crosses(path: Sequence[Point], box: Box) -> bool:
    """Whether an axis-aligned path passes through the inside of a box."""
    left, top, right, bottom = box[0], box[1], box[0] + box[2], box[1] + box[3]
    for (x0, y0), (x1, y1) in zip(path, path[1:], strict=False):
        if min(x0, x1) < right and max(x0, x1) > left and min(y0, y1) < bottom and max(y0, y1) > top:
            return True
    return False


def _turn_back_connections(connections: Sequence[Connection]) -> list[Connection]:
    """The connections with each one that returns along an earlier connection's two sides turned onto the other axis."""
    turned = list(connections)
    shapes = {key: box for c in connections for key, box in ((c.origin_key, c.origin), (c.destination_key, c.destination))}
    for number, c in enumerate(connections):
        mine = _faces(c)
        if mine is None:
            continue
        for other in connections[:number]:
            theirs = _faces(other)
            if theirs is None or (other.origin_key, other.destination_key) != (c.destination_key, c.origin_key):
                continue
            # `c` leaves the side `other` arrives on, or arrives on the side `other` leaves.
            if mine[0] != theirs[1] and mine[1] != theirs[0]:
                break
            path = _turned_path(c, theirs)
            clear = path is not None and not any(
                _crosses(path, box) for key, box in shapes.items() if key not in (c.origin_key, c.destination_key)
            )
            if path is not None and clear and _faces(replace(c, points=path)) is not None:
                turned[number] = replace(c, points=path)
            break
    return turned


def separate(connections: Sequence[Connection], routing: str = "merge") -> dict[str, list[Point]]:
    """The paths of a drawing's connections with each given its own place on a shape and its own track.

    Args:
        connections: The connections in drawing order, each with the path the router gave it.
        routing: `merge` or `separate` (see the module notes).

    Returns:
        `{connection id: path}` for every connection; a connection left as routed has its path unchanged.
    """
    merging = routing != "separate"
    connections = _turn_back_connections(connections)
    slots = _slot_offsets(connections, merging)
    paths: list[list[Point]] = []
    moved: set[int] = set()
    for number, c in enumerate(connections):
        start, end = slots.get((number, "dep"), 0), slots.get((number, "arr"), 0)
        if start or end:
            moved.add(number)
            paths.append(_moved(c, start, end))
        else:
            paths.append(list(c.points))
    _tracks(connections, paths, merging)
    return {c.id: _tidy(_angled(path) if number in moved else path) for number, (c, path) in enumerate(zip(connections, paths, strict=True))}


def line_overlaps(
    connections: Sequence[tuple[str, str, str, Sequence[Point]]], routing: str = "merge",
) -> list[str]:
    """The pairs of connections that share a stretch of line, one entry each.

    Args:
        connections: `(id, source, target, path)` for each connection, in drawing order.
        routing: `merge` or `separate`; under `merge` connections that share a source or a target are not reported.

    Returns:
        One `connection A shares a stretch of line with connection B` per pair; empty when the drawing is clean.
    """
    merging = routing != "separate"
    found: list[str] = []
    for number, (a_id, a_source, a_target, a_path) in enumerate(connections):
        for b_id, b_source, b_target, b_path in connections[number + 1:]:
            if merging and (a_source == b_source or a_target == b_target):
                continue
            if any(_shares(a, b) for a in _segments(a_path) for b in _segments(b_path)):
                found.append(f"connection {a_id} shares a stretch of line with connection {b_id}")
    return found
