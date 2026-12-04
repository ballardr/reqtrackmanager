"""
Module: modules.architecture.mermaid_import_state

Reads a Mermaid `stateDiagram-v2` (or `stateDiagram`) into the lines of a state machine diagram text: new states, markers,
transitions and notes.

Responsibilities:
- Read state declarations (`state "Name" as id`, `state id`), composite states (`state id { … }`), a choice
  (`<<choice>>`), descriptions (`id : text`, with `entry /`, `exit /` and `do /` kept as the state's actions), transitions
  (`a --> b : event [guard] / action`), start and end marks (`[*]`, one of each per block) and notes (`note left of id`, as one
  line or a block).
- Report every other statement (styles, classes, concurrency separators, clicks, scale) and every adjustment (a fork or join
  read as a plain state, markup removed, record codes not kept).
- Produce `Line`s with `+handle` references for the diagram text writer; nothing is stored here.

Design decisions:
- A start or end mark belongs to the block it is written in, as in Mermaid, so each composite state gets its own initial and
  final marker lines.
- A state first named in a transition or note is declared there (Mermaid does the same), and its name is its id.
- A transition label is read as the text format reads it (`event [guard] / action`): the action follows a slash set apart by
  space, so an event such as `on/off` stays one event.
- Scans use anchored patterns over statements of bounded length, so a hostile source cannot cost more than one pass.

Dependencies: `mermaid_import_common`, `diagram_text_syntax`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.modules.architecture.diagram_text_syntax import Line, Ref
from app.modules.architecture.mermaid_import_common import (
    Converted,
    Handles,
    Report,
    Statement,
    decode_label,
    drop_inline_code,
)

_ID = r"\w+(?:-\w+)*"
_END = r"\[\*\]"
_CLASS = re.compile(r":::\w[\w-]*")
_DECLARE = re.compile(rf'state\s+"(?P<name>[^"]*)"\s+as\s+(?P<id>{_ID})\s*(?P<open>\{{)?')
_STEREOTYPE = re.compile(rf"state\s+(?P<id>{_ID})\s*<<(?P<kind>\w+)>>")
_PLAIN = re.compile(rf"state\s+(?P<id>{_ID})\s*(?P<open>\{{)?")
_TRANSITION = re.compile(rf"(?P<a>{_END}|{_ID})(?::::\w[\w-]*)?\s*-->\s*(?P<b>{_END}|{_ID})(?::::\w[\w-]*)?\s*(?::\s*(?P<label>.*))?")
_NOTE_LINE = re.compile(rf"note\s+(?P<side>left|right)\s+of\s+(?P<id>{_ID})\s*:\s*(?P<text>.*)", re.IGNORECASE)
_NOTE_OPEN = re.compile(rf"note\s+(?P<side>left|right)\s+of\s+(?P<id>{_ID})", re.IGNORECASE)
_DESCRIPTION = re.compile(rf"(?P<id>{_ID})(?::::\w[\w-]*)?\s*:\s*(?P<text>.*)")
_ACTION = re.compile(r"(?P<kind>entry|exit|do)\s*/\s*(?P<text>.*)", re.IGNORECASE)
_ACTION_SPLIT = re.compile(r"(?:^|\s)/(?:\s|$)")
_UNSUPPORTED_WORDS = {
    "style": "A style is not imported.", "classdef": "A class definition is not imported.", "class": "A class assignment is not imported.",
    "click": "A click action is not imported.", "scale": "A scale is not imported.", "hide": "A display option is not imported.",
    "acctitle": "Accessibility text is not imported.", "accdescr": "Accessibility text is not imported.", "link": "A link is not imported.",
    "callback": "A click action is not imported.",
}


@dataclass
class _State:
    """A state, marker or composite: its text, where it is and what it holds."""

    key: str
    line: int
    kind: str | None = None
    name: str | None = None
    parent: str | None = None
    actions: dict[str, str] = field(default_factory=dict)
    description: list[str] = field(default_factory=list)


@dataclass
class _Note:
    target: str
    text: list[str]


def _split_label(label: str) -> tuple[str, str, str]:
    """A transition's `event [guard] / action` as its three parts (each empty when absent)."""
    parts = _ACTION_SPLIT.split(label, maxsplit=1)
    head, action = parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""
    opening = head.find("[")
    if opening >= 0 and head.endswith("]"):
        return head[:opening].strip(), head[opening + 1:-1].strip(), action
    return head, "", action


