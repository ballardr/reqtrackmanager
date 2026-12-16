"""
Module: modules.workflow_capture.bpmn_svg

A workflow's BPMN view drawn as one SVG document, for downloads and reports, so a file shows what the screen shows.

Responsibilities: `render_drawing` draws pools and lanes, connections along their waypoints with their end marks, each
step's shape and label, and the error boundary events of failure paths over their activities, all from
`layout_bpmn.layout`.

Design decisions:
- Everything from the workflow is text: names and labels are XML-escaped and stripped of the characters XML cannot carry,
  and no element, attribute or reference is copied from it.
- Arrow heads are drawn as shapes rather than markers, so every converter shows them.
- A transparent background and one slate colour; text is dark, for paper and files.
- Equal content gives equal bytes.

Dependencies: `bpmn_shapes`. The screen drawing is `frontend/src/modules/workflow_capture/bpmnShapes.ts`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any
from xml.sax.saxutils import escape

from app.modules.workflow_capture import bpmn_shapes as shapes

_TEXT = "#1E293B"
_MARGIN = 20
_BAND = 30
_FONT = 'font-family="sans-serif" font-size="10"'
# Characters XML 1.0 cannot carry, listed as code points so the removal is a table lookup.
_XML_FORBIDDEN = dict.fromkeys([*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0xFFFE, 0xFFFF])
_ANCHOR = {"left": "start", "center": "middle", "right": "end"}

n = shapes.number

Box = tuple[float, float, float, float]


def _safe(value: str) -> str:
    return escape(value.translate(_XML_FORBIDDEN), {'"': "&quot;"})


def _lines(lines: list[str], x: float, top: float, anchor: str, extra: str = "") -> str:
    return "".join(
        f'<text x="{n(x)}" y="{n(top + 9 + i * shapes.LINE_HEIGHT)}" text-anchor="{anchor}" fill="{_TEXT}" '
        f"{_FONT}{extra}>{_safe(line)}</text>"
        for i, line in enumerate(lines)
    )


class _Canvas:
    """The parts of a drawing and the area they cover."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.left = self.top = math.inf
        self.right = self.bottom = -math.inf

    def cover(self, x: float, y: float, width: float = 0, height: float = 0) -> None:
        self.left, self.top = min(self.left, x), min(self.top, y)
        self.right, self.bottom = max(self.right, x + width), max(self.bottom, y + height)

    def document(self) -> str:
        if not self.parts:
            self.cover(0, 0, 200, 100)
        x, y = self.left - _MARGIN, self.top - _MARGIN
        width, height = self.right - self.left + 2 * _MARGIN, self.bottom - self.top + 2 * _MARGIN
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{n(x)} {n(y)} {n(width)} {n(height)}" '
            f'width="{n(width)}" height="{n(height)}">{"".join(self.parts)}</svg>'
        )


def _container(canvas: _Canvas, kind: str, name: str, box: Box, horizontal: bool) -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    stroke = f'fill="none" stroke="{shapes.INK}" stroke-width="{"1.5" if kind == "pool" else "1"}"'
    canvas.parts.append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" {stroke}/>')
    along = h if horizontal else w
    lines = shapes.wrap_label(name, math.floor((along - 10) / shapes.CHAR_WIDTH), 2)
    if kind == "pool":
        band = (
            f'<line x1="{n(x + _BAND)}" y1="{n(y)}" x2="{n(x + _BAND)}" y2="{n(y + h)}" stroke="{shapes.INK}"/>'
            if horizontal else
            f'<line x1="{n(x)}" y1="{n(y + _BAND)}" x2="{n(x + w)}" y2="{n(y + _BAND)}" stroke="{shapes.INK}"/>'
        )
        canvas.parts.append(band)
    if horizontal:
        cx, cy = x + 3, y + h / 2
        turn = f' transform="rotate(-90 {n(cx + 9)} {n(cy)})"'
        top = cy - len(lines) * shapes.LINE_HEIGHT / 2
        canvas.parts.append(_lines(lines, cx + 9, top, "middle", turn))
    else:
        canvas.parts.append(_lines(lines, x + w / 2, y + 3, "middle"))


def _arrow(tip: tuple[float, float], before: tuple[float, float], *, filled: bool) -> str:
    angle = math.atan2(tip[1] - before[1], tip[0] - before[0])
    corners = [tip] + [
        (tip[0] - 9 * math.cos(angle + side), tip[1] - 9 * math.sin(angle + side)) for side in (0.4, -0.4)
    ]
    points = " ".join(f"{n(x)},{n(y)}" for x, y in corners)
    fill = shapes.INK if filled else "#ffffff"
    return f'<polygon points="{points}" fill="{fill}" stroke="{shapes.INK}" stroke-width="1"/>'


