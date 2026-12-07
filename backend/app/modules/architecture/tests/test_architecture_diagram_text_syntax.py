"""Tests for the diagram text format: the parser and the writer, with no database.

Covers `parse(write(document)) == document` for every kind of line, the escaping of any stored text, the problems the parser
reports (with line and column), the size limits, and that a hostile or malformed text never raises."""

from __future__ import annotations

import random
import string

import pytest

from app.modules.architecture.diagram_text_parser import MAX_CHARS, MAX_LINES, parse_text
from app.modules.architecture.diagram_text_syntax import (
    BLOCK,
    STATE,
    Document,
    Line,
    Ref,
    transition_label,
    write_document,
)

BLOCK_TEXT = '''@diagram block detail=on hops=off names=off shape=straight
# comments are not kept
ELM-001 "Gateway" [Service] note="Edge" desc="Line one\\nline \\"two\\""
  ELM-002 "Router" [Software]
ELM-003 "Cloud" [System] parent=ELM-009
ACME-ELM-004 "Shared" [Service] !shared
ELM-007 !locked
+store "Telemetry store" [Database]
CON-004: ELM-001 -> ELM-002 [REST API] name="Uplink" protocol="HTTPS" src-port="eth0" dst-port="in" via=right,auto bends=1:2;3.5:4 shape=curved
+: ELM-002 -> +store [SQL]
note title="Why" text="Because" tone=info align=center size=automatic to=ELM-001,CON-004,+store
'''

STATE_TEXT = '''@diagram state hops=on shape=spline
+start "Initial" [initial] label="Power on" label-at=above
STE-001 "Idle" entry="init()" exit="done()" do="poll" desc="Waiting"
  STE-003 "Waiting"
    STE-004 "Deep"
+choice [choice]
+start -> STE-001
STE-001 -> STE-002 via=right,left bends=10:20 shape=default : start [ready] / log
STE-001 -> STE-001 : "a/b" [x\\]y] / "q"
STE-002 -> STE-001 desc="Back" : / only
note title="Hint" to=STE-001,+choice
'''


def _round_trip(text: str) -> Document:
    first = parse_text(text)
    assert first.ok, first.issues
    again = parse_text(write_document(first.document))
    assert again.ok, again.issues
    assert again.document.same(first.document)
    assert write_document(again.document) == write_document(first.document)
    return first.document


def test_a_block_text_round_trips() -> None:
    document = _round_trip(BLOCK_TEXT)
    assert document.kind == BLOCK
    assert document.options == {"detail": "on", "hops": "off", "names": "off", "shape": "straight"}
    gateway, router = document.lines[0], document.lines[1]
    assert (gateway.name, gateway.type_name, gateway.values["note"]) == ("Gateway", "Service", "Edge")
    assert gateway.values["desc"] == 'Line one\nline "two"'
    assert router.depth == 1 and router.parent == 0
    assert document.lines[2].parent_ref == Ref(code="ELM-009")
    assert document.lines[3].flags == {"shared"} and document.lines[4].flags == {"locked"}
    connection = next(line for line in document.lines if line.kind == "connection")
    assert connection.via == ("right", "auto") and connection.bends == ((1.0, 2.0), (3.5, 4.0))
    assert connection.values["src-port"] == "eth0" and connection.values["shape"] == "curved"
    note = document.lines[-1]
    assert [t.text for t in note.targets] == ["ELM-001", "CON-004", "+store"]


def test_a_state_text_round_trips() -> None:
    document = _round_trip(STATE_TEXT)
    assert document.kind == STATE
    by_code = {line.ref.text: line for line in document.lines if line.kind == "state" and line.ref}
    assert by_code["STE-004"].depth == 2 and document.lines[by_code["STE-004"].parent or 0].ref == Ref(code="STE-003")
    assert by_code["+start"].type_name == "initial" and by_code["+start"].values["label-at"] == "above"
    assert by_code["+choice"].name is None
    transitions = [line for line in document.lines if line.kind == "transition"]
    assert (transitions[1].event, transitions[1].guard, transitions[1].action) == ("start", "ready", "log")
    assert (transitions[2].event, transitions[2].guard, transitions[2].action) == ("a/b", "x]y", "q")
    assert (transitions[3].event, transitions[3].guard, transitions[3].action) == ("", "", "only")
    assert transitions[1].values["shape"] == "default"


def test_the_writer_gives_one_canonical_form() -> None:
    first = parse_text(BLOCK_TEXT).document
    text = write_document(first)
    assert text.splitlines()[0] == "@diagram block detail=on hops=off names=off shape=straight"
    assert "# comments" not in text
    assert text.endswith("\n")


