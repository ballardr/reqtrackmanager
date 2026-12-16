"""
Module: modules.workflow_capture.blueprint_layout

Where everything of a service blueprint is drawn: the grid of lanes and stages, the three lines, the box of each step and
the path of each connection.

Responsibilities: `layout`, a pure function of the workflow's lanes, areas, stages and top-level steps, the connections
between those steps and the words that mark them.

Design decisions:
- The screen (`frontend/src/modules/workflow_capture/blueprintLayout.ts`) and this module apply one set of rules, checked
  against one file of cases (`blueprintDrawingCases.json`), so a download shows what the screen shows. Every number is a
  whole number, so the two agree exactly.
- A column has a fixed width and text is wrapped to it, so long text makes a row taller and never a grid wider. A word
  longer than a line is split, and text that does not fit ends with an ellipsis.
- Rows are the lanes grouped by area, in the order of the workflow's areas; a lane with no area comes after the last area.
  An area with a line above it draws the line (with the area's own words) above its first lane, or above the first lane of
  a later area when it has none; a line no lane follows is drawn at the bottom.
- A connection between neighbouring steps of one stage runs straight, unless it has words; one that would cross another
  step of that stage, or that has words, runs beside the column instead, in the free corridor between two columns of steps.
- Words on a connection and the names of the lines are text the layout places, so no text meets another text, a step or a
  line. The words of a connection wrap to `LABEL_CHARS` characters and `LABEL_LINES` lines, the last ending with an
  ellipsis (`label_full` keeps the whole text for a tooltip). A corridor grows to the width of those lines (`room`).
  `_choose` takes the best place beside the connection, the words with the fewest free places first: every free place
  along each side of each straight stretch is scored by its clearance to everything else drawn (a place nearer another
  connection, step or text than `NEAR` loses to any place with more room, so words never read as belonging to a
  neighbouring line), then by the stretch (the middle one first) and by closeness to the middle of it; equal places are
  told apart by side (left of an upward line, right of a downward one), so the same diagram always draws the same.
  `_Taken` indexes what is drawn by cell, so a place is checked against its neighbours only. `overlaps` reports any text
  that still meets something or is nearer another connection than its own. Width of a text is estimated (`text_width`),
  the same in the browser, so both agree to the pixel.
- Each connection is then given its own place on a side of its steps and its own track by `connection_separation.separate`,
  as the workflow's `connection_routing` says (`merge` when omitted), before any words are placed.
- The names of the three lines of a blueprint are written in the header column, at the right edge or not at all
  (`line_names`); the band of a line grows to the lines of its name.
- A step with no lane, or no stage, in effect is drawn in an implicit lane ("No lane", the first row, above any area's line) and an
  implicit stage ("No stage", the first column), each present only while a step uses it and never stored: the step
  keeps a null lane or stage in the data. The two are independent, and `implicit` marks them in the result.

Dependencies: `bpmn_shapes.wrap_label`, `connection_separation`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.workflow_capture.bpmn_shapes import wrap_label
from app.modules.workflow_capture.connection_separation import Connection, line_overlaps, separate

#: The ids and names of the implicit stage and lane; a stored id is never one of these.
IMPLICIT_STAGE_ID = "implicit-stage"
IMPLICIT_LANE_ID = "implicit-lane"
IMPLICIT_STAGE_NAME = "No stage"
IMPLICIT_LANE_NAME = "No lane"
#: Width of the column of lane names.
HEADER_WIDTH = 150
#: Height of the row of stage names.
STAGE_HEIGHT = 40
CELL_WIDTH = 180
#: Space between a cell's edge and a step.
PAD = 10
#: Space between two steps of one cell.
GAP = 8
#: Height of the band a line of the blueprint takes.
LINE_BAND = 24
MIN_LANE_HEIGHT = 64
TEXT_LINE = 14
MARKER_LINE = 12
STEP_PAD = 6
STEP_WIDTH = CELL_WIDTH - 2 * PAD
#: Characters to a line: of a step's name, of its markers, of a stage's name and of a lane's name.
STEP_CHARS = 23
MARKER_CHARS = 27
STAGE_CHARS = 27
LANE_CHARS = 21
#: The words on a connection: font size, distance between lines, characters to a line and most lines (the last ends with an ellipsis).
LABEL_SIZE = 10
LABEL_STEP = MARKER_LINE
LABEL_CHARS = 14
LABEL_LINES = 3
#: The name of a line: font size, distance between lines, characters to a line, most lines and distance from the edge.
LINE_NAME_SIZE = 9
LINE_NAME_STEP = 11
LINE_NAME_CHARS = 28
LINE_NAME_LINES = 2
LINE_NAME_INSET = 6
#: Where the names of the lines are written.
LINE_NAMES = ("header", "right", "hidden")
#: Space kept between a text and what it is beside, and added to a corridor beyond the width of its widest words.
CLEAR = 4
ROOM_PAD = 8
#: The room words need beside another connection, a step or a text before a place with more room is preferred, and the room
#: beyond which more makes no difference.
NEAR = 8
FREE_CAP = 12

_DASH = {"message": "6 4", "association": "2 3", "failure": "4 2"}

Point = tuple[int, int]
Rect = tuple[int, int, int, int]


def text_width(text: str, size: int) -> int:
    """The width a text of `size` takes, estimated at 0.55 em a character (a whole number, rounded up)."""
    return len(text) * size * 11 // 20 + 1


def _block_width(lines: Sequence[str], size: int) -> int:
    return max((text_width(line, size) for line in lines), default=0)


def _step_box(step: Mapping[str, Any], marker: str) -> dict[str, Any]:
    """A step's wrapped words and the height they need."""
    lines = wrap_label(step["name"], STEP_CHARS, 3)
    markers = wrap_label(marker, MARKER_CHARS, 2)
    height = 2 * STEP_PAD + max(1, len(lines)) * TEXT_LINE
    if markers:
        height += 4 + len(markers) * MARKER_LINE
    return {"id": step["id"], "width": STEP_WIDTH, "height": height, "lines": lines, "marker_lines": markers}


