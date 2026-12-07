"""
Module: modules.architecture.diagram_text_parser

Reads the diagram text format (`diagram_text_syntax`) into a `Document`.

Responsibilities:
- Split the text into lines, check its size, and read each line into a `Line` with the column of every problem.
- Check what can be known without the database: attribute names and values, indentation, a handle defined once and used
  only where it is defined, a record named once.
- Report every problem found (not only the first) so a person can fix a text in one pass.

Design decisions:
- Pure and total: any string parses to a result, never an exception; a line that cannot be read is reported and skipped,
  and the rest are still read.
- A transition's label is the rest of the line after a lone colon, because event, guard and action are free text.
- Limits are checked first (`MAX_CHARS`, `MAX_LINES`, `MAX_LINE_CHARS`), so a hostile text costs one scan.

Dependencies: `diagram_text_syntax`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.modules.architecture.diagram_text_syntax import (
    ATTACH_POINTS,
    BLOCK,
    CHOICE_ATTRIBUTES,
    ESCAPES,
    HEADER_OPTIONS,
    INDENT,
    MARKER_KINDS,
    STATE,
    TEXT_ATTRIBUTES,
    Document,
    Line,
    Ref,
    has_forbidden_character,
    parse_ref,
)

#: The most characters, lines and characters in one line a text may have.
MAX_CHARS = 500_000
MAX_LINES = 5_000
MAX_LINE_CHARS = 60_000
#: The most vertices one `bends=` may give.
MAX_BENDS = 50


@dataclass(frozen=True)
class Issue:
    """A problem in the text.

    Attributes:
        line: The 1-based line, or 0 for the text as a whole.
        column: The 1-based column of the problem, or 0 when it is the whole line.
        message: The sentence shown.
        severity: `error` stops the apply; `warning` is shown in the preview.
    """

    line: int
    column: int
    message: str
    severity: str = "error"


@dataclass
class ParseResult:
    """What reading a text gave: the document (complete only when there are no errors) and the problems."""

    document: Document
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Whether no error was found."""
        return not any(i.severity == "error" for i in self.issues)


class _LineError(Exception):
    """A problem in one line, raised inside the line reader and turned into an `Issue`."""

    def __init__(self, column: int, message: str) -> None:
        super().__init__(message)
        self.column = column
        self.message = message


class _Scanner:
    """A cursor over one line's text after its indentation, with columns counted from the line's start."""

    def __init__(self, text: str, offset: int) -> None:
        self.text = text
        self.pos = 0
        self.offset = offset

    @property
    def column(self) -> int:
        """The 1-based column of the next character after any space."""
        self.skip_space()
        return self.offset + self.pos + 1

    def skip_space(self) -> None:
        """Moves past spaces."""
        while self.pos < len(self.text) and self.text[self.pos] == " ":
            self.pos += 1

    @property
    def done(self) -> bool:
        """Whether nothing but space is left."""
        self.skip_space()
        return self.pos >= len(self.text)

    def peek(self) -> str:
        """The next character after any space, or an empty string at the end."""
        self.skip_space()
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def word(self) -> str:
        """The next run of characters up to a space."""
        self.skip_space()
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] != " ":
            self.pos += 1
        return self.text[start:self.pos]

    def quoted(self) -> str:
        """A quoted string at the cursor, unescaped.

        Raises:
            _LineError: When it is not closed or uses an unknown escape.
        """
        start_column = self.column
        assert self.text[self.pos] == '"'
        self.pos += 1
        out: list[str] = []
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == '"':
                self.pos += 1
                return "".join(out)
            if char == "\\":
                if self.pos + 1 >= len(self.text) or self.text[self.pos + 1] not in ESCAPES:
                    raise _LineError(self.column, "An escape in quoted text is \\\\, \\\", \\n, \\r or \\t.")
                out.append(ESCAPES[self.text[self.pos + 1]])
                self.pos += 2
                continue
            out.append(char)
            self.pos += 1
        raise _LineError(start_column, "Quoted text is not closed.")

    def bracketed(self) -> str:
        """A bracketed name at the cursor, unescaped.

        Raises:
            _LineError: When it is not closed.
        """
        start_column = self.column
        assert self.text[self.pos] == "["
        self.pos += 1
        out: list[str] = []
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "]":
                self.pos += 1
                return "".join(out)
            if char == "\\" and self.pos + 1 < len(self.text) and self.text[self.pos + 1] in (*"\\]", "n", "r", "t"):
                out.append({"n": "\n", "r": "\r", "t": "\t"}.get(self.text[self.pos + 1], self.text[self.pos + 1]))
                self.pos += 2
                continue
            out.append(char)
            self.pos += 1
        raise _LineError(start_column, "A name in brackets is not closed.")

    def rest(self) -> str:
        """Everything left, trimmed."""
        value = self.text[self.pos:].strip()
        self.pos = len(self.text)
        return value


