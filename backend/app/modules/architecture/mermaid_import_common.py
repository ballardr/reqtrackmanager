"""
Module: modules.architecture.mermaid_import_common

What the two Mermaid readers (flowchart and state diagram) share: the statements of a Mermaid source, the notices a
reading reports, label decoding, and the handles given to the records the text will create.

Responsibilities:
- Split a source into statements with their source line, dropping comments and reporting front matter and directives.
- Collect notices: each statement or part of one that is not imported (`unsupported`) and each change made to what was
  written (`adjusted`).
- Decode a Mermaid label (line breaks, markup, entities) into plain text.
- Allocate handles (`+name`) for new records that avoid the handles a text already uses.

Design decisions:
- Pure: no database, no framework, and nothing is evaluated. A Mermaid source is read as data with bounded scans, so a
  hostile source costs one pass and cannot run script or reach a runtime.
- Nothing is dropped silently: a reader reports every statement it does not read, and a change it makes to content (a code
  removed from a label, markup removed, a style not kept) once per kind, with the first line it happened on.

Dependencies: `diagram_text_syntax` (the line model the readers produce).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

from app.modules.architecture.diagram_text_syntax import Line

#: The most characters, lines and characters in one statement a Mermaid source may have.
MAX_SOURCE_CHARS = 200_000
MAX_SOURCE_LINES = 5_000
MAX_STATEMENT_CHARS = 10_000

#: The diagram kinds the importer reads, as a person reads them in a message.
SUPPORTED_KINDS = "flowchart (also written graph) and stateDiagram-v2"

UNSUPPORTED, ADJUSTED = "unsupported", "adjusted"

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"</?[A-Za-z][^<>]{0,200}>")
_ENTITY = re.compile(r"#([A-Za-z]+|\d{1,7});")
_NAMED_ENTITIES = {"quot": '"', "lt": "<", "gt": ">", "amp": "&", "nbsp": " ", "apos": "'"}
_ENDS_ENTITY = re.compile(r"#(?:[A-Za-z]+|\d{1,7})$")
#: How far back from a semicolon an entity code can start (`#` and up to eight characters), which keeps the scan linear.
_ENTITY_WINDOW = 9
_CODE_LINE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)?-\d+")


class _Nested(Protocol):
    """A node of a nesting: it has a key and the key of the node holding it (`None` at the top)."""

    key: str
    parent: str | None


_N = TypeVar("_N", bound=_Nested)


def document_order(nodes: Iterable[_N]) -> list[tuple[_N, int]]:
    """The nodes in document order as `(node, depth)`: each top-level node, then what it holds, in the order first mentioned.

    The walk keeps its own stack, so a source nested thousands of levels deep costs one pass and cannot exhaust the call
    stack.

    Args:
        nodes: Every node, in the order first mentioned; a node whose `parent` names no node is left out.

    Returns:
        Each reachable node with its depth (0 at the top).
    """
    children: dict[str | None, list[_N]] = {}
    for node in nodes:
        children.setdefault(node.parent, []).append(node)
    out: list[tuple[_N, int]] = []
    stack = [(node, 0) for node in reversed(children.get(None, []))]
    while stack:
        node, depth = stack.pop()
        out.append((node, depth))
        stack.extend((child, depth + 1) for child in reversed(children.get(node.key, [])))
    return out


class MermaidError(Exception):
    """A source that cannot be read at all (empty, too large, or a diagram kind the importer does not read)."""


@dataclass(frozen=True)
class Statement:
    """One statement of the source.

    Attributes:
        line: The 1-based line of the source it starts on.
        text: The statement without surrounding space or its trailing semicolon.
    """

    line: int
    text: str


@dataclass(frozen=True)
class Notice:
    """Something the reader did not import as written.

    Attributes:
        line: The 1-based source line.
        kind: `unsupported` (not imported) or `adjusted` (imported in a different form).
        statement: The statement, shortened.
        message: What happened, in a sentence.
    """

    line: int
    kind: str
    statement: str
    message: str


@dataclass
class Converted:
    """What reading a source gave.

    Attributes:
        kind: `block` or `state`.
        lines: The lines of the diagram text the source describes, in order.
        notices: Everything not imported as written.
        counts: How many records of each kind the lines create (`element`, `connection`, `state`, `transition`, `note`).
    """

    kind: str
    lines: list[Line] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


class Report:
    """Collects the notices of one reading."""

    def __init__(self) -> None:
        self.notices: list[Notice] = []
        self._once: set[str] = set()

    def add(self, kind: str, line: int, statement: str, message: str) -> None:
        """Records a notice."""
        self.notices.append(Notice(line, kind, shorten(statement), message))

    def unsupported(self, line: int, statement: str, message: str) -> None:
        """Records a statement, or part of one, that is not imported."""
        self.add(UNSUPPORTED, line, statement, message)

    def once(self, key: str, line: int, statement: str, message: str) -> None:
        """Records an adjustment once per kind, at its first occurrence."""
        if key not in self._once:
            self._once.add(key)
            self.add(ADJUSTED, line, statement, message)


def shorten(text: str, limit: int = 120) -> str:
    """The text on one line, cut with an ellipsis when it is longer than `limit` characters."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def split_statements(source: str, report: Report) -> list[Statement]:
    """Splits a source into statements.

    A line is a statement and a semicolon outside quotes ends one. A comment line (`%%`) is dropped; front matter and a
    `%%{ … }%%` directive are reported as not imported.

    Args:
        source: The Mermaid text.
        report: Receives the notices for front matter and directives.

    Returns:
        The statements in source order.

    Raises:
        MermaidError: When the source is empty or longer than the limits.
    """
    if len(source) > MAX_SOURCE_CHARS:
        raise MermaidError(f"The Mermaid text is longer than {MAX_SOURCE_CHARS:,} characters.")
    rows = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(rows) > MAX_SOURCE_LINES:
        raise MermaidError(f"The Mermaid text has more than {MAX_SOURCE_LINES:,} lines.")
    out: list[Statement] = []
    index = 0
    while index < len(rows) and not rows[index].strip():
        index += 1
    if index < len(rows) and rows[index].strip() == "---":
        closing = next((j for j in range(index + 1, len(rows)) if rows[j].strip() == "---"), None)
        if closing is None:
            raise MermaidError("The front matter at the start is not closed with a line of three dashes.")
        report.unsupported(index + 1, "---", "Front matter (a title or configuration) is not imported.")
        index = closing + 1
    for number in range(index, len(rows)):
        row = rows[number].strip()
        if not row or row.startswith("%%{"):
            if row:
                report.unsupported(number + 1, row, "A Mermaid directive is not imported.")
            continue
        if row.startswith("%%"):
            continue
        for part in _split_semicolons(row):
            if len(part) > MAX_STATEMENT_CHARS:
                report.unsupported(number + 1, part, f"A statement longer than {MAX_STATEMENT_CHARS:,} characters is not imported.")
            elif part:
                out.append(Statement(number + 1, part))
    if not out:
        raise MermaidError("Paste a Mermaid flowchart or state diagram.")
    return out