class _Machine:
    """The states, transitions and notes read so far, and the blocks open at this point of the source."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.states: dict[str, _State] = {}
        self.transitions: list[tuple[str, str, str, int]] = []
        self.notes: list[_Note] = []
        self.open: list[str] = []

    @property
    def scope(self) -> str | None:
        """The composite state being written, `None` at the top level."""
        return self.open[-1] if self.open else None

    def state(self, key: str, line: int) -> _State:
        """The state with this id, declared on first mention inside the open block."""
        found = self.states.get(key)
        if found is None:
            found = self.states[key] = _State(key, line, parent=self.scope)
        return found

    def end_of(self, token: str, as_source: bool, line: int) -> str:
        """The key a transition's end names: a state's id, or this block's start (source) or end (target) marker."""
        if token != "[*]":
            return self.state(token, line).key
        key = f"[*]{'start' if as_source else 'end'}:{self.scope or ''}"
        if key not in self.states:
            self.states[key] = _State(key, line, kind="initial" if as_source else "final", parent=self.scope)
        return key

    def describe(self, key: str, text: str, line: int) -> None:
        """Adds a description line to a state: an `entry /`, `exit /` or `do /` line sets that action, any other is text."""
        state = self.state(key, line)
        action = _ACTION.fullmatch(text.strip())
        if action is not None:
            state.actions[action.group("kind").lower()] = action.group("text").strip()
        elif text.strip():
            state.description.append(text.strip())

    def declare(self, key: str, name: str | None, line: int, statement: str) -> _State:
        """Declares a state with a display name, read as plain text."""
        state = self.state(key, line)
        if name is not None:
            rows = decode_label(name, self.report, line)
            state.name = drop_inline_code(rows[0], self.report, line, statement) if rows else None
        return state


def _read_statement(machine: _Machine, statement: Statement, note: _Note | None) -> _Note | None:
    """Reads one statement; returns the note block it opens (or the one still open), `None` when no note block is open."""
    text, line, report = statement.text, statement.line, machine.report
    if note is not None:
        if re.fullmatch(r"end\s+note", text, re.IGNORECASE):
            machine.notes.append(note)
            return None
        note.text.extend(decode_label(text, report, line))
        return note
    word = re.match(r"\w+", text)
    head = word.group(0).lower() if word else ""
    if text == "}":
        if machine.open:
            machine.open.pop()
        else:
            report.unsupported(line, text, "A closing brace without a composite state is not imported.")
    elif text == "--":
        report.unsupported(line, text, "A concurrency separator (--) is not imported: the regions are read as one block.")
    elif head == "direction":
        pass
    elif head in _UNSUPPORTED_WORDS:
        report.unsupported(line, text, _UNSUPPORTED_WORDS[head])
    elif (declared := _DECLARE.fullmatch(text)) is not None:
        state = machine.declare(declared.group("id"), declared.group("name"), line, text)
        if declared.group("open"):
            machine.open.append(state.key)
    elif (stereotype := _STEREOTYPE.fullmatch(text)) is not None:
        state = machine.state(stereotype.group("id"), line)
        kind = stereotype.group("kind").lower()
        if kind == "choice":
            state.kind = "choice"
        else:
            report.unsupported(line, text, f"A {kind} is imported as an ordinary state: the {kind} outline is not imported.")
    elif (plain := _PLAIN.fullmatch(text)) is not None:
        state = machine.state(plain.group("id"), line)
        if plain.group("open"):
            machine.open.append(state.key)
    elif (move := _TRANSITION.fullmatch(text)) is not None:
        _read_transition(machine, move, line, text)
    elif (single := _NOTE_LINE.fullmatch(text)) is not None:
        machine.notes.append(_Note(machine.state(single.group("id"), line).key, decode_label(single.group("text"), report, line)))
    elif (opened := _NOTE_OPEN.fullmatch(text)) is not None:
        return _Note(machine.state(opened.group("id"), line).key, [])
    elif re.fullmatch(rf"{_ID}{_CLASS.pattern}", text):
        key = text.split(":::", 1)[0]
        machine.state(key, line)
        report.unsupported(line, text, f"The class of state {key} is not imported.")
    elif (described := _DESCRIPTION.fullmatch(text)) is not None:
        machine.describe(described.group("id"), "\n".join(decode_label(described.group("text"), report, line)), line)
    elif re.fullmatch(_ID, text):
        machine.state(text, line)
    else:
        report.unsupported(line, text, "This statement is not a state diagram statement the importer reads, so it is not imported.")
    return None


