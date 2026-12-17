"""
Module: modules.workflow_capture.bpmn_shapes

The BPMN 2.0 notation as the server draws it: each element's shape as SVG, and where its label goes.

Responsibilities: `shape_body`/`shape_svg`, `error_boundary_body`/`error_boundary_svg` (the mark is the workflow's
`boundary_symbol`), `wrap_label`, `label_of`,
`other_title`.

Design decisions:
- The browser draws the same shapes and wraps labels the same way (`frontend/src/modules/workflow_capture/bpmnShapes.ts`);
  `bpmnDrawingCases.json` there holds the cases both are tested against, so a change is made in both.
- An activity's text keeps `ACTIVITY_TEXT_INSET` clear of its left and right edges, so it never meets a boundary event.
- One neutral slate with at least 3:1 contrast on a light and a dark background.
- The markup holds numbers and constants only, never a word of the document.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.workflow_capture.bpmn_notation import ACTIVITIES, BOUNDARY_CLEARANCE, BOUNDARY_SIZE

INK = "#64748b"
#: The width of one character and the height of one line of a label, in canvas units.
CHAR_WIDTH = 5.8
LINE_HEIGHT = 12
#: The width and the most lines of a label drawn below a shape.
BELOW_WIDTH = 110
BELOW_LINES = 3
#: Space an activity's text keeps from its left and right edges, so it never meets a boundary event on either.
ACTIVITY_TEXT_INSET = BOUNDARY_SIZE[0] // 2 + BOUNDARY_CLEARANCE


def number(value: float) -> str:
    """A number with at most two decimals and no trailing zeros, written as the browser writes it."""
    rounded = math.floor(value * 100 + 0.5) / 100
    return str(int(rounded)) if rounded == int(rounded) else str(rounded)


def wrap_label(text: str, per_line: int, lines: int) -> list[str]:
    """Wraps text between words to lines of at most `per_line` characters, splitting a longer word. Text that does not fit
    in `lines` lines ends with an ellipsis."""
    width = max(1, per_line)
    found: list[str] = []
    current = ""
    for word in text.split():
        joined = f"{current} {word}" if current else word
        if len(joined) <= width:
            current = joined
            continue
        if current:
            found.append(current)
        while len(word) > width:
            found.append(word[:width])
            word = word[width:]
        current = word
    if current:
        found.append(current)
    if len(found) <= lines:
        return found
    kept = found[: max(1, lines)]
    kept[-1] = kept[-1][: max(0, width - 1)] + "…"
    return kept


def _stroke(width: float = 2) -> str:
    return (
        f'fill="none" stroke="{INK}" stroke-width="{number(width)}" stroke-linejoin="round" stroke-linecap="round"'
    )


def _envelope(filled: bool) -> str:
    """The sign of a send (filled) or receive (outline) task."""
    if filled:
        return (
            f'<rect x="6" y="8" width="15" height="10" fill="{INK}"/>'
            '<path d="M6 8.5l7.5 5.5 7.5-5.5" fill="none" stroke="#fff" stroke-width="1.2"/>'
        )
    return f'<rect x="6" y="8" width="15" height="10" {_stroke(1.5)}/><path d="M6 8l7.5 6 7.5-6" {_stroke(1.5)}/>'


def _task_sign(step_type: str) -> str:
    """The small sign of an activity's type, drawn in its top left corner."""
    if step_type == "user_task":
        return (
            f'<circle cx="13" cy="10" r="3.5" {_stroke(1.5)}/><path d="M6 21c0-4 3-6 7-6s7 2 7 6z" {_stroke(1.5)}/>'
        )
    if step_type == "service_task":
        return (
            f'<circle cx="13" cy="13" r="6" fill="none" stroke="{INK}" stroke-width="3" stroke-dasharray="2.4 2.3"/>'
            f'<circle cx="13" cy="13" r="3.5" {_stroke(1.5)}/>'
        )
    if step_type == "manual_task":
        return f'<path d="M6 11h5l3-3h2l-1 3h6v2.5h-6v2h5v2.5h-5v2H8l-2-3z" {_stroke(1.5)}/>'
    if step_type == "send_task":
        return _envelope(True)
    if step_type == "receive_task":
        return _envelope(False)
    if step_type == "script_task":
        return (
            f'<path d="M9 7h11c-4 3-4 5-2 7s2 4-2 7H6c4-3 4-5 2-7s-2-4 1-7z" {_stroke(1.5)}/>'
            f'<path d="M10 11h6M11 14h6M10 17h6" {_stroke(1)}/>'
        )
    if step_type == "business_rule_task":
        return (
            f'<rect x="6" y="8" width="16" height="12" {_stroke(1.5)}/>'
            f'<path d="M6 12h16M6 16h16M11 12v8" {_stroke(1)}/>'
        )
    return ""