@pytest.mark.parametrize("seed", range(20))
def test_any_text_value_survives_quoting(seed: int) -> None:
    rng = random.Random(seed)
    alphabet = string.printable.replace("\x0b", "").replace("\x0c", "") + 'é€"\\ \n\t'
    value = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 80)))
    event, guard, action = value, value[::-1], value[: len(value) // 2]
    line = Line(
        number=0, kind="transition", source=Ref(code="STE-001"), target=Ref(code="STE-002"), event=event, guard=guard,
        action=action, values={"desc": value},
    )
    text = write_document(Document(STATE, {}, [line]))
    parsed = parse_text(text)
    assert parsed.ok, (value, parsed.issues)
    got = parsed.document.lines[0]
    assert (got.event, got.guard, got.action, got.values.get("desc", "")) == (event, guard, action, value)


def test_a_label_with_every_part_and_none() -> None:
    assert transition_label("start", "ready", "log") == "start [ready] / log"
    assert transition_label("", "", "") == ""
    assert transition_label("", "g", "") == "[g]"
    assert transition_label("a b", "", "x") == "a b / x"
    assert transition_label('say "hi"', "", "") == '"say \\"hi\\""'


@pytest.mark.parametrize(
    ("text", "line", "marker", "fragment"),
    [
        ("", 1, "", "@diagram"),
        ('ELM-001 "A" [T]\n', 1, "ELM-001", "@diagram"),
        ("@diagram flow\n", 1, "flow", "block or state"),
        ("@diagram block colour=red\n", 1, "colour", "settings"),
        ("@diagram block hops=maybe\n", 1, "hops", "one of on, off"),
        ('@diagram block\nELM-001 "A"\n', 2, "ELM-001", "needs a type"),
        ("@diagram block\nELM-001 [T]\n", 2, "ELM-001", "needs a name"),
        ('@diagram block\nELM-001 "A" [T] colour=red\n', 2, "colour", "not an attribute"),
        ('@diagram block\nELM-001 "A" [T] note="x" note="y"\n', 2, 'note="y"', "twice"),
        ("@diagram block\nnot a line\n", 2, "not", "start of a line"),
        ('@diagram block\nELM-001 "unclosed [T]\n', 2, '"unclosed', "not closed"),
        ('@diagram block\nELM-001 "A\\q" [T]\n', 2, "\\q", "escape"),
        ('@diagram block\n   ELM-001 "A" [T]\n', 2, "   ", "two spaces"),
        ('@diagram block\n\tELM-001 "A" [T]\n', 2, "\t", "spaces"),
        ('@diagram block\n    ELM-001 "A" [T]\n', 2, "    ELM", "one level"),
        ("@diagram block\nCON-001: ELM-001 -> ELM-002\n", 2, "CON-001", "needs a type"),
        ("@diagram block\nCON-001: ELM-001 => ELM-002 [T]\n", 2, "=>", "SOURCE -> TARGET"),
        ("@diagram block\nCON-001: ELM-001 -> ELM-002 [T] via=sideways,left\n", 2, "via", "route gives two ends"),
        ("@diagram block\nCON-001: ELM-001 -> ELM-002 [T] bends=1;2\n", 2, "bends", "x:y"),
        ('@diagram block\n+a "A" [T]\n+a "B" [T]\n', 3, "+a", "already on line 2"),
        ('@diagram block\nELM-001 "A" [T]\nELM-001 "B" [T]\n', 3, "ELM-001", "already on line 2"),
        ('@diagram block\nELM-001 "A" [T] parent=+nope\n', 2, "", "not defined"),
        ('@diagram block\n  ELM-001 "A" [T]\n', 2, "  ELM", "one level"),
        ('@diagram state\nSTE-001 "A" [weird]\n', 2, "STE-001", "[state], [initial]"),
        ("@diagram state\nSTE-001 -> STE-002 : a [b\n", 2, "[b", "not closed"),
        ("@diagram state\n  STE-001 -> STE-002\n", 2, "STE-001", "not nested"),
        ('@diagram state\nnote text="x" to=+q\n', 2, "", "not defined"),
    ],
)
def test_a_problem_is_reported_with_its_line_and_column(text: str, line: int, marker: str, fragment: str) -> None:
    result = parse_text(text)
    assert not result.ok
    match = [i for i in result.issues if i.line == line and fragment in i.message]
    assert match, result.issues
    if marker:
        column = text.split("\n")[line - 1].index(marker) + 1
        if marker.startswith((" ", "\t")) and fragment != "one level":
            column = 1
        assert any(i.column == column for i in match), (column, [(i.line, i.column, i.message) for i in match])


def test_every_problem_is_reported_not_only_the_first() -> None:
    result = parse_text('@diagram block\nELM-001 "A"\nbad line\nELM-002 "B" [T] colour=red\n')
    assert [i.line for i in result.issues] == [2, 3, 4]


def test_a_line_that_cannot_be_read_does_not_stop_the_rest() -> None:
    result = parse_text('@diagram block\nbad line\nELM-002 "B" [T]\n')
    assert [line.ref.text for line in result.document.lines if line.ref] == ["ELM-002"]


def test_limits_are_checked_before_reading() -> None:
    assert "characters" in parse_text("x" * (MAX_CHARS + 1)).issues[0].message
    assert "lines" in parse_text("\n" * (MAX_LINES + 1)).issues[0].message
    long_line = '@diagram block\nELM-001 "A" [T] desc="' + "x" * 61_000 + '"\n'
    assert "longer" in parse_text(long_line).issues[0].message


def test_forbidden_control_characters_are_refused() -> None:
    result = parse_text('@diagram block\nELM-001 "A\x01" [T]\n')
    assert not result.ok


def test_comments_blank_lines_and_windows_line_ends_are_accepted() -> None:
    result = parse_text('# first\r\n\r\n@diagram state\r\n# note\r\n\r\nSTE-001 "A"\r\n')
    assert result.ok and [line.ref.text for line in result.document.lines if line.ref] == ["STE-001"]


@pytest.mark.parametrize("seed", range(30))
def test_random_text_never_raises(seed: int) -> None:
    rng = random.Random(seed)
    pieces = [
        "@diagram block", "@diagram state", "ELM-001", '"x"', "[T]", "->", ":", "+a", "+", "note", "to=", "via=", "bends=", "\\", '"',
        "[", "]", " ", "  ", "\t", "\n", "#", "=", "!locked",
    ]
    text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 120)))
    parse_text(text)
    parse_text("@diagram block\n" + text)
    parse_text("@diagram state\n" + text)