def _value(scanner: _Scanner) -> str:
    """An attribute's value: quoted text, or one bare word."""
    scanner.skip_space()
    if scanner.pos < len(scanner.text) and scanner.text[scanner.pos] == '"':
        return scanner.quoted()
    word = scanner.word()
    if not word:
        raise _LineError(scanner.column, "A value is missing after the equals sign.")
    return word


def _ref(token: str, column: int, what: str) -> Ref:
    ref = parse_ref(token)
    if ref is None:
        raise _LineError(column, f"{what} must be a record code such as ELM-001, or a new record such as +name.")
    return ref


_LINE_START = "The start of a line"


def _attribute(scanner: _Scanner) -> tuple[str, str, int] | None:
    """The next `key=value` as `(key, value, column)`, or `None` when the next word is not an attribute."""
    scanner.skip_space()
    start = scanner.pos
    column = scanner.column
    word = scanner.word()
    key, equals, _rest = word.partition("=")
    if not equals or not key or not (key[0].isalpha() and all(c.isalnum() or c == "-" for c in key)):
        scanner.pos = start
        return None
    scanner.pos = start + len(key) + 1
    return key, _value(scanner), column


def _route(value: str, column: int) -> tuple[str, str]:
    first, comma, second = value.partition(",")
    if not comma or any(part not in (*ATTACH_POINTS, "auto") for part in (first, second)):
        raise _LineError(
            column, "A route gives two ends, each top, right, bottom, left, top_right, bottom_right, bottom_left, top_left or auto: via=right,left.",
        )
    return first, second


def _bends(value: str, column: int) -> tuple[tuple[float, float], ...]:
    points: list[tuple[float, float]] = []
    for part in value.split(";") if value else []:
        x, colon, y = part.partition(":")
        try:
            if not colon:
                raise ValueError
            point = (float(x), float(y))
        except ValueError:
            raise _LineError(column, "A vertex is x:y, and several are separated by semicolons: bends=120:40;200:40.") from None
        if not all(abs(c) <= 1_000_000 for c in point) or any(c != c for c in point):
            raise _LineError(column, "A vertex must be a finite coordinate.")
        points.append(point)
    if len(points) > MAX_BENDS:
        raise _LineError(column, f"A line can have at most {MAX_BENDS} vertices.")
    return tuple(points)


def _apply_attribute(line: Line, key: str, value: str, column: int) -> None:
    """Stores one attribute on the line, or raises for an unknown name or a value outside its set."""
    if line.kind != "note" and key == "to":
        raise _LineError(column, "Only a note has to=.")
    if key in line.values or (key == "via" and line.via is not None) or (key == "bends" and line.bends is not None):
        raise _LineError(column, f"{key}= is given twice.")
    if key in TEXT_ATTRIBUTES.get(line.kind, ()):
        if has_forbidden_character(value):
            raise _LineError(column, "Text cannot hold a control character.")
        line.values[key] = value
    elif key in CHOICE_ATTRIBUTES.get(line.kind, {}):
        allowed = CHOICE_ATTRIBUTES[line.kind][key]
        if value not in allowed:
            raise _LineError(column, f"{key} is one of {', '.join(allowed)}.")
        line.values[key] = value
    elif key == "via" and line.kind in ("connection", "transition"):
        line.via = _route(value, column)
    elif key == "bends" and line.kind in ("connection", "transition"):
        line.bends = _bends(value, column)
    elif key == "parent" and line.kind == "element":
        line.parent_ref = _ref(value, column, "parent=")
    elif key == "to" and line.kind == "note":
        parts = [p for p in value.split(",") if p]
        line.targets = tuple(_ref(p, column, "to=") for p in parts)
    else:
        raise _LineError(column, f"{key}= is not an attribute of this line.")