def _marker_box(cx: float, h: float, sign: str) -> str:
    """The small mark at the foot of a sub-process."""
    return f'<rect x="{number(cx - 7)}" y="{number(h - 17)}" width="14" height="14" {_stroke(1.5)}/>{sign}'


def _activity_body(step_type: str, w: float, h: float) -> str:
    line = 4 if step_type == "call_activity" else 2
    cx = w / 2
    body = (
        f'<rect x="{number(line / 2)}" y="{number(line / 2)}" width="{number(w - line)}" height="{number(h - line)}" '
        f'rx="10" {_stroke(line)}/>{_task_sign(step_type)}'
    )
    if step_type == "transaction":
        body += (
            f'<rect x="5" y="5" width="{number(w - 10)}" height="{number(h - 10)}" rx="7" {_stroke(1.5)}/>'
        )
    if step_type in ("sub_process", "call_activity", "transaction"):
        body += _marker_box(cx, h, f'<path d="M{number(cx - 4)} {number(h - 10)}h8M{number(cx)} {number(h - 14)}v8" {_stroke(1.5)}/>')
    if step_type == "adhoc_sub_process":
        body += f'<path d="M{number(cx - 8)} {number(h - 9)}q4-6 8 0t8 0" {_stroke(2)}/>'
    return body


def _trigger_mark(trigger: str, cx: float, cy: float, m: float, throwing: bool) -> str:
    """The marker inside an event's rings for what it waits for: an envelope (`message`, filled when the event ends the
    flow, which sends it), a clock (`timer`) or a page of lines (`condition`). Empty for any other word."""
    if trigger == "message":
        top, bottom = cy - m * 0.68, cy + m * 0.68
        if throwing:
            return (
                f'<rect x="{number(cx - m)}" y="{number(top)}" width="{number(m * 2)}" height="{number(bottom - top)}" fill="{INK}"/>'
                f'<path d="M{number(cx - m)} {number(top + 0.5)}L{number(cx)} {number(cy + m * 0.1)}L{number(cx + m)} {number(top + 0.5)}" '
                'fill="none" stroke="#fff" stroke-width="1.2"/>'
            )
        return (
            f'<rect x="{number(cx - m)}" y="{number(top)}" width="{number(m * 2)}" height="{number(bottom - top)}" {_stroke(1.2)}/>'
            f'<path d="M{number(cx - m)} {number(top)}L{number(cx)} {number(cy + m * 0.15)}L{number(cx + m)} {number(top)}" {_stroke(1.2)}/>'
        )
    if trigger == "timer":
        return (
            f'<circle cx="{number(cx)}" cy="{number(cy)}" r="{number(m * 1.05)}" {_stroke(1.2)}/>'
            f'<path d="M{number(cx)} {number(cy - m * 0.75)}V{number(cy)}L{number(cx + m * 0.55)} {number(cy + m * 0.3)}" {_stroke(1.2)}/>'
        )
    if trigger == "condition":
        return (
            f'<rect x="{number(cx - m * 0.75)}" y="{number(cy - m)}" width="{number(m * 1.5)}" height="{number(m * 2)}" {_stroke(1.2)}/>'
            f'<path d="M{number(cx - m * 0.4)} {number(cy - m * 0.5)}h{number(m * 0.8)}M{number(cx - m * 0.4)} {number(cy)}h{number(m * 0.8)}'
            f'M{number(cx - m * 0.4)} {number(cy + m * 0.5)}h{number(m * 0.8)}" {_stroke(1)}/>'
        )
    return ""