def _read_transition(machine: _Machine, move: re.Match[str], line: int, text: str) -> None:
    """Reads `a --> b : label`, with `[*]` as this block's start or end."""
    if ":::" in text:
        machine.report.unsupported(line, text, "A class on a state in a transition is not imported.")
    source, target = move.group("a"), move.group("b")
    if source == "[*]" and target == "[*]":
        machine.report.unsupported(line, text, "A transition from the start mark to the end mark is not imported.")
        return
    label = " ".join(decode_label(move.group("label") or "", machine.report, line))
    machine.transitions.append((machine.end_of(source, True, line), machine.end_of(target, False, line), label, line))


def _tree(machine: _Machine) -> list[tuple[_State, int]]:
    """The states in document order as `(state, depth)`: each top-level state, then what it holds, in first-mention order."""
    children: dict[str | None, list[_State]] = {}
    for state in machine.states.values():
        children.setdefault(state.parent, []).append(state)
    out: list[tuple[_State, int]] = []

    def walk(parent: str | None, depth: int) -> None:
        for state in children.get(parent, []):
            out.append((state, depth))
            walk(state.key, depth + 1)

    walk(None, 0)
    return out


def convert_state_diagram(statements: Sequence[Statement], report: Report, handles: Handles) -> Converted:
    """Reads the statements after a `stateDiagram` header into state machine text lines.

    Args:
        statements: The statements after the header.
        report: Receives every finding.
        handles: Allocates the `+handle` of each new record.

    Returns:
        The lines (states with their nesting, then transitions, then notes) and the counts.
    """
    machine = _Machine(report)
    note: _Note | None = None
    for statement in statements:
        note = _read_statement(machine, statement, note)
    if note is not None:
        machine.notes.append(note)
        report.unsupported(statements[-1].line, "note", "A note block is not closed with end note; the lines read so far are kept.")

    keys: dict[str, str] = {}
    lines: list[Line] = []
    counts = {"state": 0, "transition": 0, "note": 0}
    for state, depth in _tree(machine):
        marker = state.kind in ("initial", "final", "choice")
        keys[state.key] = handles.make({"initial": "start", "final": "end"}.get(state.kind or "", state.key))
        values = {k: v for k, v in (("entry", state.actions.get("entry", "")), ("exit", state.actions.get("exit", "")),
                                    ("do", state.actions.get("do", "")), ("desc", "\n".join(state.description))) if v}
        lines.append(Line(
            number=0, kind="state", depth=depth, ref=Ref(handle=keys[state.key]), name=None if marker else (state.name or state.key),
            type_name=state.kind if marker else None, values=values,
        ))
        counts["state"] += 1
    for source, target, label, _line in machine.transitions:
        event, guard, action = _split_label(label)
        lines.append(Line(
            number=0, kind="transition", source=Ref(handle=keys[source]), target=Ref(handle=keys[target]), event=event, guard=guard,
            action=action,
        ))
        counts["transition"] += 1
    for item in machine.notes:
        text = "\n".join(item.text)
        if text.strip():
            lines.append(Line(number=0, kind="note", values={"text": text}, targets=(Ref(handle=keys[item.target]),)))
            counts["note"] += 1
    return Converted("state", lines, report.findings, counts)
