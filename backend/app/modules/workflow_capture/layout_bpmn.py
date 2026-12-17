"""
Module: modules.workflow_capture.layout_bpmn

Where everything of a workflow's BPMN view is drawn: the pools and lanes, the box of each step, the error boundary events
of failure paths and the path of each connection.

Responsibilities: `layout`, a pure function of one level of the outline (the steps of one parent, with the connections
between them).

Design decisions:
- The screen and this module apply one set of rules, checked against one file of cases (`bpmnLayoutCases.json`), so a
  download, a report and the browser draw the same picture. Every number is a whole number and every tie is broken by
  outline order, so the two agree exactly.
- Steps are layered left to right in each pool by longest path from the process start over sequence and failure
  connections. A cycle is cut where a depth-first walk, started at the steps nothing leads to and taken in outline order,
  meets a step it is still inside. A note or data object takes the layer of the step it is joined to, else of the step
  before it.
- Every pool has the same width, and its layers start at the same distance from its edge, so they line up from one pool to
  the next.
- A step sits in the band of its lane; steps of one lane and layer are stacked in outline order and centred in the band. A
  step in a pool that has lanes but in none of them has a band of its own above the lanes. Pools are stacked top to bottom;
  steps in no pool come first, with no frame.
- A step with a saved position (`x`, `y`, in the coordinates of its pool, or of the page when it has none) is placed there
  and takes no part in stacking; nothing else moves because of it, and the picture grows to hold it. A step in a pool is
  kept clear of the pool's name strip and top edge, and the pools (all of one width) and the pool's last band grow to hold
  it, so a connection to it always meets a shape inside its pool.
- A failure connection leaves an error boundary event on an edge of its activity; one event per connection. An event a
  person has not moved is on the bottom edge, the events without a place spread along it. A place (`boundary`: `side`,
  `offset`) is the edge and the distance of the event's centre along it from the left (top and bottom) or the top (left and
  right), kept within the edge.
- A step's `trigger` (an event's marker) is carried to the output when it is not `none`; it takes no part in placing.
- Connections are routed with `bpmn_routing.route`; there is no obstacle avoidance. `connection_separation.separate` then
  gives each its own place on a side and its own track, as the workflow's `connection_routing` says (`merge` when omitted).

Dependencies: `bpmn_notation`, `bpmn_routing`, `connection_separation`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.workflow_capture.bpmn_notation import (
    ACTIVITIES,
    BOTTOM_MARKED,
    BOUNDARY_CLEARANCE,
    BOUNDARY_SIZE,
    EVENTS,
    GATEWAYS,
    SIGN_CLEARANCE,
    SIZES,
)
from app.modules.workflow_capture.bpmn_routing import route
from app.modules.workflow_capture.connection_separation import Connection, separate

#: The narrowest a layer is (the column a step is centred in), and the space between two layers.
COLUMN = 120
LAYER_GAP = 60
#: Space between a band's edge and its steps, and between two steps of one stack.
PAD_X = 30
PAD_Y = 30
STACK_GAP = 30
MIN_BAND = 100
#: The width of the strip that carries a pool's name and of the one that carries a lane's name.
POOL_STRIP = 30
LANE_STRIP = 30
POOL_GAP = 40
#: The strips every band reserves on its left, so the layers of different pools line up.
STRIPS = POOL_STRIP + LANE_STRIP

_NOT_IN_THE_FLOW = frozenset({"annotation", "data_object"})
_LAYERING = frozenset({"sequence", "failure"})


def _layers(steps: Sequence[Mapping[str, Any]], flows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """The layer of each step of one pool, from 0."""
    order = {step["id"]: number for number, step in enumerate(steps)}
    taking_part = [s["id"] for s in steps if s["type"] not in _NOT_IN_THE_FLOW]
    following: dict[str, list[str]] = {i: [] for i in taking_part}
    incoming = dict.fromkeys(taking_part, 0)
    seen: set[tuple[str, str]] = set()
    for flow in flows:
        source, target = flow["source"], flow["target"]
        if flow["kind"] not in _LAYERING or source not in following or target not in incoming or source == target:
            continue
        if (source, target) in seen:
            continue
        seen.add((source, target))
        following[source].append(target)
        incoming[target] += 1
    for targets in following.values():
        targets.sort(key=order.__getitem__)

    state: dict[str, int] = {}
    finished: list[str] = []
    kept: list[tuple[str, str]] = []
    roots = [i for i in taking_part if incoming[i] == 0] + [i for i in taking_part if incoming[i] != 0]
    for root in roots:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(following[root]))]
        while stack:
            node, pending = stack[-1]
            advanced = False
            for target in pending:
                if state.get(target) == 1:
                    continue
                kept.append((node, target))
                if target not in state:
                    state[target] = 1
                    stack.append((target, iter(following[target])))
                    advanced = True
                    break
            if not advanced:
                state[node] = 2
                finished.append(node)
                stack.pop()
    layer = dict.fromkeys(taking_part, 0)
    arriving: dict[str, list[str]] = {i: [] for i in taking_part}
    for source, target in kept:
        arriving[target].append(source)
    for node in reversed(finished):
        layer[node] = max((layer[source] + 1 for source in arriving[node]), default=0)

    joined: dict[str, str] = {}
    for flow in flows:
        if flow["kind"] != "association":
            continue
        for note, other in ((flow["source"], flow["target"]), (flow["target"], flow["source"])):
            if note in order and steps[order[note]]["type"] in _NOT_IN_THE_FLOW and other in layer:
                joined.setdefault(note, other)
    previous = 0
    for step in steps:
        if step["type"] in _NOT_IN_THE_FLOW:
            layer[step["id"]] = layer[joined[step["id"]]] if step["id"] in joined else previous
        else:
            previous = layer[step["id"]]
    return layer


def _outline(step_type: str) -> str:
    """The outline a type is drawn with, which decides where a connection can meet it."""
    return "diamond" if step_type in GATEWAYS else "circle" if step_type in EVENTS else "rect"


def _size(step: Mapping[str, Any]) -> tuple[int, int]:
    """A step's size: the one it is given (`width`, `height`, for a sub-process drawn open) or its type's."""
    if step.get("width") and step.get("height"):
        return step["width"], step["height"]
    return SIZES[step["type"]]


def _is_placed(step: Mapping[str, Any]) -> bool:
    """Whether a step has a saved position."""
    return step["x"] is not None and step["y"] is not None


def _placed_origin(step: Mapping[str, Any]) -> tuple[int, int]:
    """A placed step's top left corner in the coordinates of its pool: its saved position, clear of the name strip and top edge."""
    return max(POOL_STRIP, step["x"]), max(0, step["y"])