def shape_body(step_type: str, width: float, height: float, trigger: str = "none") -> str:
    """The markup of one element at its size, to be placed inside a drawing; an event carries the marker of its `trigger`."""
    w, h = max(10, width), max(10, height)
    cx, cy = w / 2, h / 2
    radius = min(w, h) / 2
    d = min(w, h) * 0.18

    def circle(r: float, line: float) -> str:
        return f'<circle cx="{number(cx)}" cy="{number(cy)}" r="{number(r)}" {_stroke(line)}/>'

    diamond = (
        f'<polygon points="{number(cx)},1 {number(w - 1)},{number(cy)} {number(cx)},{number(h - 1)} 1,{number(cy)}" '
        f"{_stroke()}/>"
    )
    if step_type in ACTIVITIES:
        return _activity_body(step_type, w, h)
    mark = min(w, h) * 0.25
    if step_type == "start_event":
        return circle(radius - 1.5, 2) + _trigger_mark(trigger, cx, cy, mark, False)
    if step_type == "intermediate_event":
        return circle(radius - 1, 1.5) + circle(radius - 4, 1.5) + _trigger_mark(trigger, cx, cy, mark, False)
    if step_type == "end_event":
        return circle(radius - 2.5, 4) + _trigger_mark(trigger, cx, cy, mark, True)
    if step_type == "exclusive_gateway":
        return (
            f'{diamond}<path d="M{number(cx - d)} {number(cy - d)}L{number(cx + d)} {number(cy + d)}'
            f'M{number(cx + d)} {number(cy - d)}L{number(cx - d)} {number(cy + d)}" {_stroke(3)}/>'
        )
    if step_type == "parallel_gateway":
        return (
            f'{diamond}<path d="M{number(cx - d * 1.4)} {number(cy)}h{number(d * 2.8)}'
            f'M{number(cx)} {number(cy - d * 1.4)}v{number(d * 2.8)}" {_stroke(3)}/>'
        )
    if step_type == "inclusive_gateway":
        return diamond + circle(d * 1.2, 2.5)
    if step_type == "event_based_gateway":
        points = " ".join(
            f"{number(cx + d * math.sin(i * 2 * math.pi / 5))},{number(cy - d * math.cos(i * 2 * math.pi / 5))}"
            for i in range(5)
        )
        return diamond + circle(d * 1.7, 1) + circle(d * 1.35, 1) + f'<polygon points="{points}" {_stroke(1.2)}/>'
    if step_type == "complex_gateway":
        e = d * 0.9
        return (
            f'{diamond}<path d="M{number(cx - d * 1.4)} {number(cy)}h{number(d * 2.8)}'
            f'M{number(cx)} {number(cy - d * 1.4)}v{number(d * 2.8)}'
            f'M{number(cx - e)} {number(cy - e)}L{number(cx + e)} {number(cy + e)}'
            f'M{number(cx + e)} {number(cy - e)}L{number(cx - e)} {number(cy + e)}" {_stroke(2)}/>'
        )
    if step_type == "data_object":
        fold = min(w, h) * 0.3
        return (
            f'<path d="M1 1H{number(w - fold)}L{number(w - 1)} {number(fold)}V{number(h - 1)}H1Z" {_stroke(1.5)}/>'
            f'<path d="M{number(w - fold)} 1V{number(fold)}H{number(w - 1)}" {_stroke(1.5)}/>'
        )
    return f'<path d="M14 1H1V{number(h - 1)}H14" {_stroke(1.5)}/>'


#: The corners of the lightning bolt, in units of a tenth of the event's smaller side.
_BOLT = ((-0.46, -1.38), (-1.23, 0.31), (-0.31, 0.15), (-0.77, 1.38), (1.08, -0.46), (0.15, -0.31), (0.62, -1.38))


