"""
Module: modules.architecture.mermaid_import_flow

Reads a Mermaid `flowchart` (or `graph`) into the lines of a block diagram text: one new element per node or subgraph and one
new connection per arrow.

Responsibilities:
- Read the statements of the subset that carries content: node declarations in every outline, arrows (solid, thick, dotted,
  reversed, two-way, with end marks), arrow labels in both forms, chains (`A --> B --> C`), groups (`A & B --> C`) and
  subgraphs (nested, with a title).
- Report every other statement (styles, classes, links, accessibility text, invisible links, extended node properties) and
  every adjustment (outlines, line styles, markup and record codes not kept).
- Produce `Line`s with `+handle` references for the diagram text writer; nothing is stored here.

Design decisions:
- A node's outline, an arrow's style and the layout direction are drawing choices, not content: the person chooses the one
  element type and connection type for the import, and Auto arrange places the boxes. The outline and style are reported once.
- A subgraph is an element that holds the nodes written inside it (indentation in the text, the element's parent in the model).
  A node belongs to the first subgraph that mentions it.
- A statement is read completely before any of it is kept, so a statement that cannot be read leaves no half of it behind.
- An arrow label that ends in a connection type's name (the Mermaid export writes `Type · protocol`) gives that type and the
  protocol; any other label is the connection's name.
- Scans are linear and every statement has a length limit, so a hostile source cannot cost more than one pass.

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
    document_order,
    drop_code,
)

_ID = re.compile(r"\w+(?:-\w+)*")
_CLASS = re.compile(r":::\w[\w-]*")
_SHAPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("(((", (")))",)), ("((", ("))",)), ("([", ("])",)), ("(", (")",)), ("[[", ("]]",)), ("[(", (")]",)),
    ("[/", ("/]", "\\]")), ("[\\", ("\\]", "/]")), ("[", ("]",)), ("{{", ("}}",)), ("{", ("}",)), (">", ("]",)),
)
_THICK = re.compile(r"[xo<]?==+[=xo>]")
_DOTTED = re.compile(r"[xo<]?-?\.+-[xo>]?")
_INVISIBLE = re.compile(r"~~~+")
_TEXT_START = re.compile(r"[xo<]?(?:--|==|-\.)(?=\s)")
_TEXT_END = re.compile(r"\s(?:[xo<]?--+[-xo>]|[xo<]?==+[=xo>]|[xo<]?-?\.+-[xo>]?)(?=\s|\||$)")
_EDGE_ID = re.compile(r"\w+@(?=[-=<xo~.])")
_DETAIL = re.compile(r"(?P<type>.+?)(?: ×\d+)?(?: · (?P<protocol>.+))?")
#: Statements that carry styling, behaviour or accessibility text and are not imported.
_UNSUPPORTED_WORDS = {
    "style": "A style is not imported.", "classdef": "A class definition is not imported.", "class": "A class assignment is not imported.",
    "linkstyle": "A link style is not imported.", "click": "A click action is not imported.", "callback": "A click action is not imported.",
    "href": "A link is not imported.", "acctitle": "Accessibility text is not imported.", "accdescr": "Accessibility text is not imported.",
    "interpolate": "A style is not imported.",
}
_STYLE_MESSAGE = "Line styles (dotted, thick), end marks and two-way arrowheads are not imported: a connection runs from its source to its target."
_SHAPE_MESSAGE = "Node outlines are not imported: every node becomes an element of the chosen type."


class _Unreadable(Exception):
    """A statement that cannot be read, with the reason shown for it."""


@dataclass
class _Arrow:
    """One arrow between two groups of nodes."""

    reverse: bool = False
    label: str = ""
    styled: bool = False
    invisible: bool = False


@dataclass
class _Node:
    """A node or subgraph: its id, the label lines (`None` until one is written), its line and the subgraph it is in."""

    key: str
    line: int
    label: list[str] | None = None
    parent: str | None = None
    group: bool = False


@dataclass
class _Edge:
    source: str
    target: str
    label: str
    line: int


@dataclass
class _Statement:
    """What one statement declares, kept only once the whole statement has been read."""

    nodes: list[tuple[str, list[str] | None]] = field(default_factory=list)
    edges: list[tuple[str, str, _Arrow]] = field(default_factory=list)
    outline: bool = False
    flags: list[str] = field(default_factory=list)


class _Scan:
    """A cursor over one statement."""

    def __init__(self, text: str) -> None:
        self.text, self.pos = text, 0

    def skip(self) -> None:
        """Moves past whitespace."""
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    @property
    def done(self) -> bool:
        """Whether only whitespace is left."""
        self.skip()
        return self.pos >= len(self.text)

    def starts(self, token: str) -> bool:
        """Whether the text at the cursor starts with `token`."""
        return self.text.startswith(token, self.pos)


def _read_text(scan: _Scan, closers: tuple[str, ...]) -> str:
    """The text inside a node's brackets up to its closing mark; double quotes let the text hold the mark.

    Raises:
        _Unreadable: When the closing mark is missing.
    """
    scan.skip()
    if scan.starts('"'):
        end = scan.text.find('"', scan.pos + 1)
        if end < 0:
            raise _Unreadable("A quoted label is not closed.")
        text, scan.pos = scan.text[scan.pos + 1:end], end + 1
        scan.skip()
        closer = next((c for c in closers if scan.starts(c)), None)
        if closer is None:
            raise _Unreadable("A node is not closed after its quoted label.")
        scan.pos += len(closer)
        return text
    found = [(scan.text.find(c, scan.pos), c) for c in closers]
    found = [(i, c) for i, c in found if i >= 0]
    if not found:
        raise _Unreadable("A node's brackets are not closed.")
    index, closer = min(found)
    text, scan.pos = scan.text[scan.pos:index], index + len(closer)
    return text


def _read_node(scan: _Scan, parsed: _Statement, report: Report, line: int, source: str) -> str:
    """Reads one node (`id`, then an optional outline with its label, a class and extended properties) and returns its id."""
    scan.skip()
    match = _ID.match(scan.text, scan.pos)
    if match is None:
        raise _Unreadable("A node id was expected.")
    key, scan.pos = match.group(0), match.end()
    label: list[str] | None = None
    if scan.starts("@{"):
        end = scan.text.find("}", scan.pos)
        if end < 0:
            raise _Unreadable("The properties of a node are not closed.")
        report.unsupported(line, source, f"The properties of node {key} (@{{ … }}) are not read; the node is named by its id.")
        scan.pos = end + 1
    else:
        for opener, closers in _SHAPES:
            if scan.starts(opener):
                scan.pos += len(opener)
                raw = _read_text(scan, closers)
                label = decode_label(raw, report, line)
                if opener not in ("[",):
                    parsed.outline = True
                break
    while scan.starts(":::"):
        cls = _CLASS.match(scan.text, scan.pos)
        if cls is None:
            raise _Unreadable("A class name was expected after the three colons.")
        report.unsupported(line, source, f"The class {cls.group(0)[3:]} of node {key} is not imported.")
        scan.pos = cls.end()
    parsed.nodes.append((key, label))
    return key


def _read_group(scan: _Scan, parsed: _Statement, report: Report, line: int, source: str) -> list[str]:
    """Reads nodes joined by `&`."""
    keys = [_read_node(scan, parsed, report, line, source)]
    while True:
        scan.skip()
        if not scan.starts("&"):
            return keys
        scan.pos += 1
        keys.append(_read_node(scan, parsed, report, line, source))


def _read_edge_label(scan: _Scan, arrow: _Arrow, report: Report, line: int) -> None:
    """Reads an optional `|label|` after an arrow into `arrow.label`."""
    scan.skip()
    if not scan.starts("|"):
        return
    scan.pos += 1
    scan.skip()
    if scan.starts('"'):
        end = scan.text.find('"', scan.pos + 1)
        if end < 0:
            raise _Unreadable("A quoted arrow label is not closed.")
        raw, scan.pos = scan.text[scan.pos + 1:end], end + 1
        scan.skip()
        if not scan.starts("|"):
            raise _Unreadable("An arrow label is not closed with a bar.")
        scan.pos += 1
    else:
        end = scan.text.find("|", scan.pos)
        if end < 0:
            raise _Unreadable("An arrow label is not closed with a bar.")
        raw, scan.pos = scan.text[scan.pos:end], end + 1
    arrow.label = "\n".join(decode_label(raw, report, line))


def _classify(token: str, arrow: _Arrow) -> None:
    """Sets what an arrow token (`<-.->`, `--o`, `==>`) says: its direction, and whether it carries a style to report."""
    start = token[0] if token[0] in "xo<" else ""
    end = token[-1] if token[-1] in ">xo" else ""
    arrow.reverse = start == "<" and end != ">"
    arrow.styled = (
        arrow.styled or "." in token or "=" in token or start in ("x", "o") or end in ("x", "o") or (start == "<" and end == ">")
    )


def _read_arrow(scan: _Scan, report: Report, line: int, source: str) -> _Arrow:
    """Reads an arrow, with its label, at the cursor.

    Raises:
        _Unreadable: When no arrow starts here.
    """
    scan.skip()
    edge_id = _EDGE_ID.match(scan.text, scan.pos)
    if edge_id is not None:
        report.unsupported(line, source, f"The edge id {edge_id.group(0)[:-1]} is not imported.")
        scan.pos = edge_id.end()
    arrow = _Arrow()
    invisible = _INVISIBLE.match(scan.text, scan.pos)
    if invisible is not None:
        scan.pos = invisible.end()
        arrow.invisible = True
        return arrow
    normal_end = _normal_link_end(scan.text, scan.pos)
    if normal_end is not None:
        _classify(scan.text[scan.pos:normal_end], arrow)
        scan.pos = normal_end
        _read_edge_label(scan, arrow, report, line)
        return arrow
    for pattern in (_THICK, _DOTTED):
        found = pattern.match(scan.text, scan.pos)
        if found is not None:
            scan.pos = found.end()
            _classify(found.group(0), arrow)
            _read_edge_label(scan, arrow, report, line)
            return arrow
    opening = _TEXT_START.match(scan.text, scan.pos)
    if opening is not None:
        end = _TEXT_END.search(scan.text, opening.end())
        if end is None:
            raise _Unreadable("An arrow with text is not closed by an arrow head.")
        arrow.label = "\n".join(decode_label(scan.text[opening.end():end.start()], report, line))
        _classify(opening.group(0) + scan.text[end.start() + 1:end.end()].rstrip(), arrow)
        scan.pos = end.end()
        return arrow
    raise _Unreadable("An arrow (such as -->) was expected.")


def _normal_link_end(text: str, pos: int) -> int | None:
    """Returns the end of a plain link (an optional `x`, `o` or `<` end mark, two or more dashes, then a head) at `pos`.

    It is a scan, not a pattern, so the dash run is read once and never backtracks over long input.

    Args:
        text: The statement text.
        pos: Where the link starts.

    Returns:
        The index after the link, or `None` when no plain link starts at `pos`.
    """
    start = pos + 1 if text[pos:pos + 1] in ("x", "o", "<") else pos
    end = start
    while text[end:end + 1] == "-":
        end += 1
    dashes = end - start
    if dashes < 2:
        return None
    if text[end:end + 1] in ("x", "o", ">"):
        return end + 1
    return end if dashes >= 3 else None


def _read_chain(statement: Statement, report: Report) -> _Statement:
    """Reads `A --> B & C --> D` into its nodes and arrows.

    Raises:
        _Unreadable: When the statement is not a node or a chain of nodes and arrows.
    """
    scan, parsed = _Scan(statement.text), _Statement()
    previous = _read_group(scan, parsed, report, statement.line, statement.text)
    while not scan.done:
        arrow = _read_arrow(scan, report, statement.line, statement.text)
        following = _read_group(scan, parsed, report, statement.line, statement.text)
        if arrow.invisible:
            report.unsupported(statement.line, statement.text, "An invisible link (~~~) only places boxes and is not imported.")
        else:
            parsed.edges += [(b, a, arrow) if arrow.reverse else (a, b, arrow) for a in previous for b in following]
        previous = following
    return parsed


def _subgraph(text: str) -> tuple[str, list[str]]:
    """The id and title lines of a `subgraph` statement (`subgraph id [Title]`, `subgraph Title` or `subgraph "Title"`)."""
    rest = text[len("subgraph"):].strip()
    opening = rest.find("[")
    if rest.endswith("]") and opening > 0 and not rest[:opening].strip().startswith('"') and " " not in rest[:opening].strip():
        return rest[:opening].strip(), [rest[opening + 1:-1].strip().strip('"')]
    plain = rest.strip('"')
    return plain, [plain]


class _Flow:
    """The nodes and edges read so far, and the subgraphs open at this point of the source."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.nodes: dict[str, _Node] = {}
        self.edges: list[_Edge] = []
        self.open: list[str] = []
        self.outline_at: Statement | None = None
        self.styled: Statement | None = None

    def node(self, key: str, line: int) -> _Node:
        """The node with this id, created on first mention and placed in the open subgraph if it has none yet."""
        node = self.nodes.get(key)
        if node is None:
            node = self.nodes[key] = _Node(key, line)
        if self.open and node.parent is None and key != self.open[-1] and not self._would_loop(key, self.open[-1]):
            node.parent = self.open[-1]
        return node

    def _would_loop(self, key: str, parent: str) -> bool:
        """Whether making `parent` the container of `key` would put a subgraph inside itself."""
        seen: set[str] = set()
        current: str | None = parent
        while current is not None and current not in seen:
            if current == key:
                return True
            seen.add(current)
            held = self.nodes.get(current)
            current = held.parent if held is not None else None
        return False

    def keep(self, parsed: _Statement, statement: Statement) -> None:
        """Adds a fully read statement."""
        for key, label in parsed.nodes:
            node = self.node(key, statement.line)
            if label is not None:
                node.label = label
        if parsed.outline and self.outline_at is None:
            self.outline_at = statement
        for source, target, arrow in parsed.edges:
            self.edges.append(_Edge(source, target, arrow.label, statement.line))
            if arrow.styled and self.styled is None:
                self.styled = statement


