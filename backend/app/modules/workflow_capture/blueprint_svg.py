"""
Module: modules.workflow_capture.blueprint_svg

A service blueprint drawn as one SVG document, for downloads and reports, so a file shows what the screen shows.

Responsibilities: `render_blueprint` draws the stage and lane names, the grid, the lines between areas with their names
where the layout places them, the connections with their words (the whole text as the group's title, since a long text
ends with an ellipsis) and each step with the words that mark it. The implicit stage and lane ("No stage", "No lane")
are written muted and in italics.

Design decisions:
- Every word is text: XML-escaped and stripped of the characters XML cannot carry.
- Arrow heads are drawn as shapes rather than markers, so every converter shows them.
- A transparent background and one slate colour; text is dark, for paper and files.
- Equal content gives equal bytes.

Dependencies: `blueprint_layout`, `bpmn_shapes`. The screen drawing is
`frontend/src/modules/workflow_capture/BlueprintGrid.tsx`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from xml.sax.saxutils import escape

from app.modules.workflow_capture import blueprint_layout as grid
from app.modules.workflow_capture.bpmn_shapes import INK

_TEXT = "#1E293B"
_MUTED = "#475569"
_RULE = "#CBD5E1"
_MARGIN = 20
# Characters XML 1.0 cannot carry, listed as code points so the removal is a table lookup.
_XML_FORBIDDEN = dict.fromkeys([*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0xFFFE, 0xFFFF])


def _safe(value: str) -> str:
    return escape(value.translate(_XML_FORBIDDEN), {'"': "&quot;"})


def _text(
    lines: Sequence[str], x: int, top: int, *, size: int = 11, anchor: str = "middle", fill: str = _TEXT,
    step: int = grid.TEXT_LINE, italic: bool = False,
) -> str:
    """Lines of text whose first line starts at `top`."""
    style = ' font-style="italic"' if italic else ""
    return "".join(
        f'<text x="{x}" y="{top + size + number * step}" text-anchor="{anchor}" fill="{fill}" '
        f'font-family="sans-serif" font-size="{size}"{style}>{_safe(line)}</text>'
        for number, line in enumerate(lines)
    )


def _implicit(header: Mapping[str, Any]) -> dict[str, Any]:
    """The text options of a stage or lane name: muted and italic for the implicit one, the default otherwise."""
    return {"fill": _MUTED, "italic": True} if header["implicit"] else {}


def _line(x1: int, y1: int, x2: int, y2: int, colour: str, extra: str = "") -> str:
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}"{extra}/>'


def _arrow(tip: Sequence[int], before: Sequence[int]) -> str:
    """The head of a connection whose last segment is horizontal or vertical."""
    across = (tip[0] > before[0]) - (tip[0] < before[0])
    down = (tip[1] > before[1]) - (tip[1] < before[1])
    x, y = tip[0], tip[1]
    left = (x - 8 * across - 4 * down, y - 8 * down - 4 * across)
    right = (x - 8 * across + 4 * down, y - 8 * down + 4 * across)
    return f'<polygon points="{x},{y} {left[0]},{left[1]} {right[0]},{right[1]}" fill="{INK}"/>'


def render_blueprint(content: Mapping[str, Any], markers: Mapping[str, Sequence[str]]) -> str:
    """The SVG document of a service blueprint.

    Args:
        content: As `blueprint_layout.layout` takes it.
        markers: The words that mark each step, by step id.
    """
    drawn = grid.layout(content, markers)
    width, height = drawn["width"], drawn["height"]
    parts: list[str] = [
        _line(0, grid.STAGE_HEIGHT, width, grid.STAGE_HEIGHT, INK),
        _line(grid.HEADER_WIDTH, 0, grid.HEADER_WIDTH, height, INK),
    ]
    for stage in drawn["stages"]:
        parts.append(_text(stage["lines"], stage["x"] + stage["width"] // 2, 6, **_implicit(stage)))
        edge = stage["x"] + stage["width"]
        parts.append(_line(edge, 0, edge, height, _RULE))
    for lane in drawn["lanes"]:
        bottom = lane["y"] + lane["height"]
        parts.append(_text(lane["lines"], 8, lane["y"] + grid.PAD, anchor="start", **_implicit(lane)))
        parts.append(_line(0, bottom, width, bottom, _RULE))
    for line in drawn["lines"]:
        parts.append(_line(0, line["y"], width, line["y"], INK, ' stroke-width="1.5" stroke-dasharray="8 5"'))
        if line["box"]:
            parts.append(_text(
                line["lines"], line["x"], line["box"]["y"], size=grid.LINE_NAME_SIZE, anchor=line["anchor"], fill=_MUTED,
                step=grid.LINE_NAME_STEP,
            ))
    for flow in drawn["flows"]:
        points = " ".join(f"{x},{y}" for x, y in flow["points"])
        dash = f' stroke-dasharray="{flow["dash"]}"' if flow["dash"] else ""
        parts.append(f'<polyline points="{points}" fill="none" stroke="{INK}" stroke-width="1.5"{dash}/>')
        if flow["arrow"]:
            parts.append(_arrow(flow["points"][-1], flow["points"][-2]))
    for step in drawn["steps"]:
        centre = step["x"] + step["width"] // 2
        parts.append(
            f'<rect x="{step["x"]}" y="{step["y"]}" width="{step["width"]}" height="{step["height"]}" rx="6" '
            f'fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>'
        )
        parts.append(_text(step["lines"], centre, step["y"] + grid.STEP_PAD))
        top = step["y"] + grid.STEP_PAD + max(1, len(step["lines"])) * grid.TEXT_LINE + 4
        parts.append(_text(step["marker_lines"], centre, top, size=9, fill=_MUTED, step=grid.MARKER_LINE))
    for flow in drawn["flows"]:
        if flow["label"]:
            parts.append(
                f'<g><title>{_safe(flow["label_full"])}</title>'
                + _text(
                    flow["label"], flow["label_x"], flow["label_y"], size=grid.LABEL_SIZE, anchor=flow["label_anchor"],
                    step=grid.LABEL_STEP,
                )
                + "</g>"
            )
    total_width, total_height = width + 2 * _MARGIN, height + 2 * _MARGIN
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-_MARGIN} {-_MARGIN} {total_width} {total_height}" '
        f'width="{total_width}" height="{total_height}">{"".join(parts)}</svg>'
    )