def _boundary_mark(symbol: str, cx: float, cy: float, d: float) -> str:
    """The mark inside an error boundary event's rings: `cross`, `bolt` or `exclamation` (a cross for any other word)."""
    if symbol == "bolt":
        corners = "L".join(f"{number(cx + d * x)} {number(cy + d * y)}" for x, y in _BOLT)
        return f'<path d="M{corners}Z" {_stroke(1.2)}/>'
    if symbol == "exclamation":
        return (
            f'<path d="M{number(cx)} {number(cy - d * 1.4)}V{number(cy + d * 0.3)}" {_stroke(2.2)}/>'
            f'<circle cx="{number(cx)}" cy="{number(cy + d * 1.1)}" r="{number(d * 0.4)}" fill="{INK}"/>'
        )
    e = d * 1.15
    return (
        f'<path d="M{number(cx - e)} {number(cy - e)}L{number(cx + e)} {number(cy + e)}'
        f'M{number(cx + e)} {number(cy - e)}L{number(cx - e)} {number(cy + e)}" {_stroke(2.2)}/>'
    )


def error_boundary_body(width: float, height: float, symbol: str = "cross") -> str:
    """The markup of an error boundary event: a filled double circle, so the activity's border does not show through,
    with the workflow's mark (`symbol`) inside."""
    w, h = max(10, width), max(10, height)
    cx, cy = w / 2, h / 2
    radius = min(w, h) / 2
    d = min(w, h) * 0.18
    return (
        f'<circle cx="{number(cx)}" cy="{number(cy)}" r="{number(radius - 1)}" fill="#ffffff" stroke="{INK}" '
        f'stroke-width="1.5"/><circle cx="{number(cx)}" cy="{number(cy)}" r="{number(radius - 4)}" {_stroke(1)}/>'
        f'{_boundary_mark(symbol, cx, cy, d)}'
    )


def _document(width: float, height: float, body: str) -> str:
    """Markup as an SVG document of its own."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {number(width)} {number(height)}" '
        f'width="{number(width)}" height="{number(height)}">{body}</svg>'
    )


def error_boundary_svg(width: float, height: float, symbol: str = "cross") -> str:
    """An error boundary event as an SVG document of its own."""
    w, h = max(10, width), max(10, height)
    return _document(w, h, error_boundary_body(w, h, symbol))


def shape_svg(step_type: str, width: float, height: float, trigger: str = "none") -> str:
    """One element as an SVG document of its own; an event carries the marker of its `trigger`."""
    w, h = max(10, width), max(10, height)
    return _document(w, h, shape_body(step_type, w, h, trigger))


@dataclass(frozen=True)
class LabelBlock:
    """Where a label goes when it is not in the middle of its element, relative to the element."""

    x: float
    y: float
    width: float
    height: float
    align: str


def label_of(step_type: str, name: str, width: float, height: float) -> tuple[list[str], LabelBlock | None]:
    """The lines of an element's label, and their block when it is not the element's middle. No name, no lines."""
    if not name:
        return [], None
    inside = math.floor((width - 12) / CHAR_WIDTH)
    if step_type in ACTIVITIES:
        across = math.floor((width - 2 * ACTIVITY_TEXT_INSET) / CHAR_WIDTH)
        return wrap_label(name, across, max(1, math.floor((height - 40) / LINE_HEIGHT))), None
    if step_type == "annotation":
        lines = wrap_label(name, inside, max(1, math.floor((height - 8) / LINE_HEIGHT)))
        return lines, LabelBlock(8, 4, width - 10, height - 8, "left")
    lines = wrap_label(name, math.floor(BELOW_WIDTH / CHAR_WIDTH), BELOW_LINES)
    return lines, LabelBlock((width - BELOW_WIDTH) / 2, height + 2, BELOW_WIDTH, len(lines) * LINE_HEIGHT, "center")


def other_title(tag: str, name: str) -> str:
    """What a shape that is not a step is called: its name, else its element's kind in words."""
    if name:
        return name
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", tag).lower()
    return words[:1].upper() + words[1:]