def _attributes(scanner: _Scanner, line: Line, *, stop_at_colon: bool = False) -> None:
    """Reads `key=value` attributes to the end of the line (or to a lone colon)."""
    while not scanner.done:
        if stop_at_colon and scanner.peek() == ":":
            return
        found = _attribute(scanner)
        if found is None:
            raise _LineError(scanner.column, f"Unexpected text '{scanner.word()}'; an attribute is written key=value.")
        _apply_attribute(line, *found)


def _read_label(rest: str, offset: int) -> tuple[str, str, str]:
    """A transition's label (`event [guard] / action`) as its three parts; `offset` is the column before `rest`."""
    column = offset + 1
    scanner = _Scanner(rest, offset)
    event = guard = action = ""
    scanner.skip_space()
    if scanner.pos < len(scanner.text) and scanner.text[scanner.pos] == '"':
        event = scanner.quoted()
    else:
        start = scanner.pos
        while scanner.pos < len(scanner.text) and scanner.text[scanner.pos] not in "[/":
            scanner.pos += 1
        event = scanner.text[start:scanner.pos].strip()
    scanner.skip_space()
    if scanner.pos < len(scanner.text) and scanner.text[scanner.pos] == "[":
        guard = scanner.bracketed()
        scanner.skip_space()
    if scanner.pos < len(scanner.text) and scanner.text[scanner.pos] == "/":
        scanner.pos += 1
        scanner.skip_space()
        if scanner.pos < len(scanner.text) and scanner.text[scanner.pos] == '"':
            action = scanner.quoted()
            if not scanner.done:
                raise _LineError(scanner.column, "Nothing can follow the action.")
        else:
            action = scanner.rest()
    elif not scanner.done:
        raise _LineError(scanner.column, "After the event and the guard comes a slash and the action.")
    for part in (event, guard, action):
        if has_forbidden_character(part):
            raise _LineError(column, "Text cannot hold a control character.")
    return event, guard, action


def _read_name_and_type(scanner: _Scanner, line: Line) -> None:
    """Reads the optional `"name"`, `[type]` and `!flag` after an element's or state's reference."""
    while not scanner.done:
        char = scanner.peek()
        if char == '"':
            if line.name is not None or line.type_name is not None:
                raise _LineError(scanner.column, "The name comes first, once.")
            line.name = scanner.quoted()
            if has_forbidden_character(line.name):
                raise _LineError(scanner.column, "Text cannot hold a control character.")
        elif char == "[":
            if line.type_name is not None:
                raise _LineError(scanner.column, "A line has one type.")
            line.type_name = scanner.bracketed()
        elif char == "!":
            column = scanner.column
            flag = scanner.word()[1:]
            if flag not in ("locked", "shared"):
                raise _LineError(column, "A flag is !locked or !shared.")
            line.flags = line.flags | {flag}
        else:
            return


def _read_note(scanner: _Scanner, number: int) -> Line:
    line = Line(number=number, kind="note")
    _attributes(scanner, line)
    return line


def _read_element(first: str, scanner: _Scanner, number: int, depth: int, column: int) -> Line:
    line = Line(number=number, kind="element", depth=depth, ref=_ref(first, column, _LINE_START))
    _read_name_and_type(scanner, line)
    _attributes(scanner, line)
    if line.flags:
        if line.name is not None and line.flags & {"locked"}:
            raise _LineError(column, "A !locked line has only its code.")
        return line
    if line.bare:
        return line
    if line.name is None or not line.name.strip():
        raise _LineError(column, "An element needs a name in quotes.")
    if not line.type_name or not line.type_name.strip():
        raise _LineError(column, "An element needs a type in square brackets.")
    return line