def _middle(points: Sequence[Sequence[float]]) -> tuple[float, float]:
    """The point half way along a line."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:], strict=False)]
    rest = sum(lengths) / 2
    for (a, b), length in zip(zip(points, points[1:], strict=False), lengths, strict=True):
        if length and rest <= length:
            return a[0] + (b[0] - a[0]) * rest / length, a[1] + (b[1] - a[1]) * rest / length
        rest -= length
    return points[0][0], points[0][1]


def _connection(canvas: _Canvas, link: Mapping[str, Any], points: Sequence[Sequence[float]], *, data: bool) -> None:
    for x, y in points:
        canvas.cover(x, y)
    kind = link["kind"]
    dash = {"message": ' stroke-dasharray="6 4"', "association": ' stroke-dasharray="2 3"'}.get(kind, "")
    path = " ".join(f"{n(x)},{n(y)}" for x, y in points)
    canvas.parts.append(
        f'<polyline points="{path}" fill="none" stroke="{shapes.INK}" stroke-width="1.5"{dash}/>'
    )
    if kind == "message":
        x, y = points[0]
        canvas.parts.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="3.5" fill="#ffffff" stroke="{shapes.INK}"/>')
    if kind != "association" or data:
        tip, before = points[-1], points[-2]
        canvas.parts.append(_arrow((tip[0], tip[1]), (before[0], before[1]), filled=kind in ("sequence", "failure")))
    if link["label"]:
        x, y = _middle(points)
        lines = shapes.wrap_label(link["label"], 24, 2)
        top = y - 4 - len(lines) * shapes.LINE_HEIGHT
        canvas.cover(x - 70, top, 140, len(lines) * shapes.LINE_HEIGHT)
        canvas.parts.append(_lines(lines, x, top, "middle"))


def _step(canvas: _Canvas, step_type: str, name: str, box: Box, trigger: str = "none") -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    canvas.parts.append(f'<g transform="translate({n(x)} {n(y)})">{shapes.shape_body(step_type, w, h, trigger)}</g>')
    lines, block = shapes.label_of(step_type, name, w, h)
    if not lines:
        return
    if block is None:
        canvas.parts.append(_lines(lines, x + w / 2, y + (h - len(lines) * shapes.LINE_HEIGHT) / 2, "middle"))
        return
    left, top = x + block.x, y + block.y
    canvas.cover(left, top, block.width, block.height)
    at = {"left": left, "center": left + block.width / 2, "right": left + block.width}[block.align]
    canvas.parts.append(_lines(lines, at, top, _ANCHOR[block.align]))


def _error_boundary(canvas: _Canvas, name: str, box: Box, symbol: str) -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    canvas.parts.append(f'<g transform="translate({n(x)} {n(y)})">{shapes.error_boundary_body(w, h, symbol)}</g>')
    lines, block = shapes.label_of("intermediate_event", name, w, h)
    if block is None:
        return
    left, top = x + block.x, y + block.y
    canvas.cover(left, top, block.width, block.height)
    canvas.parts.append(_lines(lines, left + block.width / 2, top, "middle"))


def render_drawing(drawn: Mapping[str, Any]) -> str:
    """The SVG text of a laid-out BPMN view.

    Args:
        drawn: `layout_bpmn.layout` of the content to draw, with the words to write on each pool, lane and step already in
            its names.
    """
    canvas = _Canvas()
    for pool in drawn["pools"]:
        _container(canvas, "pool", pool["name"], (pool["x"], pool["y"], pool["width"], pool["height"]), True)
    for lane in drawn["lanes"]:
        _container(canvas, "lane", lane["name"], (lane["x"], lane["y"], lane["width"], lane["height"]), True)
    types = {step["id"]: step["type"] for step in drawn["steps"]}
    for link in drawn["flows"]:
        data = "data_object" in (types.get(link["source"]), types.get(link["target"]))
        _connection(canvas, link, link["points"], data=data)
    for step in drawn["steps"]:
        _step(
            canvas, step["type"], step["name"], (step["x"], step["y"], step["width"], step["height"]),
            step.get("trigger", "none"),
        )
    for event in drawn["boundaries"]:
        _error_boundary(canvas, "", (event["x"], event["y"], event["width"], event["height"]), event["symbol"])
    return canvas.document()