def _clear_between(upper: Mapping[str, Any], lower: Mapping[str, Any], column: Sequence[Mapping[str, Any]]) -> bool:
    """Whether no other step of the column lies between two of its steps."""
    top, bottom = upper["y"] + upper["height"], lower["y"]
    return not any(box["y"] >= top and box["y"] < bottom for box in column)


def _path(
    source: Mapping[str, Any], target: Mapping[str, Any], column: Sequence[Mapping[str, Any]], labelled: bool,
) -> list[Point]:
    """The corners of a connection between two placed steps. `column` is the steps of the source's stage; `labelled` is
    whether it has words, which it carries beside the column and never between two steps."""
    centre = source["x"] + source["width"] // 2
    middle = source["y"] + source["height"] // 2
    target_middle = target["y"] + target["height"] // 2
    right = source["x"] + source["width"]
    if source["id"] == target["id"]:
        beside, above = right + PAD // 2, source["y"] - GAP // 2
        return [(right, middle), (beside, middle), (beside, above), (centre, above), (centre, source["y"])]
    if source["stage"] == target["stage"]:
        downwards = target["y"] > source["y"]
        upper, lower = (source, target) if downwards else (target, source)
        if not labelled and _clear_between(upper, lower, column):
            if downwards:
                return [(centre, source["y"] + source["height"]), (centre, target["y"])]
            return [(centre, source["y"]), (centre, target["y"] + target["height"])]
        beside = right + PAD // 2
        return [(right, middle), (beside, middle), (beside, target_middle), (target["x"] + target["width"], target_middle)]
    forwards = target["stage"] > source["stage"]
    start = right if forwards else source["x"]
    end = target["x"] if forwards else target["x"] + target["width"]
    if middle == target_middle:
        return [(start, middle), (end, target_middle)]
    gutter = start + PAD if forwards else start - PAD
    return [(start, middle), (gutter, middle), (gutter, target_middle), (end, target_middle)]


