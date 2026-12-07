"""
Module: modules.architecture.diagram_text_syntax

The line model of the diagram text format and its writer. The format is the text view of a block diagram or of a state
machine diagram: one line per element, connection, state, transition or note, with indentation for nesting.

Responsibilities:
- Define the document (`Document`) and its lines (`Line`) the parser produces, the planners compare and the writer prints.
- Escape and unescape quoted text, bracketed names and transition labels so any stored text round-trips.
- Write a document in its one canonical form (`write_document`).

Design decisions:
- Pure: no database, no framework, so the grammar is tested on its own and the writer cannot disagree with the parser
  (`parse(write(doc)) == doc` is a test).
- A line states a whole record: an omitted optional attribute means empty. Two exceptions, both layout: a line's `via`
  and `bends` (and a diagram header option) that are omitted leave the stored value unchanged, because a person who types
  a diagram rarely wants to reset where a line was drawn.
- A record is named by its code (`ELM-001`), by a handle that exists only in this text (`+store`) or by `+` alone. Another
  owner's record is named by its qualified code (`ACME-ELM-001`). A line with only a name is a record the person may read
  but not change: `!locked` (not readable) or `!shared` (another owner's).
- Text values are quoted; a backslash escapes a quote, a backslash, a line feed, a carriage return and a tab. Other control
  characters are refused.

Grammar (`#` starts a comment line, indentation is two spaces per level):

    @diagram block detail=on hops=off names=off shape=straight
    ELM-001 "Gateway" [Service] note="Edge" desc="..." parent=ELM-009
      ELM-002 "Router" [Software]
    +store "Telemetry store" [Database]
    CON-004: ELM-001 -> ELM-002 [REST API] name="Uplink" protocol="HTTPS" src-port="eth0" dst-port="in" via=right,left
    +: ELM-002 -> +store [SQL]
    note title="Why" text="..." tone=info align=left size=automatic to=ELM-001,CON-004

    @diagram state hops=off shape=straight
    +start "Initial" [initial] label="Power on" label-at=above
    STE-001 "Idle" entry="init" exit="" do=""
      STE-003 "Waiting"
    +start -> STE-001
    STE-001 -> STE-002 via=right,left : start [ready] / log

Dependencies: `enums` (the closed vocabularies a value may take).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.modules.architecture.enums import AttachPoint, LabelPosition, LineShape, NoteAlign, NoteSizeMode, NoteTone, StateKind

#: Spaces per nesting level.
INDENT = "  "

#: The diagram kinds the format describes.
BLOCK, STATE = "block", "state"

#: Which attributes each kind of line may carry (the keys of `Line.fields`).
TEXT_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "element": ("note", "desc"),
    "connection": ("name", "protocol", "src-port", "dst-port", "desc"),
    "note": ("title", "text"),
    "state": ("entry", "exit", "do", "label", "desc"),
    "transition": ("desc",),
}
#: Attributes whose value is one of a closed set, with the set.
CHOICE_ATTRIBUTES: dict[str, dict[str, tuple[str, ...]]] = {
    "connection": {"shape": (*(s.value for s in LineShape), "default")},
    "transition": {"shape": (*(s.value for s in LineShape), "default")},
    "note": {
        "tone": tuple(t.value for t in NoteTone), "align": tuple(a.value for a in NoteAlign),
        "size": tuple(m.value for m in NoteSizeMode),
    },
    "state": {"label-at": tuple(p.value for p in LabelPosition)},
}
#: Attributes that carry a route (`via`, `bends`) or references (`parent`, `to`).
ROUTE_ATTRIBUTES = ("via", "bends")
HEADER_OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    BLOCK: {"detail": ("on", "off"), "hops": ("on", "off"), "names": ("on", "off"), "shape": tuple(s.value for s in LineShape)},
    STATE: {"hops": ("on", "off"), "shape": tuple(s.value for s in LineShape)},
}
ATTACH_POINTS = tuple(p.value for p in AttachPoint)
STATE_KINDS = tuple(k.value for k in StateKind)
#: What a `[...]` after a state's name may say.
MARKER_KINDS = tuple(k.value for k in StateKind if k != StateKind.STATE)

_CODE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)?-\d+")
_HANDLE = re.compile(r"[A-Za-z0-9_]*")
ESCAPES = {"\\": "\\", '"': '"', "n": "\n", "r": "\r", "t": "\t"}
_PLAIN_LABEL_PART = re.compile(r"[^\[\]/\"\\\n\r\t#=]+")


@dataclass(frozen=True)
class Ref:
    """A reference to a record: a code, or a new record named by a handle (`+store`, or `+` alone).

    Attributes:
        code: The upper-case code (`ELM-001`, or `ACME-ELM-001` for another owner's record); `None` for a new record.
        handle: The handle of a new record, empty for `+` alone; `None` for an existing record.
    """

    code: str | None = None
    handle: str | None = None

    @property
    def is_new(self) -> bool:
        """Whether the reference is to a record the text creates."""
        return self.code is None

    @property
    def text(self) -> str:
        """The reference as written."""
        return self.code if self.code is not None else f"+{self.handle or ''}"

    @property
    def key(self) -> str | None:
        """What another line uses to name it: the code, or `+handle`; `None` for `+` alone (nothing can name it)."""
        if self.code is not None:
            return self.code
        return f"+{self.handle}" if self.handle else None


def parse_ref(token: str) -> Ref | None:
    """The reference a word is, or `None` when it is not one.

    Args:
        token: A word without surrounding space or a trailing colon.
    """
    if token.startswith("+"):
        return Ref(handle=token[1:]) if _HANDLE.fullmatch(token[1:]) else None
    return Ref(code=token.upper()) if _CODE.fullmatch(token) else None


@dataclass
class Line:
    """One line of the text (an element, connection, note, state or transition).

    Attributes:
        number: The 1-based line in the text (not part of equality).
        kind: `element`, `connection`, `note`, `state` or `transition`.
        depth: The nesting level of an element or state line (0 for the rest).
        parent: The line this one is nested in, by index into `Document.lines` (not part of equality; derived from depth).
        ref: The record the line is about (none for a note).
        name: The element's or state's name; `None` on a bare or `!locked` / `!shared` line.
        type_name: The element or connection type, or a state's marker kind (`initial`, `final`, `choice`).
        source / target: The two ends of a connection or transition.
        event / guard / action: A transition's label, each empty when absent.
        flags: `locked` or `shared`, the lines that cannot be changed.
        values: The text attributes (`note`, `desc`, `name`, ...), by key, unescaped; a key that is absent is empty.
        parent_ref: An explicit `parent=` (an element whose parent is not on the diagram).
        targets: A note's `to=` references.
        via: A route's two ends as attach-point names or `auto`, or `None` when the line leaves them unchanged.
        bends: A route's vertices, or `None` when the line leaves them unchanged.
    """

    number: int
    kind: str
    depth: int = 0
    parent: int | None = field(default=None, compare=False)
    ref: Ref | None = None
    name: str | None = None
    type_name: str | None = None
    source: Ref | None = None
    target: Ref | None = None
    event: str = ""
    guard: str = ""
    action: str = ""
    flags: frozenset[str] = frozenset()
    values: dict[str, str] = field(default_factory=dict)
    parent_ref: Ref | None = None
    targets: tuple[Ref, ...] = ()
    via: tuple[str, str] | None = None
    bends: tuple[tuple[float, float], ...] | None = None

    def same(self, other: Line) -> bool:
        """Whether two lines say the same thing, whatever their positions in the text."""
        return self._identity() == other._identity()

    def _identity(self) -> tuple[object, ...]:
        return (
            self.kind, self.depth, self.ref, self.name, self.type_name, self.source, self.target, self.event, self.guard,
            self.action, self.flags, tuple(sorted(self.values.items())), self.parent_ref, self.targets, self.via, self.bends,
        )

    @property
    def bare(self) -> bool:
        """Whether the line names an existing record and says nothing else about it."""
        return (
            self.kind in ("element", "state") and self.ref is not None and not self.ref.is_new and self.name is None
            and self.type_name is None and not self.flags and not self.values and self.parent_ref is None
        )


@dataclass
class Document:
    """The text as a whole: the diagram kind, its settings and its lines in order.

    Attributes:
        kind: `block` or `state`.
        options: The header settings the text gives (`detail`, `hops`, `names`, `shape`); one left out is unchanged.
        lines: The lines in order.
    """

    kind: str
    options: dict[str, str] = field(default_factory=dict)
    lines: list[Line] = field(default_factory=list)

    def same(self, other: Document) -> bool:
        """Whether two documents say the same thing."""
        return (
            self.kind == other.kind and self.options == other.options and len(self.lines) == len(other.lines)
            and all(a.same(b) for a, b in zip(self.lines, other.lines, strict=True))
        )


# --- Escaping --------------------------------------------------------------


def quote(value: str) -> str:
    """The value as a quoted string."""
    out = ['"']
    for char in value:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def has_forbidden_character(value: str) -> bool:
    """Whether the text holds a control character the format cannot carry (everything below space except tab, line
    feed and carriage return, and the delete character)."""
    return any((ord(c) < 32 and c not in "\t\n\r") or ord(c) == 127 for c in value)


def bracket(value: str) -> str:
    """The value as a bracketed name (`[Service]`), with `]`, a backslash and line breaks escaped."""
    out = ["["]
    for char in value:
        out.append({"\\": "\\\\", "]": "\\]", "\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(char, char))
    out.append("]")
    return "".join(out)


def route_via(first: str | None, second: str | None) -> str:
    """The `via=` value for two ends, `auto` for an end left automatic."""
    return f"{first or 'auto'},{second or 'auto'}"


def _number(value: float) -> str:
    return f"{value:g}"


def route_bends(points: tuple[tuple[float, float], ...]) -> str:
    """The `bends=` value for a route's vertices (`120:40;200:40`)."""
    return ";".join(f"{_number(x)}:{_number(y)}" for x, y in points)


# --- Writing ---------------------------------------------------------------


def _text_part(label: str) -> str:
    """A transition's event or action as written: bare when it is plain, else quoted."""
    if label and label == label.strip() and _PLAIN_LABEL_PART.fullmatch(label):
        return label
    return quote(label)


def transition_label(event: str, guard: str, action: str) -> str:
    """A transition's label (`start [ready] / log`), empty when all three parts are empty."""
    parts: list[str] = []
    if event:
        parts.append(_text_part(event))
    if guard:
        parts.append(bracket(guard))
    if action:
        parts.append("/ " + _text_part(action))
    return " ".join(parts)


def _attribute(key: str, value: str) -> str:
    return f"{key}={quote(value)}"


def _head(line: Line) -> str:
    """The part of a line before its attributes."""
    ref = line.ref.text if line.ref is not None else ""
    flags = "".join(f" !{flag}" for flag in sorted(line.flags))
    if line.kind == "connection":
        assert line.source is not None and line.target is not None
        return f"{ref}: {line.source.text} -> {line.target.text}" + (f" {bracket(line.type_name)}" if line.type_name else "")
    if line.kind == "transition":
        assert line.source is not None and line.target is not None
        return f"{line.source.text} -> {line.target.text}"
    if line.kind == "note":
        return "note"
    out = ref
    if line.name is not None:
        out += f" {quote(line.name)}"
    if line.type_name:
        out += f" {bracket(line.type_name)}"
    return out + flags


def write_line(line: Line) -> str:
    """One line as written, with its indentation and no newline."""
    pieces = [_head(line)]
    for key in (*TEXT_ATTRIBUTES.get(line.kind, ()),):
        if line.values.get(key):
            pieces.append(_attribute(key, line.values[key]))
    for key in ("shape", "tone", "align", "size", "label-at"):
        if line.values.get(key):
            pieces.append(f"{key}={line.values[key]}")
    if line.parent_ref is not None:
        pieces.append(f"parent={line.parent_ref.text}")
    if line.targets:
        pieces.append("to=" + ",".join(t.text for t in line.targets))
    if line.via is not None:
        pieces.append("via=" + route_via(*line.via))
    if line.bends is not None:
        pieces.append("bends=" + route_bends(line.bends))
    text = " ".join(pieces)
    if line.kind == "transition":
        label = transition_label(line.event, line.guard, line.action)
        if label:
            text += f" : {label}"
    return INDENT * line.depth + text


def write_document(document: Document) -> str:
    """The document in its canonical form: the header, then one line each, ending with a newline."""
    header = f"@diagram {document.kind}" + "".join(f" {key}={value}" for key, value in document.options.items())
    return "\n".join([header, *(write_line(line) for line in document.lines)]) + "\n"