def _read_connection(first: str, scanner: _Scanner, number: int, column: int) -> Line:
    line = Line(number=number, kind="connection", ref=_ref(first[:-1], column, "The start of a connection line, before its colon,"))
    source_column = scanner.column
    source = scanner.word()
    arrow_column = scanner.column
    if scanner.word() != "->":
        raise _LineError(arrow_column, "A connection joins two elements written SOURCE -> TARGET.")
    target_column = scanner.column
    target = scanner.word()
    line.source, line.target = _ref(source, source_column, "The source"), _ref(target, target_column, "The target")
    if scanner.peek() == "[":
        line.type_name = scanner.bracketed()
    _attributes(scanner, line)
    if not line.type_name or not line.type_name.strip():
        raise _LineError(column, "A connection needs a type in square brackets.")
    return line


def _read_state(first: str, scanner: _Scanner, number: int, depth: int, column: int) -> Line:
    line = Line(number=number, kind="state", depth=depth, ref=_ref(first, column, _LINE_START))
    _read_name_and_type(scanner, line)
    if line.type_name is not None and line.type_name not in (*MARKER_KINDS, "state"):
        raise _LineError(column, "A state is [state], [initial], [final] or [choice].")
    if line.type_name == "state":
        line.type_name = None
    _attributes(scanner, line)
    if line.flags:
        raise _LineError(column, "A state has no flags.")
    if line.bare:
        return line
    if line.name is None and (line.type_name is None or not line.ref or not line.ref.is_new):
        raise _LineError(column, "A state needs a name in quotes.")
    if line.name is not None and not line.name.strip():
        raise _LineError(column, "A state needs a name.")
    return line


def _read_transition(first: str, scanner: _Scanner, number: int, column: int) -> Line:
    line = Line(number=number, kind="transition", source=_ref(first, column, "The source"))
    arrow_column = scanner.column
    if scanner.word() != "->":
        raise _LineError(arrow_column, "A transition is written SOURCE -> TARGET.")
    target_column = scanner.column
    line.target = _ref(scanner.word(), target_column, "The target")
    _attributes(scanner, line, stop_at_colon=True)
    if scanner.peek() == ":":
        scanner.skip_space()
        scanner.pos += 1
        line.event, line.guard, line.action = _read_label(scanner.text[scanner.pos:], scanner.offset + scanner.pos)
    return line


def _read_line(kind: str, raw: str, number: int) -> Line | None:
    """The line the text at `number` is, or `None` for a blank or comment line.

    Raises:
        _LineError: When the line cannot be read.
    """
    stripped = raw.lstrip(" ")
    if not stripped.strip() or stripped.startswith("#"):
        return None
    if stripped.startswith("\t"):
        raise _LineError(1, "Indent with spaces, two to a level.")
    indent = len(raw) - len(stripped)
    if indent % len(INDENT):
        raise _LineError(1, "Indent two spaces for each level.")
    depth = indent // len(INDENT)
    scanner = _Scanner(stripped.rstrip(), indent)
    column = scanner.column
    first = scanner.word()
    if first == "note":
        if depth:
            raise _LineError(column, "A note is not nested.")
        return _read_note(scanner, number)
    if kind == BLOCK:
        if first.endswith(":"):
            if depth:
                raise _LineError(column, "A connection is not nested.")
            return _read_connection(first, scanner, number, column)
        return _read_element(first, scanner, number, depth, column)
    save = scanner.pos
    if scanner.word() == "->":
        if depth:
            raise _LineError(column, "A transition is not nested.")
        scanner.pos = save
        return _read_transition(first, scanner, number, column)
    scanner.pos = save
    return _read_state(first, scanner, number, depth, column)