def _label_segment(points: Sequence[Point]) -> int:
    """The index of the segment that carries a connection's words by preference: the middle one."""
    return max(0, len(points) // 2 - 1)


def _bar(x1: int, y1: int, x2: int, y2: int) -> Rect:
    """The room a straight stroke takes (1.5 wide), as a rectangle."""
    return min(x1, x2) - 1, min(y1, y2) - 1, max(x1, x2) + 1, max(y1, y2) + 1


def _strokes(x1: int, y1: int, x2: int, y2: int) -> list[Rect]:
    """The room a stroke takes: one rectangle for a straight one, a run of small ones along an angled one."""
    if x1 == x2 or y1 == y2:
        return [_bar(x1, y1, x2, y2)]
    pieces = (max(abs(x2 - x1), abs(y2 - y1)) + 3) // 4
    ends = [(x1 + (x2 - x1) * n // pieces, y1 + (y2 - y1) * n // pieces) for n in range(pieces + 1)]
    return [_bar(ax, ay, bx, by) for (ax, ay), (bx, by) in zip(ends, ends[1:], strict=False)]


def _head(points: Sequence[Point]) -> Rect:
    """The room the arrow head at the end of a connection takes."""
    (x, y), (before_x, before_y) = points[-1], points[-2]
    across = (x > before_x) - (x < before_x)
    down = (y > before_y) - (y < before_y)
    xs = (x, x - 8 * across - 4 * down, x - 8 * across + 4 * down)
    ys = (y, y - 8 * down - 4 * across, y - 8 * down + 4 * across)
    return min(xs), min(ys), max(xs), max(ys)


def _meets(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _box(box: Mapping[str, Any]) -> tuple[int, int, int, int]:
    """A placed step as `(x, y, width, height)`."""
    return box["x"], box["y"], box["width"], box["height"]


def _box_rect(box: Mapping[str, int]) -> Rect:
    return box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]


def _obstacles(drawn: Mapping[str, Any]) -> list[tuple[str, Rect]]:
    """Everything a text may not meet, as `(what, room)`: the steps, every stroke of every connection and its head, the
    rules of the grid, the dotted lines, the names of the lines and the words already placed."""
    width, height = drawn["width"], drawn["height"]
    found: list[tuple[str, Rect]] = [(f"step {step['id']}", _box_rect(step)) for step in drawn["steps"]]
    for flow in drawn["flows"]:
        points = flow["points"]
        for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
            found.extend((f"connection {flow['id']}", room) for room in _strokes(ax, ay, bx, by))
        if flow["arrow"]:
            found.append((f"connection {flow['id']}", _head(points)))
        if flow["label_box"]:
            found.append((f"words of connection {flow['id']}", _box_rect(flow["label_box"])))
    found.append(("rule", _bar(0, STAGE_HEIGHT, width, STAGE_HEIGHT)))
    found.append(("rule", _bar(HEADER_WIDTH, 0, HEADER_WIDTH, height)))
    found.extend(("rule", _bar(s["x"] + s["width"], 0, s["x"] + s["width"], height)) for s in drawn["stages"])
    found.extend(("rule", _bar(0, lane["y"] + lane["height"], width, lane["y"] + lane["height"])) for lane in drawn["lanes"])
    for line in drawn["lines"]:
        found.append((f"line {line['name']}", _bar(0, line["y"], width, line["y"])))
        if line["box"]:
            found.append((f"name of line {line['name']}", _box_rect(line["box"])))
    return found


class _Taken:
    """The rectangles a text may not meet, indexed by cells of `CELL` units, so a place is checked against its
    neighbourhood only. A `_Taken` made with a `parent` also holds the parent's rectangles, which it never changes."""

    CELL = 32

    def __init__(self, items: Sequence[tuple[str, Rect]] = (), parent: _Taken | None = None) -> None:
        self._parent = parent
        self._items: list[tuple[str, Rect]] = []
        self._cells: dict[tuple[int, int], list[int]] = {}
        self._named: dict[str, list[Rect]] = {}
        for what, rect in items:
            self.add(what, rect)

    def add(self, what: str, rect: Rect) -> None:
        """Adds a rectangle, named by what it is."""
        index = len(self._items)
        self._items.append((what, rect))
        self._named.setdefault(what, []).append(rect)
        size = self.CELL
        for cx in range(rect[0] // size, rect[2] // size + 1):
            for cy in range(rect[1] // size, rect[3] // size + 1):
                self._cells.setdefault((cx, cy), []).append(index)

    def near(self, rect: Rect, margin: int = 0) -> list[tuple[str, Rect]]:
        """Every rectangle that meets `rect` grown by `margin`, and possibly others beside it."""
        size = self.CELL
        found: set[int] = set()
        for cx in range((rect[0] - margin) // size, (rect[2] + margin) // size + 1):
            for cy in range((rect[1] - margin) // size, (rect[3] + margin) // size + 1):
                found.update(self._cells.get((cx, cy), ()))
        items = [self._items[index] for index in found]
        return items + self._parent.near(rect, margin) if self._parent else items

    def meets(self, rect: Rect) -> bool:
        """Whether `rect` meets any rectangle held."""
        return any(_meets(rect, other) for _, other in self.near(rect))

    def named(self, what: str) -> list[Rect]:
        """The rectangles held under one name."""
        own = self._named.get(what, [])
        return own + self._parent.named(what) if self._parent else own


def _candidates(
    points: Sequence[Point], width: int, height: int, wider: bool = False,
) -> list[tuple[Rect, str, int, int, int]]:
    """Where the words of a connection may go: beside each straight stretch (the preferred one first, then the longest), on
    both sides, from the middle of the stretch outwards, the side that follows the direction of the stretch first (right of
    a downward one, left of an upward one). Returns `(room, anchor, anchor x, stretch rank, offset from the middle)`, the
    anchor being that of the text (`start` and `end` are against the connection, `middle` above or below it). `wider` also
    offers places beyond the ends of the stretch, where a neighbouring connection may have left room."""
    extra = 2 if wider else 1
    pairs = list(zip(points, points[1:], strict=False))
    preferred = _label_segment(points)
    order = [
        pairs[index] for index in sorted(
            (index for index, (a, b) in enumerate(pairs) if a != b and (a[0] == b[0] or a[1] == b[1])),
            key=lambda index: (
                index != preferred, -(abs(pairs[index][1][0] - pairs[index][0][0]) + abs(pairs[index][1][1] - pairs[index][0][1])),
                index,
            ),
        )
    ]
    found: list[tuple[Rect, str, int, int, int]] = []
    for rank, ((ax, ay), (bx, by)) in enumerate(order):
        if ax == bx:
            low, high = min(ay, by), max(ay, by)
            sides = ("start", "end") if by > ay else ("end", "start")
            middle = (low + high) // 2 - height // 2
            reach = (high - low) // 2 + extra * height
            for side in sides:
                x0 = ax + CLEAR if side == "start" else ax - CLEAR - width
                for offset in _offsets(reach):
                    y0 = middle + offset
                    found.append(((x0, y0, x0 + width, y0 + height), side, x0 if side == "start" else x0 + width, rank, offset))
        else:
            left, right = min(ax, bx), max(ax, bx)
            middle = (left + right) // 2 - width // 2
            reach = (right - left) // 2 + extra * width // 2
            for y0 in (ay - CLEAR - height, ay + CLEAR):
                for offset in _offsets(reach):
                    x0 = middle + offset
                    found.append(((x0, y0, x0 + width, y0 + height), "middle", x0 + width // 2, rank, offset))
    return found


def _offsets(reach: int) -> list[int]:
    """0, 4, -4, 8, -8 ... up to `reach`."""
    found = [0]
    for step in range(4, reach + 1, 4):
        found.extend((step, -step))
    return found


def _gap(a: Rect, b: Rect) -> int:
    """The room between two rectangles that do not meet: the larger of the horizontal and the vertical gap, 0 if they touch."""
    return max(max(b[0] - a[2], a[0] - b[2], 0), max(b[1] - a[3], a[1] - b[3], 0))


def _free_places(points: Sequence[Point], lines: Sequence[str], taken: _Taken) -> int:
    """How many places beside a connection are free of everything already drawn."""
    width, height = _block_width(lines, LABEL_SIZE), len(lines) * LABEL_STEP
    return sum(1 for candidate in _candidates(points, width, height) if not taken.meets(candidate[0]))


def _best(
    free: list[tuple[Rect, str, int, int, int]], taken: _Taken, own: str,
) -> tuple[int, tuple[Rect, str, int, int, int]] | None:
    """The best of the free places and its quality, as `_choose` ranks them, or `None` when there are none."""
    if not free:
        return None
    strokes = taken.named(own)
    mine = [min((_gap(c[0], rect) for rect in strokes), default=0) for c in free]

    def key(index: int) -> tuple[int, int, int, int, int]:
        room, _, _, rank, offset = free[index]
        gap = min(
            (_gap(room, rect) for what, rect in taken.near(room, FREE_CAP) if what != own and what != "rule"),
            default=FREE_CAP,
        )
        gap = min(gap, FREE_CAP)
        return (0 if gap >= NEAR else 1 if gap >= min(mine[index], FREE_CAP) else 2, -gap, rank, abs(offset), index)

    index = min(range(len(free)), key=key)
    return key(index)[0], free[index]


def _choose(flow: Mapping[str, Any], taken: _Taken) -> tuple[int, tuple[Rect, str, int, int, int]]:
    """The place for the words of `flow` and how good it is: 0 a place `NEAR` clear of everything else, 1 a place at least as
    near its own connection as to anything else, 2 a free place nearer another thing than its own connection, 3 a place
    that meets something because none was free (the one that meets the fewest things).

    A free place is ranked by (1) that quality, (2) how much room it has beside it up to `FREE_CAP`, (3) its stretch of the
    connection, (4) its distance from the middle of that stretch, (5) its order of generation (the side that follows the
    direction of the stretch first)."""
    lines = flow["label"]
    width = _block_width(lines, LABEL_SIZE)
    height = len(lines) * LABEL_STEP
    own = f"connection {flow['id']}"
    found = _candidates(flow["points"], width, height)
    chosen = _best([c for c in found if not taken.meets(c[0])], taken, own)
    if chosen is None or chosen[0] == 2:
        wider = _candidates(flow["points"], width, height, wider=True)
        beyond = _best([c for c in wider if not taken.meets(c[0])], taken, own)
        if beyond is not None and (chosen is None or beyond[0] < chosen[0]):
            chosen = beyond
    if chosen is None:
        return 3, min(found, key=lambda c: sum(1 for _, rect in taken.near(c[0]) if _meets(c[0], rect)))
    return chosen


def _place_all(
    order: Sequence[dict[str, Any]], base: _Taken,
) -> tuple[tuple[int, int, int], dict[str, tuple[Rect, str, int, int, int]]]:
    """Places the words of each flow in `order`, each against what the ones before took. Returns how many places were of
    quality 3, 2 and 1 (the lower, the better, compared in that order) and the place of each flow by id."""
    taken = _Taken(parent=base)
    quality = [0, 0, 0, 0]
    places: dict[str, tuple[Rect, str, int, int, int]] = {}
    for flow in order:
        tier, place = _choose(flow, taken)
        quality[tier] += 1
        places[flow["id"]] = place
        taken.add(f"words of connection {flow['id']}", place[0])
    return (quality[3], quality[2], quality[1]), places


def overlaps(drawn: Mapping[str, Any], routing: str = "merge") -> list[str]:
    """What a laid-out blueprint's texts (the words on connections and the names of lines) meet, one entry each: another
    text, a step, a connection or its head, a rule of the grid or a dotted line; the words of a connection that are nearer
    another connection than their own (checked for words beside their own connection; words that a crowded corridor
    forced away from it have no better place); and each pair of connections that share a stretch of line (those that share a step
    may, under `merge`). An empty list is a clean drawing."""
    found: list[str] = line_overlaps([(f["id"], f["source"], f["target"], f["points"]) for f in drawn["flows"]], routing)
    texts = [
        (f"words of connection {flow['id']}", flow["label_box"]) for flow in drawn["flows"] if flow["label_box"]
    ] + [(f"name of line {line['name']}", line["box"]) for line in drawn["lines"] if line["box"]]
    everything = _obstacles(drawn)
    for what, box in texts:
        room = _box_rect(box)
        for other, rect in everything:
            if other != what and _meets(room, rect):
                found.append(f"{what} meets {other}")
    for flow in drawn["flows"]:
        if not flow["label_box"]:
            continue
        room = _box_rect(flow["label_box"])
        own = f"connection {flow['id']}"
        own_gap = min((_gap(room, rect) for what, rect in everything if what == own), default=0)
        if own_gap > CLEAR:
            continue
        nearer = [
            (_gap(room, rect), what) for what, rect in everything
            if what.startswith("connection ") and what != own and _gap(room, rect) < own_gap
        ]
        if nearer:
            found.append(f"words of connection {flow['id']} are nearer {min(nearer)[1]} than their own")
    return found


def _name_lines(name: str, mode: str) -> list[str]:
    return [] if mode == "hidden" else wrap_label(name, LINE_NAME_CHARS, LINE_NAME_LINES)


def layout(content: Mapping[str, Any], markers: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """Where a service blueprint's parts are drawn.

    Args:
        content: `areas` (`id`, `name`, `line_above`, `line_label`), `lanes` (`id`, `name`, `area_id`) and `stages` (`id`,
            `name`), each in order; `steps` (`id`, `name`, `lane_id`, `stage_id`, `children`) in outline order; `flows`
            (`id`, `source_step_id`, `target_step_id`, `flow_kind`, `label`); `line_names`, one of `LINE_NAMES`, where the
            names of the lines are written (`header` when omitted); `connection_routing`, `merge` or `separate`.
        markers: The words that mark each step, by step id.

    Returns:
        `width`, `height`, `stages` (`x` and `width` include the corridor a stage grows by for the words beside it;
        `implicit` marks "No stage"), `lanes` (each with `implicit`), `lines` (`name`, `y`, the `lines` of the name written, its `anchor`, `x` and
        `box`), `steps` (every top-level step), `flows` (those between two of them, each with its `source` and `target`
        steps, its words' `label` (wrapped, ending with an ellipsis when cut), `label_full` (the whole text),
        `label_box`, `label_anchor`, `label_x` and `label_y`).
    """
    mode = content.get("line_names", "header")
    area_number = {area["id"]: number for number, area in enumerate(content["areas"])}
    # A lane with no area comes after the last area; the sort keeps the lanes of one area in their order.
    ordered = sorted(content["lanes"], key=lambda lane: area_number.get(lane["area_id"], len(area_number)))
    lane_ids = {lane["id"] for lane in ordered}
    stage_ids = {stage["id"] for stage in content["stages"]}

    def lane_of(step: Mapping[str, Any]) -> str:
        return step["lane_id"] if step["lane_id"] in lane_ids else IMPLICIT_LANE_ID

    def stage_of(step: Mapping[str, Any]) -> str:
        return step["stage_id"] if step["stage_id"] in stage_ids else IMPLICIT_STAGE_ID

    rows = list(ordered)
    if any(lane_of(step) == IMPLICIT_LANE_ID for step in content["steps"]):
        rows.insert(0, {"id": IMPLICIT_LANE_ID, "name": IMPLICIT_LANE_NAME, "area_id": None})
    stage_rows = list(content["stages"])
    if any(stage_of(step) == IMPLICIT_STAGE_ID for step in content["steps"]):
        stage_rows.insert(0, {"id": IMPLICIT_STAGE_ID, "name": IMPLICIT_STAGE_NAME})
    stage_number = {stage["id"]: number for number, stage in enumerate(stage_rows)}
    cells: dict[tuple[str, str], list[dict[str, Any]]] = {}
    step_stage: dict[str, int] = {}
    for step in content["steps"]:
        words = list(markers.get(step["id"], ()))
        if step.get("children"):
            words.insert(0, f"{step['children']} child step" + ("" if step["children"] == 1 else "s"))
        box = _step_box(step, ", ".join(words))
        cells.setdefault((lane_of(step), stage_of(step)), []).append(box)
        step_stage[step["id"]] = stage_number[stage_of(step)]

    # The corridor right of a stage holds the words of the connections that leave it forwards or stay in it; one that
    # leaves backwards puts them in the corridor of the stage before. It is as wide as its widest words need.
    words_of: dict[str, list[str]] = {}
    room = [0] * len(stage_rows)
    for flow in content["flows"]:
        if flow["source_step_id"] not in step_stage or flow["target_step_id"] not in step_stage:
            continue
        worded = wrap_label(flow["label"], LABEL_CHARS, LABEL_LINES)
        if not worded:
            continue
        words_of[flow["id"]] = worded
        from_stage, to_stage = step_stage[flow["source_step_id"]], step_stage[flow["target_step_id"]]
        strip = from_stage if from_stage <= to_stage else from_stage - 1
        room[strip] = max(room[strip], _block_width(worded, LABEL_SIZE) + ROOM_PAD)

    stages: list[dict[str, Any]] = []
    edge = HEADER_WIDTH
    for number, stage in enumerate(stage_rows):
        stages.append({
            "id": stage["id"], "x": edge, "width": CELL_WIDTH + room[number],
            "lines": wrap_label(stage["name"], STAGE_CHARS, 2), "implicit": stage["id"] == IMPLICIT_STAGE_ID,
        })
        edge += CELL_WIDTH + room[number]
    width = edge if stages else HEADER_WIDTH + CELL_WIDTH

    lanes: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    waiting = [(area_number[a["id"]], a["line_label"]) for a in content["areas"] if a["line_above"]]
    y = STAGE_HEIGHT

    def draw_lines(area: int | None) -> None:
        """Draws each line that belongs above a lane of area number `area`, or every line left when `area` is `None`."""
        nonlocal y
        while waiting and (area is None or area >= waiting[0][0]):
            name = waiting.pop(0)[1]
            written = _name_lines(name, mode)
            band = max(LINE_BAND, 16 + len(written) * LINE_NAME_STEP)
            line_y = y + band - 10
            box = None
            x = LINE_NAME_INSET
            if written:
                size = _block_width(written, LINE_NAME_SIZE)
                x = LINE_NAME_INSET if mode == "header" else width - 4
                box = {
                    "x": x if mode == "header" else x - size, "y": line_y - 3 - len(written) * LINE_NAME_STEP,
                    "width": size, "height": len(written) * LINE_NAME_STEP,
                }
            lines.append({
                "name": name, "y": line_y, "lines": written, "anchor": "end" if mode == "right" else "start", "x": x,
                "box": box,
            })
            y += band

    for lane in rows:
        if lane["area_id"] in area_number:
            draw_lines(area_number[lane["area_id"]])
        name = wrap_label(lane["name"], LANE_CHARS, 4)
        height = max(MIN_LANE_HEIGHT, 2 * PAD + len(name) * TEXT_LINE)
        for stage in stages:
            offset = PAD
            for box in cells.get((lane["id"], stage["id"]), []):
                box.update(x=stage["x"] + PAD, y=y + offset, stage=stage_number[stage["id"]])
                steps.append(box)
                offset += box["height"] + GAP
            height = max(height, offset - GAP + PAD)
        lanes.append({"id": lane["id"], "y": y, "height": height, "lines": name, "implicit": lane["id"] == IMPLICIT_LANE_ID})
        y += height
    draw_lines(None)

    placed = {box["id"]: box for box in steps}
    columns: dict[int, list[dict[str, Any]]] = {}
    for box in steps:
        columns.setdefault(box["stage"], []).append(box)
    flows: list[dict[str, Any]] = []
    routed: list[Connection] = []
    for flow in content["flows"]:
        source, target = placed.get(flow["source_step_id"]), placed.get(flow["target_step_id"])
        if source is None or target is None:
            continue
        points = _path(source, target, columns[source["stage"]], flow["id"] in words_of)
        routed.append(Connection(
            flow["id"], source["id"], target["id"], points, _box(source), _box(target), source["id"], target["id"],
        ))
        flows.append({
            "id": flow["id"], "source": source["id"], "target": target["id"], "points": [], "dash": _DASH.get(flow["flow_kind"]),
            "arrow": flow["flow_kind"] != "association", "label": words_of.get(flow["id"], []),
            "label_full": " ".join(flow["label"].split()), "label_box": None, "label_anchor": "middle", "label_x": 0, "label_y": 0,
        })
    separated = separate(routed, content.get("connection_routing", "merge"))
    for flow in flows:
        flow["points"] = [list(point) for point in separated[flow["id"]]]
    clean_steps = [{key: value for key, value in box.items() if key != "stage"} for box in steps]
    drawn: dict[str, Any] = {
        "width": width, "height": y, "stages": stages, "lanes": lanes, "lines": lines, "steps": clean_steps,
        "flows": flows,
    }
    obstacles = _Taken(_obstacles(drawn))
    with_words = [entry for entry in flows if entry["label"]]
    # The words with the fewest free places choose first, or the connections in their order; the order that leaves fewest
    # words badly placed is kept (the first of equals).
    constrained = sorted(with_words, key=lambda entry: _free_places(entry["points"], entry["label"], obstacles))
    runs = [_place_all(order, obstacles) for order in (constrained, with_words)]
    places = min(runs, key=lambda run: run[0])[1]
    for entry in with_words:
        (x0, y0, x1, y1), anchor, anchor_x = places[entry["id"]][:3]
        entry["label_box"] = {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}
        entry["label_anchor"], entry["label_x"], entry["label_y"] = anchor, anchor_x, y0
    return drawn
