"""
Module: modules.workflow_capture.bpmn_svg

A BPMN document drawn as one SVG document, for downloads and reports, so a file shows what the editor shows.

Responsibilities: `render_drawing` draws pools and lanes, connections along their waypoints with their end marks, each
step's shape and label, every other shape of the plane as a grey dashed box, and the error boundary events of failure
paths over their activities.

Design decisions:
- Everything from the document is text: names and labels are XML-escaped and stripped of the characters XML cannot carry,
  and no element, attribute or reference is copied from it.
- Arrow heads are drawn as shapes rather than markers, so every converter shows them.
- A transparent background and one slate colour; text is dark, for paper and files.
- Equal documents give equal bytes.

Dependencies: `bpmn_xml`, `bpmn_shapes`. The screen drawing is `frontend/src/modules/workflow_capture/bpmnShapes.ts`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from xml.sax.saxutils import escape

from app.modules.workflow_capture import bpmn_shapes as shapes
from app.modules.workflow_capture.bpmn_routing import Box
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, Link

_TEXT = "#1E293B"
_MARGIN = 20
_BAND = 30
_FONT = 'font-family="sans-serif" font-size="10"'
# Characters XML 1.0 cannot carry, listed as code points so the removal is a table lookup.
_XML_FORBIDDEN = dict.fromkeys([*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0xFFFE, 0xFFFF])
_ANCHOR = {"left": "start", "center": "middle", "right": "end"}

n = shapes.number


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


def _middle(points: list[tuple[float, float]]) -> tuple[float, float]:
    """The point half way along a line."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:], strict=False)]
    rest = sum(lengths) / 2
    for (a, b), length in zip(zip(points, points[1:], strict=False), lengths, strict=True):
        if length and rest <= length:
            return a[0] + (b[0] - a[0]) * rest / length, a[1] + (b[1] - a[1]) * rest / length
        rest -= length
    return points[0]


def _connection(canvas: _Canvas, link: Link, points: list[tuple[float, float]], *, data: bool) -> None:
    for x, y in points:
        canvas.cover(x, y)
    dash = {"message": ' stroke-dasharray="6 4"', "association": ' stroke-dasharray="2 3"'}.get(link.kind, "")
    path = " ".join(f"{n(x)},{n(y)}" for x, y in points)
    canvas.parts.append(
        f'<polyline points="{path}" fill="none" stroke="{shapes.INK}" stroke-width="1.5"{dash}/>'
    )
    if link.kind == "message":
        x, y = points[0]
        canvas.parts.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="3.5" fill="#ffffff" stroke="{shapes.INK}"/>')
    if link.kind != "association" or data:
        canvas.parts.append(_arrow(points[-1], points[-2], filled=link.kind == "sequence"))
    if link.label:
        x, y = _middle(points)
        lines = shapes.wrap_label(link.label, 24, 2)
        top = y - 4 - len(lines) * shapes.LINE_HEIGHT
        canvas.cover(x - 70, top, 140, len(lines) * shapes.LINE_HEIGHT)
        canvas.parts.append(_lines(lines, x, top, "middle"))


def _step(canvas: _Canvas, step_type: str, name: str, box: Box) -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    canvas.parts.append(f'<g transform="translate({n(x)} {n(y)})">{shapes.shape_body(step_type, w, h)}</g>')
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


def _other(canvas: _Canvas, title: str, box: Box) -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    canvas.parts.append(
        f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" fill="#e2e8f0" fill-opacity="0.6" '
        f'stroke="{shapes.INK}" stroke-dasharray="4 3"/>'
    )
    lines = shapes.wrap_label(title, math.floor(max(w, 40) / shapes.CHAR_WIDTH), 2)
    canvas.parts.append(_lines(lines, x + w / 2, y + (h - len(lines) * shapes.LINE_HEIGHT) / 2, "middle"))


def _error_boundary(canvas: _Canvas, name: str, box: Box) -> None:
    x, y, w, h = box
    canvas.cover(x, y, w, h)
    canvas.parts.append(f'<g transform="translate({n(x)} {n(y)})">{shapes.error_boundary_body(w, h)}</g>')
    lines, block = shapes.label_of("intermediate_event", name, w, h)
    if block is None:
        return
    left, top = x + block.x, y + block.y
    canvas.cover(left, top, block.width, block.height)
    canvas.parts.append(_lines(lines, left + block.width / 2, top, "middle"))


def render_drawing(document: BpmnDocument, container_labels: Mapping[str, str] | None = None) -> str:
    """The document as SVG text.

    Args:
        container_labels: Words to write on a pool or lane in place of its name, by element id.

    Raises:
        BpmnError: A name or label is too long, or there are too many elements.
    """
    canvas = _Canvas()
    for container in document.containers():
        area = document.bounds(container.id)
        if area is not None:
            name = (container_labels or {}).get(container.id, container.name)
            _container(canvas, container.kind, name, area, document.is_horizontal(container.id))

    boxes: dict[str, Box] = {c.id: b for c in document.containers() if (b := document.bounds(c.id)) is not None}
    steps: list[tuple[str, str, Box]] = []
    for element, step_type in document.node_elements():
        element_id = element.get("id")
        box = document.bounds(element_id)
        if box is None:
            width, height = document.size_of(step_type)
            box = (160 + len(steps) * 180, 120, width, height)
        boxes[element_id] = box
        name = element.get("name") or ""
        if step_type == "annotation":
            name = document.annotation_text(element)
        steps.append((step_type, " ".join(name.split()), box))
    others = []
    for found in document.others():
        box = document.bounds(found.id)
        assert box is not None
        boxes[found.id] = box
        others.append((shapes.other_title(found.tag, found.name), box))

    boundaries = []
    errors = document.error_boundaries()
    for event, _ in document.boundary_events():
        event_id = event.get("id")
        box = document.bounds(event_id)
        if event_id in errors and box is not None:
            boxes[event_id] = box
            boundaries.append((" ".join((event.get("name") or "").split()), box))

    types = document.node_types()
    for link in document.connections():
        if link.source not in boxes or link.target not in boxes:
            continue
        points = document.waypoints(link.id)
        if len(points) < 2:
            points = [(float(x), float(y)) for x, y in document.route_of(link.kind, link.source, link.target)]
        if len(points) < 2:
            continue
        data = "data_object" in (types.get(link.source), types.get(link.target))
        _connection(canvas, link, points, data=data)
    for step_type, name, box in steps:
        _step(canvas, step_type, name, box)
    for title, box in others:
        _other(canvas, title, box)
    for name, box in boundaries:
        _error_boundary(canvas, name, box)
    return canvas.document()