def _tree(flow: _Flow) -> list[tuple[_Node, int]]:
    """The nodes in document order as `(node, depth)`: each top-level node, then what it holds, in the order first mentioned."""
    return document_order(flow.nodes.values())


def _connection_attributes(label: str, connection_types: Sequence[str], default: str) -> tuple[str, dict[str, str]]:
    """The type and attributes an arrow's label gives: a closing `Type · protocol` row that names a type, the rest as the name."""
    rows = [row for row in label.split("\n") if row]
    type_name, values = default, {}
    if rows:
        detail = _DETAIL.fullmatch(rows[-1])
        known = {name.casefold(): name for name in connection_types}
        if detail is not None and detail.group("type").casefold() in known:
            type_name = known[detail.group("type").casefold()]
            if detail.group("protocol"):
                values["protocol"] = detail.group("protocol")
            rows = rows[:-1]
    if rows:
        values["name"] = " ".join(rows)
    return type_name, values


def convert_flowchart(
    statements: Sequence[Statement], report: Report, handles: Handles, element_type: str, connection_type: str,
    connection_types: Sequence[str],
) -> Converted:
    """Reads the statements after a `flowchart` header into block diagram text lines.

    Args:
        statements: The statements after the header.
        report: Receives every notice.
        handles: Allocates the `+handle` of each new record.
        element_type: The type name every new element takes.
        connection_type: The type name every new connection takes unless its label names another.
        connection_types: The names of the connection types the project may use, for reading a label's type.

    Returns:
        The lines (elements with their nesting, then connections) and the counts.
    """
    flow = _Flow(report)
    for statement in statements:
        word = re.match(r"\w+", statement.text)
        head = word.group(0).lower() if word else ""
        after = statement.text[word.end():word.end() + 1] if word else ""
        if head == "subgraph" and after in ("", " ", "\t"):
            key, title = _subgraph(statement.text)
            node = flow.node(key, statement.line)
            node.group, node.label = True, node.label or title
            flow.open.append(key)
        elif statement.text.lower() == "end":
            if flow.open:
                flow.open.pop()
            else:
                report.unsupported(statement.line, statement.text, "An end without a subgraph is not imported.")
        elif head == "direction" and after in (" ", "\t"):
            continue
        elif head in _UNSUPPORTED_WORDS and after in ("", " ", "\t", ":"):
            report.unsupported(statement.line, statement.text, _UNSUPPORTED_WORDS[head])
        else:
            try:
                flow.keep(_read_chain(statement, report), statement)
            except _Unreadable as problem:
                report.unsupported(statement.line, statement.text, f"{problem} The statement is not imported.")
    if flow.outline_at is not None:
        report.once("outline", flow.outline_at.line, flow.outline_at.text, _SHAPE_MESSAGE)
    if flow.styled is not None:
        report.once("style", flow.styled.line, flow.styled.text, _STYLE_MESSAGE)

    keys: dict[str, str] = {}
    lines: list[Line] = []
    counts = {"element": 0, "connection": 0}
    for node, depth in _tree(flow):
        keys[node.key] = handles.make(node.key)
        rows = drop_code(list(node.label), report, node.line, node.key) if node.label else []
        name = rows[0] if rows else node.key
        values = {"note": "\n".join(rows[1:])} if len(rows) > 1 else {}
        lines.append(Line(number=0, kind="element", depth=depth, ref=Ref(handle=keys[node.key]), name=name, type_name=element_type, values=values))
        counts["element"] += 1
    for edge in flow.edges:
        type_name, values = _connection_attributes(edge.label, connection_types, connection_type)
        lines.append(Line(
            number=0, kind="connection", ref=Ref(handle=""), source=Ref(handle=keys[edge.source]), target=Ref(handle=keys[edge.target]),
            type_name=type_name, values=values,
        ))
        counts["connection"] += 1
    return Converted("block", lines, report.notices, counts)