def _default_offsets(length: int, count: int, avoid_centre: bool) -> list[int]:
    """The distances along an edge of `count` events that have no place, spread evenly. On an edge that carries a marker at
    its middle (`avoid_centre`) one slot more is spread and the one nearest the middle is left empty."""
    if count == 0:
        return []
    slots = count + 1 if avoid_centre else count
    spots = [(length * (i + 1)) // (slots + 1) for i in range(slots)]
    if avoid_centre:
        spots.pop(min(range(slots), key=lambda i: (abs(spots[i] - length // 2), i)))
    return spots


def _keep_off_corners(offset: int, length: int, side: str, step_type: str) -> int:
    """An event's distance along an edge, kept clear of the corners (and of an activity's sign on its top edge)."""
    reach = BOUNDARY_SIZE[0] // 2 + BOUNDARY_CLEARANCE
    low = reach + (SIGN_CLEARANCE if side == "top" and step_type in ACTIVITIES else 0)
    if length < low + reach:
        return length // 2
    return min(max(low, offset), length - reach)


def layout(content: Mapping[str, Any]) -> dict[str, Any]:
    """Where a level of a workflow's BPMN view is drawn.

    Args:
        content: `pools` (`id`, `name`) and `lanes` (`id`, `name`, `pool_id`), each in order; `steps` (`id`, `name`, `type`,
            `pool_id`, `lane_id`, `x`, `y`) in outline order, `type` being the BPMN type each is drawn as, `x`, `y` a
            saved position or `None`, and optionally `width` and `height` for a step drawn larger than its type; `flows`
            (`id`, `source`, `target`, `kind`, `label`, and for a failure connection optionally `boundary`: `side`,
            `offset`) between those steps; optionally `connection_routing`, `merge` or `separate`, `boundary_position`,
            `on_edge` or `outside`, and `boundary_symbol`.

    Returns:
        `width`, `height`, `pools` and `lanes` (`id`, `name`, `x`, `y`, `width`, `height`), `steps` (`id`, `name`, `type`,
        `x`, `y`, `width`, `height`), `boundaries` (`flow_id`, `step_id`, `side`, `symbol`, `x`, `y`, `width`, `height`) and `flows` (`id`,
        `kind`, `source`, `target`, `label`, `points`).
    """
    pools: Sequence[Mapping[str, Any]] = content["pools"]
    lanes: Sequence[Mapping[str, Any]] = content["lanes"]
    steps: Sequence[Mapping[str, Any]] = content["steps"]
    flows: Sequence[Mapping[str, Any]] = content["flows"]
    pool_ids = {p["id"] for p in pools}
    lane_pool = {lane["id"]: lane["pool_id"] if lane["pool_id"] in pool_ids else None for lane in lanes}

    keys: list[str | None] = [None, *[p["id"] for p in pools]]
    by_pool: dict[str | None, list[Mapping[str, Any]]] = {key: [] for key in keys}
    for step in steps:
        by_pool[step["pool_id"] if step["pool_id"] in pool_ids else None].append(step)

    layers: dict[str, int] = {}
    for key in keys:
        group = by_pool[key]
        ids = {s["id"] for s in group}
        layers.update(_layers(group, [f for f in flows if f["source"] in ids or f["target"] in ids]))

    def rows_of(key: str | None) -> list[dict[str, Any]]:
        """The bands of a pool: `{lane, steps}` with `lane` `None` for the band of steps in no lane."""
        own = [lane for lane in lanes if lane_pool[lane["id"]] == key]
        own_ids = {lane["id"] for lane in own}
        loose = [s for s in by_pool[key] if s["lane_id"] not in own_ids]
        found: list[dict[str, Any]] = []
        if not own:
            return [{"lane": None, "steps": by_pool[key]}]
        if loose:
            found.append({"lane": None, "steps": loose})
        for lane in own:
            found.append({"lane": lane, "steps": [s for s in by_pool[key] if s["lane_id"] == lane["id"]]})
        return found

    def stacks(row: Mapping[str, Any]) -> dict[int, list[Mapping[str, Any]]]:
        found: dict[int, list[Mapping[str, Any]]] = {}
        for step in row["steps"]:
            if step["x"] is None or step["y"] is None:
                found.setdefault(layers[step["id"]], []).append(step)
        return found

    def stack_height(stack: Sequence[Mapping[str, Any]]) -> int:
        return sum(_size(s)[1] for s in stack) + STACK_GAP * (len(stack) - 1)

    def layer_count(key: str | None) -> int:
        placed = [layers[s["id"]] for s in by_pool[key] if s["x"] is None or s["y"] is None]
        return max(placed, default=-1) + 1

    widest = max((layer_count(key) for key in keys), default=0)
    # A layer is as wide as its widest step in any pool, and never narrower than a column, so a large step pushes the layers
    # after it along.
    column = [COLUMN] * max(1, widest)
    for step in steps:
        if step["x"] is None or step["y"] is None:
            column[layers[step["id"]]] = max(column[layers[step["id"]]], _size(step)[0])
    start = [sum(column[:number]) + LAYER_GAP * number for number in range(len(column))]
    content_width = start[-1] + column[-1]

    out_pools: list[dict[str, Any]] = []
    out_lanes: list[dict[str, Any]] = []
    boxes: dict[str, tuple[int, int, int, int]] = {}
    out_steps: list[dict[str, Any]] = []
    top = 0
    width = max(
        [STRIPS + 2 * PAD_X + content_width]
        + [_placed_origin(s)[0] + _size(s)[0] + PAD_X for key in keys if key is not None for s in by_pool[key] if _is_placed(s)],
    )
    for key in keys:
        group = by_pool[key]
        rows = rows_of(key)
        if key is None and not group and not any(lane_pool[lane["id"]] is None for lane in lanes):
            continue
        left = STRIPS + PAD_X
        heights = []
        for row in rows:
            tallest = max((stack_height(s) for s in stacks(row).values()), default=0)
            heights.append(max(MIN_BAND, 2 * PAD_Y + tallest))
        if key is not None:
            reach = max((_placed_origin(s)[1] + _size(s)[1] + PAD_Y for s in group if _is_placed(s)), default=0)
            heights[-1] += max(0, reach - sum(heights))
        height = sum(heights)
        if key is not None:
            name = next(p["name"] for p in pools if p["id"] == key)
            out_pools.append({"id": key, "name": name, "x": 0, "y": top, "width": width, "height": height})
        band_top = top
        for row, band in zip(rows, heights, strict=True):
            lane = row["lane"]
            if lane is not None:
                x = POOL_STRIP if key is not None else 0
                out_lanes.append({
                    "id": lane["id"], "name": lane["name"], "x": x, "y": band_top, "width": width - x, "height": band,
                })
            for layer, stack in sorted(stacks(row).items()):
                y = band_top + (band - stack_height(stack)) // 2
                for step in stack:
                    w, h = _size(step)
                    boxes[step["id"]] = (left + start[layer] + (column[layer] - w) // 2, y, w, h)
                    y += h + STACK_GAP
            band_top += band
        for step in group:
            if _is_placed(step):
                w, h = _size(step)
                x, y = _placed_origin(step) if key is not None else (step["x"], step["y"])
                boxes[step["id"]] = (x, top + y, w, h)
        top += height + POOL_GAP

    for step in steps:
        x, y, w, h = boxes[step["id"]]
        placed = {"id": step["id"], "name": step["name"], "type": step["type"], "x": x, "y": y, "width": w, "height": h}
        if step.get("trigger", "none") != "none":
            placed["trigger"] = step["trigger"]
        out_steps.append(placed)

    failing: dict[str, list[Mapping[str, Any]]] = {}
    for flow in flows:
        if flow["kind"] == "failure" and flow["source"] in boxes and flow["target"] in boxes:
            failing.setdefault(flow["source"], []).append(flow)
    types_of = {s["id"]: s["type"] for s in steps}
    outside = content.get("boundary_position", "on_edge") == "outside"
    symbol = content.get("boundary_symbol", "cross")
    boundary_boxes: dict[str, tuple[int, int, int, int]] = {}
    boundary_sides: dict[str, str] = {}
    out_boundaries: list[dict[str, Any]] = []
    for source, handled in failing.items():
        x, y, w, h = boxes[source]
        bw, bh = BOUNDARY_SIZE
        spread = [f for f in handled if not f.get("boundary")]
        spots = _default_offsets(w, len(spread), types_of[source] in BOTTOM_MARKED)
        for flow in handled:
            place = flow.get("boundary")
            if place:
                side = place["side"]
                offset = place["offset"]
            else:
                side, offset = "bottom", spots[spread.index(flow)]
            offset = _keep_off_corners(offset, h if side in ("left", "right") else w, side, types_of[source])
            cx = x + offset if side in ("top", "bottom") else x if side == "left" else x + w
            cy = y + offset if side in ("left", "right") else y if side == "top" else y + h
            if outside:
                cx += {"left": -(bw // 2), "right": bw // 2}.get(side, 0)
                cy += {"top": -(bh // 2), "bottom": bh // 2}.get(side, 0)
            box = (cx - bw // 2, cy - bh // 2, bw, bh)
            boundary_boxes[flow["id"]] = box
            boundary_sides[flow["id"]] = side
            out_boundaries.append({
                "flow_id": flow["id"], "step_id": source, "side": side, "symbol": symbol, "x": box[0], "y": box[1], "width": bw, "height": bh,
            })

    types = {s["id"]: s["type"] for s in steps}
    routed: list[Connection] = []
    for flow in flows:
        source, target = flow["source"], flow["target"]
        if source not in boxes or target not in boxes:
            continue
        origin = boundary_boxes.get(flow["id"], boxes[source])
        points = route(
            origin, boxes[target], "sequence" if flow["kind"] == "failure" else flow["kind"],
            source_gateway=types[source] in GATEWAYS, target_gateway=types[target] in GATEWAYS,
            source_boundary=flow["id"] in boundary_boxes, boundary_side=boundary_sides.get(flow["id"], "bottom"),
        )
        routed.append(Connection(
            flow["id"], source, target, points, origin, boxes[target],
            f"boundary:{flow['id']}" if flow["id"] in boundary_boxes else source, target,
            "circle" if flow["id"] in boundary_boxes else _outline(types[source]), _outline(types[target]),
            fixed=flow["kind"] == "association",
        ))
    separated = separate(routed, content.get("connection_routing", "merge"))
    labels = {flow["id"]: flow for flow in flows}
    out_flows: list[dict[str, Any]] = [{
        "id": c.id, "kind": labels[c.id]["kind"], "source": c.source, "target": c.target, "label": labels[c.id]["label"],
        "points": [list(point) for point in separated[c.id]],
    } for c in routed]

    extent_x = max([p["x"] + p["width"] for p in out_pools] + [b[0] + b[2] for b in boxes.values()], default=0)
    extent_y = max([p["y"] + p["height"] for p in out_pools] + [b[1] + b[3] for b in boxes.values()], default=0)
    return {
        "width": extent_x, "height": extent_y, "pools": out_pools, "lanes": out_lanes, "steps": out_steps,
        "boundaries": out_boundaries, "flows": out_flows,
    }
