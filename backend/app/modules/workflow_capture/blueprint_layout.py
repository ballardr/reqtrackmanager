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
- A connection between neighbouring steps of one stage runs straight; one that would cross another step of that stage
  runs beside the column instead.

Dependencies: `bpmn_shapes.wrap_label`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.workflow_capture.bpmn_shapes import wrap_label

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

_DASH = {"message": "6 4", "association": "2 3", "failure": "4 2"}

Point = tuple[int, int]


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


def _path(source: Mapping[str, Any], target: Mapping[str, Any], column: Sequence[Mapping[str, Any]]) -> list[Point]:
    """The corners of a connection between two placed steps. `column` is the steps of the source's stage."""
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
        if _clear_between(upper, lower, column):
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


def _label_point(points: Sequence[Point]) -> Point:
    """The middle of the segment that carries a connection's words."""
    first = max(0, len(points) // 2 - 1)
    (ax, ay), (bx, by) = points[first], points[first + 1]
    return (ax + bx) // 2, (ay + by) // 2


def layout(content: Mapping[str, Any], markers: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """Where a service blueprint's parts are drawn.

    Args:
        content: `areas` (`id`, `name`, `line_above`, `line_label`), `lanes` (`id`, `name`, `area_id`) and `stages` (`id`,
            `name`), each in order; `steps` (`id`, `name`, `lane_id`, `stage_id`, `children`) in outline order; `flows`
            (`id`, `source_step_id`, `target_step_id`, `flow_kind`, `label`).
        markers: The words that mark each step, by step id.

    Returns:
        `width`, `height`, `stages`, `lanes`, `lines`, `steps` (those on the grid), `flows` (those between two of them)
        and `off_grid`, the number of steps without a place.
    """
    area_number = {area["id"]: number for number, area in enumerate(content["areas"])}
    # A lane with no area comes after the last area; the sort keeps the lanes of one area in their order.
    ordered = sorted(content["lanes"], key=lambda lane: area_number.get(lane["area_id"], len(area_number)))
    lane_ids = {lane["id"] for lane in ordered}
    stage_number = {stage["id"]: number for number, stage in enumerate(content["stages"])}
    cells: dict[tuple[str, str], list[dict[str, Any]]] = {}
    off_grid = 0
    for step in content["steps"]:
        if step["lane_id"] not in lane_ids or step["stage_id"] not in stage_number:
            off_grid += 1
            continue
        words = list(markers.get(step["id"], ()))
        if step.get("children"):
            words.insert(0, f"{step['children']} child step" + ("" if step["children"] == 1 else "s"))
        box = _step_box(step, ", ".join(words))
        cells.setdefault((step["lane_id"], step["stage_id"]), []).append(box)

    stages = [
        {
            "id": stage["id"], "x": HEADER_WIDTH + number * CELL_WIDTH, "width": CELL_WIDTH,
            "lines": wrap_label(stage["name"], STAGE_CHARS, 2),
        }
        for number, stage in enumerate(content["stages"])
    ]
    width = HEADER_WIDTH + max(1, len(stages)) * CELL_WIDTH

    lanes: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    waiting = [(area_number[a["id"]], a["line_label"]) for a in content["areas"] if a["line_above"]]
    y = STAGE_HEIGHT

    def draw_lines(area: int | None) -> None:
        """Draws each line that belongs above a lane of area number `area`, or every line left when `area` is `None`."""
        nonlocal y
        while waiting and (area is None or area >= waiting[0][0]):
            lines.append({"name": waiting.pop(0)[1], "y": y + LINE_BAND // 2})
            y += LINE_BAND

    for lane in ordered:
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
        lanes.append({"id": lane["id"], "y": y, "height": height, "lines": name})
        y += height
    draw_lines(None)

    placed = {box["id"]: box for box in steps}
    columns: dict[int, list[dict[str, Any]]] = {}
    for box in steps:
        columns.setdefault(box["stage"], []).append(box)
    flows = []
    for flow in content["flows"]:
        source, target = placed.get(flow["source_step_id"]), placed.get(flow["target_step_id"])
        if source is None or target is None:
            continue
        points = _path(source, target, columns[source["stage"]])
        label_x, label_y = _label_point(points)
        flows.append({
            "id": flow["id"], "points": [list(point) for point in points], "dash": _DASH.get(flow["flow_kind"]),
            "arrow": flow["flow_kind"] != "association", "label": wrap_label(flow["label"], STEP_CHARS, 2),
            "label_x": label_x, "label_y": label_y,
        })
    return {
        "width": width, "height": y, "stages": stages, "lanes": lanes, "lines": lines,
        "steps": [{key: value for key, value in box.items() if key != "stage"} for box in steps],
        "flows": flows, "off_grid": off_grid,
    }