def _read_header(raw: str) -> tuple[str, dict[str, str]]:
    """The diagram kind and header options of the first line.

    Raises:
        _LineError: When the first line is not `@diagram block|state` with known options.
    """
    scanner = _Scanner(raw.strip(), 0)
    if scanner.word() != "@diagram":
        raise _LineError(1, "The text starts with @diagram block or @diagram state.")
    kind_column = scanner.column
    kind = scanner.word()
    if kind not in (BLOCK, STATE):
        raise _LineError(kind_column, "The diagram is block or state.")
    options: dict[str, str] = {}
    while not scanner.done:
        found = _attribute(scanner)
        if found is None:
            raise _LineError(scanner.column, "A setting is written key=value.")
        key, value, column = found
        allowed = HEADER_OPTIONS[kind]
        if key not in allowed:
            raise _LineError(column, f"A {kind} diagram has the settings {', '.join(allowed)}.")
        if value not in allowed[key]:
            raise _LineError(column, f"{key} is one of {', '.join(allowed[key])}.")
        if key in options:
            raise _LineError(column, f"{key}= is given twice.")
        options[key] = value
    return kind, options


def _link_nesting(document: Document, issues: list[Issue]) -> None:
    """Sets each element and state line's `parent` from its indentation, and reports a level skipped or nested under a
    line that cannot hold it."""
    stack: list[int] = []
    for index, line in enumerate(document.lines):
        if line.kind not in ("element", "state"):
            stack.clear()
            continue
        if line.depth > len(stack):
            issues.append(Issue(line.number, 1, "A line is nested one level under the line above it."))
            line.depth = len(stack)
        del stack[line.depth:]
        if stack:
            above = document.lines[stack[-1]]
            if above.flags:
                issues.append(Issue(line.number, 1, "A !locked or !shared line holds nothing."))
            line.parent = stack[-1]
            if line.parent_ref is not None:
                issues.append(Issue(line.number, 1, "A nested line takes its parent from where it stands, not from parent=."))
        stack.append(index)


def _check_references(document: Document, issues: list[Issue]) -> None:
    """Checks a record is named once, a handle is defined once and a handle used is defined."""
    defined: dict[str, int] = {}
    named: dict[str, int] = {}
    for line in document.lines:
        if line.ref is None or line.kind not in ("element", "state", "connection"):
            continue
        key = line.ref.key
        if key is None:
            continue
        pool = defined if line.ref.is_new else named
        if key in pool:
            issues.append(Issue(line.number, 1, f"{line.ref.text} is already on line {pool[key]}."))
        else:
            pool[key] = line.number
    for line in document.lines:
        references = [line.source, line.target, line.parent_ref, *line.targets]
        for ref in references:
            if ref is not None and ref.is_new and (ref.key is None or ref.key not in defined):
                issues.append(Issue(line.number, 1, f"{ref.text} is not defined by a line of its own."))


def parse_text(text: str) -> ParseResult:
    """Reads a text.

    Args:
        text: The text of a diagram.

    Returns:
        The document and every problem found. The document holds the lines that could be read.
    """
    issues: list[Issue] = []
    if len(text) > MAX_CHARS:
        return ParseResult(Document(BLOCK), [Issue(0, 0, f"The text is longer than {MAX_CHARS:,} characters.")])
    raw_lines = text.replace("\r\n", "\n").split("\n")
    if len(raw_lines) > MAX_LINES:
        return ParseResult(Document(BLOCK), [Issue(0, 0, f"The text has more than {MAX_LINES:,} lines.")])
    first_index = next((i for i, raw in enumerate(raw_lines) if raw.strip() and not raw.lstrip().startswith("#")), None)
    if first_index is None:
        return ParseResult(Document(BLOCK), [Issue(1, 1, "The text starts with @diagram block or @diagram state.")])
    try:
        kind, options = _read_header(raw_lines[first_index])
    except _LineError as error:
        return ParseResult(Document(BLOCK), [Issue(first_index + 1, error.column, error.message)])
    document = Document(kind, options)
    for index in range(first_index + 1, len(raw_lines)):
        raw, number = raw_lines[index], index + 1
        if len(raw) > MAX_LINE_CHARS:
            issues.append(Issue(number, 0, f"A line is longer than {MAX_LINE_CHARS:,} characters."))
            continue
        try:
            line = _read_line(kind, raw, number)
        except _LineError as error:
            issues.append(Issue(number, error.column, error.message))
            continue
        if line is not None:
            document.lines.append(line)
    _link_nesting(document, issues)
    _check_references(document, issues)
    return ParseResult(document, sorted(issues, key=lambda i: (i.line, i.column)))