def _split_semicolons(row: str) -> list[str]:
    """The parts of a line between semicolons that are outside double quotes and do not end an entity code (`#35;`)."""
    parts: list[str] = []
    start, quoted = 0, False
    for position, char in enumerate(row):
        if char == '"':
            quoted = not quoted
        elif char == ";" and not quoted and not _ENDS_ENTITY.search(row, max(start, position - _ENTITY_WINDOW), position):
            parts.append(row[start:position].strip())
            start = position + 1
    parts.append(row[start:].strip())
    return parts


def decode_label(raw: str, report: Report, line: int) -> list[str]:
    """A Mermaid label as the lines of plain text it shows.

    Line breaks (`<br/>`) split lines, other HTML tags are removed (reported once), entity codes (`#quot;`, `#35;`) are
    decoded, and control characters become a space. A markdown string's backquotes are removed.

    Args:
        raw: The text between the node's brackets, without quotes.
        report: Receives the adjustment for removed markup.
        line: The source line, for the notice.

    Returns:
        The non-empty lines, each trimmed.
    """
    text = _BREAK.sub("\n", raw)
    if _TAG.search(text):
        report.once("markup", line, raw, "Text formatting in a label (bold, italic and other markup) is not kept.")
        text = _TAG.sub("", text)
    if len(text) > 1 and text.startswith("`") and text.endswith("`"):
        report.once("markup", line, raw, "Text formatting in a label (bold, italic and other markup) is not kept.")
        text = text[1:-1]
    text = _ENTITY.sub(_entity, text)
    text = _CONTROL.sub(" ", text)
    return [" ".join(row.split()) for row in text.split("\n") if row.strip()]


def _entity(match: re.Match[str]) -> str:
    """The character an entity code names, or the code unchanged when it names none."""
    body = match.group(1)
    if body.isdigit():
        code = int(body)
        return chr(code) if 32 <= code < 0x110000 and not 0xD800 <= code <= 0xDFFF else match.group(0)
    return _NAMED_ENTITIES.get(body.lower(), match.group(0))


def drop_code(rows: list[str], report: Report, line: int, statement: str) -> list[str]:
    """Removes the record code that heads a label written by the Mermaid export (`ELM-001`, then the name).

    A code is given by the system to each record the text creates, so one written in a label is not kept. A label that is only
    a code is left, because it then is the only text there is.
    """
    if len(rows) > 1 and _CODE_LINE.fullmatch(rows[0]):
        report.once("code", line, statement, "The record codes at the head of labels are not kept: new records are numbered by the system.")
        return rows[1:]
    return rows


def drop_inline_code(row: str, report: Report, line: int, statement: str) -> str:
    """Removes the record code that opens a one-line label (`STE-002 Running`), as `drop_code` does for a label of several
    lines. A label that is only a code is left."""
    head, _space, rest = row.partition(" ")
    if rest.strip() and _CODE_LINE.fullmatch(head):
        report.once("code", line, statement, "The record codes at the head of labels are not kept: new records are numbered by the system.")
        return rest.strip()
    return row


class Handles:
    """Allocates the handles of new records (`+name`), avoiding any already used by the text they will be added to."""

    def __init__(self, used: set[str]) -> None:
        self._used = {name.casefold() for name in used}

    def make(self, preferred: str) -> str:
        """A handle made from `preferred`: letters, digits and underscores, never empty, and unused so far."""
        base = re.sub(r"[^A-Za-z0-9_]", "_", preferred)[:40] or "n"
        name, number = base, 1
        while name.casefold() in self._used:
            number += 1
            name = f"{base}_{number}"
        self._used.add(name.casefold())
        return name


def handles_in(text: str) -> set[str]:
    """The handles a diagram text already uses (`+store` gives `store`), found without parsing it."""
    return set(re.findall(r"\+([A-Za-z0-9_]+)", text))
