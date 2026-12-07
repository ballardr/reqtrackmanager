"""Tests for the Mermaid import of a diagram: pasted Mermaid becomes lines of the diagram text format, never a stored record.

Covers the flowchart subset (outlines, arrows of every style and direction, labels, chains, groups, subgraphs), the state
diagram subset (blocks, start and end marks, descriptions, choices, notes, transitions), that every statement not read is listed
and every adjustment is reported once, hostile input, the refusals (another diagram kind, no type chosen, an unknown type, no
right), that the converted text passes the normal preview and apply, and that the Mermaid export of a diagram reads back. Every
route test builds its own organisation."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest

from app.modules.architecture.diagram_text_parser import parse_text
from app.modules.architecture.mermaid_import import convert_mermaid, merge_text
from app.modules.architecture.mermaid_import_common import MAX_SOURCE_LINES, MermaidError
from app.modules.architecture.tests._helpers import (
    add_member,
    make_connection,
    make_diagram,
    make_element,
    make_machine,
    place_all,
    project_base,
    setup,
)
from tests.conftest import auth_headers

TYPES = ["REST API", "Bus"]
REPO_ROOT = Path(__file__).resolve().parents[5]

#: Sources of the subset the importer reads. Mermaid itself accepts every one, so the subset is not wider than the language.
FLOWCHARTS = [
    "flowchart LR\n  A[Gateway] --> B(Router)\n  B -->|REST API| C{{Cloud}}\n  C -.-> D((Dot))\n  D ==> E[(Store)]\n",
    "graph TD\n  A --> B & C\n  B --- D\n  C --o D\n  D <--> A\n  A -- text --> E\n",
    "flowchart TB\n  subgraph one [Edge]\n    A --> B\n    subgraph two [Inner]\n      C\n    end\n  end\n  X --> one\n"
    "  style A fill:#f00\n  classDef k fill:#fff\n  class B k\n",
    'flowchart LR\n  A["Quoted (label) ; with <br/>break"] --> B["#quot;x#quot; #35;1"]\n  B --> C>Flag]\n  C --> D[/Slant/]\n',
]
STATE_DIAGRAMS = [
    "stateDiagram-v2\n  [*] --> Idle\n  Idle --> Running : go [ready] / spin\n  Running --> [*]\n",
    "stateDiagram-v2\n  state \"Run mode\" as Run {\n    [*] --> Fast\n    Fast --> [*]\n  }\n  [*] --> Run\n"
    "  Idle : entry / init\n  Idle : a description\n  state Pick <<choice>>\n  Run --> Pick\n  Pick --> Idle\n",
    "stateDiagram-v2\n  A --> B\n  note right of A : a note\n  note left of B\n    two\n    lines\n  end note\n  classDef k fill:#fff\n  class A k\n",
]


def _flow(source: str, draft: str = "@diagram block\n", connection_type: str | None = "REST API"):
    """The conversion of a flowchart, its merged text and notices."""
    converted = convert_mermaid(source, "block", draft, "Component", connection_type, TYPES)
    text, first = merge_text(draft, converted)
    return converted, text, first


def _state(source: str, draft: str = "@diagram state\n"):
    converted = convert_mermaid(source, "state", draft, None, None, [])
    text, first = merge_text(draft, converted)
    return converted, text, first


def _lines(text: str) -> list[str]:
    return [line for line in text.splitlines()[1:] if not line.startswith("#")]


def _reads(text: str) -> None:
    """The text passes the text parser without a problem."""
    result = parse_text(text)
    assert result.ok and not result.issues, [(i.line, i.message) for i in result.issues]


def _kinds(converted) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for notice in converted.notices:
        out.setdefault(notice.kind, []).append(notice.message)
    return out


# --- flowchart ------------------------------------------------------------


def test_a_flowchart_becomes_elements_and_connections_the_text_parser_reads():
    converted, text, first = _flow('flowchart LR\n  A[Gateway] --> B("Router<br/>edge unit")\n  B --> C\n')
    assert _lines(text) == [
        '+A "Gateway" [Component]',
        '+B "Router" [Component] note="edge unit"',
        '+C "C" [Component]',
        "+: +A -> +B [REST API]",
        "+: +B -> +C [REST API]",
    ]
    assert converted.counts == {"element": 3, "connection": 2} and first == 2
    _reads(text)


@pytest.mark.parametrize("node, name", [
    ("A[text]", "text"), ("A(text)", "text"), ("A([text])", "text"), ("A[[text]]", "text"), ("A[(text)]", "text"),
    ("A((text))", "text"), ("A(((text)))", "text"), ("A>text]", "text"), ("A{text}", "text"), ("A{{text}}", "text"),
    ("A[/text/]", "text"), ("A[\\text\\]", "text"), ("A[/text\\]", "text"), ('A["a ] b"]', "a ] b"), ('A("x (y)")', "x (y)"),
    ("A[Hello #quot;you#quot; #35;1]", 'Hello "you" #1'),
])
def test_every_node_outline_gives_an_element_named_by_its_label(node, name):
    converted, text, _ = _flow(f"flowchart TD\n  {node}\n")
    assert _lines(text)[0].startswith("+A ")
    parsed = parse_text(text).document.lines[0]
    assert parsed.name == name


@pytest.mark.parametrize("arrow", ["-->", "---", "--->", "-.->", "-.-", "==>", "===", "--o", "--x", "o--o", "x--x"])
def test_every_arrow_style_gives_one_connection_from_the_left_node_to_the_right_node(arrow):
    converted, text, _ = _flow(f"flowchart LR\n  A {arrow} B\n")
    assert _lines(text)[-1] == "+: +A -> +B [REST API]"
    assert converted.counts["connection"] == 1


@pytest.mark.parametrize("arrow", ["<---", "<-.-", "<==="])
def test_a_reversed_arrow_runs_from_the_right_node_to_the_left_node(arrow):
    _converted, text, _ = _flow(f"flowchart LR\n  A {arrow} B\n")
    assert _lines(text)[-1] == "+: +B -> +A [REST API]"


def test_a_two_way_arrow_is_one_connection_and_the_loss_of_its_second_head_is_reported():
    converted, text, _ = _flow("flowchart LR\n  A <--> B\n")
    assert _lines(text)[-1] == "+: +A -> +B [REST API]"
    assert any("two-way" in m for m in _kinds(converted)["adjusted"])


@pytest.mark.parametrize("statement", [
    "A -->|text here| B", "A -- text here --> B", "A -. text here .-> B", "A == text here ==> B", 'A -->|"text here"| B',
])
def test_an_arrow_label_in_every_written_form_is_the_connection_name(statement):
    _converted, text, _ = _flow(f"flowchart LR\n  {statement}\n")
    assert _lines(text)[-1] == '+: +A -> +B [REST API] name="text here"'


def test_an_arrow_label_that_ends_with_a_connection_type_gives_the_type_and_protocol():
    _converted, text, _ = _flow("flowchart LR\n  A -->|Uplink<br/>Bus · CAN| B\n")
    assert _lines(text)[-1] == '+: +A -> +B [Bus] name="Uplink" protocol="CAN"'


def test_chains_and_groups_give_every_pair():
    converted, text, _ = _flow("flowchart LR\n  A & B --> C --> D & E\n")
    pairs = [line for line in _lines(text) if line.startswith("+:")]
    assert pairs == [
        "+: +A -> +C [REST API]", "+: +B -> +C [REST API]", "+: +C -> +D [REST API]", "+: +C -> +E [REST API]",
    ]
    assert converted.counts["element"] == 5


def test_semicolons_end_statements_but_not_inside_quotes():
    _converted, text, _ = _flow('flowchart LR\n  A["a;b"] --> B; B --> C\n')
    assert parse_text(text).document.lines[0].name == "a;b"
    assert len([line for line in _lines(text) if line.startswith("+:")]) == 2


def test_a_subgraph_is_an_element_holding_the_nodes_written_inside_it():
    converted, text, _ = _flow(
        "flowchart LR\n  X[Outside]\n  subgraph one [Edge]\n    A --> B\n    subgraph two [Inner]\n      C\n    end\n  end\n  X --> one\n",
    )
    assert _lines(text)[:6] == [
        '+X "Outside" [Component]', '+one "Edge" [Component]', '  +A "A" [Component]', '  +B "B" [Component]',
        '  +two "Inner" [Component]', '    +C "C" [Component]',
    ]
    assert "+: +X -> +one [REST API]" in _lines(text)
    _reads(text)


def test_a_subgraph_never_ends_up_inside_itself():
    _converted, text, _ = _flow("flowchart LR\n  subgraph a\n    subgraph b\n      a\n    end\n  end\n")
    _reads(text)


def test_a_subgraph_with_a_title_in_quotes_or_the_bare_form_is_read():
    _converted, text, _ = _flow('flowchart LR\n  subgraph "Edge zone"\n    A\n  end\n  subgraph Core\n    B\n  end\n')
    names = [line.name for line in parse_text(text).document.lines if line.kind == "element"]
    assert names == ["Edge zone", "A", "Core", "B"]


def test_a_later_label_names_a_node_and_a_node_without_one_is_named_by_its_id():
    _converted, text, _ = _flow("flowchart LR\n  A --> B\n  A[Alpha]\n")
    assert [line.name for line in parse_text(text).document.lines if line.kind == "element"] == ["Alpha", "B"]


def test_handles_avoid_the_ones_the_text_already_uses():
    draft = '@diagram block\n+A "Existing" [Component]\n+A_2 "Other" [Component]\n'
    _converted, text, _ = _flow("flowchart LR\n  A --> B\n", draft)
    assert '+A_3 "A" [Component]' in text
    _reads(text)


def test_an_id_with_characters_a_handle_cannot_hold_still_gets_a_handle():
    _converted, text, _ = _flow("flowchart LR\n  über-1 --> b\n")
    _reads(text)
    assert "+_ber_1" in text


def test_the_imported_lines_follow_the_text_being_edited_and_start_at_their_comment():
    draft = '@diagram block\nELM-001 "Gateway" [Component]\n'
    _converted, text, first = _flow("flowchart LR\n  A\n", draft)
    assert text.splitlines()[first - 1] == "# Imported from Mermaid"
    assert text.startswith(draft)


# --- what is not imported ---------------------------------------------------


@pytest.mark.parametrize("statement, fragment", [
    ("style A fill:#f00", "style"), ("classDef x fill:#fff", "class definition"), ("class A x", "class assignment"),
    ("linkStyle 0 stroke:red", "link style"), ('click A "https://example.test" "tip"', "click"), ("A:::x", "class"),
    ("A@{ shape: rect, label: \"x\" }", "properties"), ("A ~~~ B", "invisible"), ("accTitle: hello", "Accessibility"),
    ("end", "end without"), ("A -->", "node id"), ("A[unclosed --> B", "closed"), ("-->  B", "node id"),
])
def test_every_statement_that_is_not_read_is_listed_with_its_line_and_a_reason(statement, fragment):
    converted, _text, _ = _flow(f"flowchart LR\n  K --> L\n  {statement}\n")
    found = [f for f in converted.notices if f.kind == "unsupported" and fragment.lower() in f.message.lower()]
    assert found and found[0].line == 3, converted.notices
    assert converted.counts["element"] >= 2


def test_a_statement_that_cannot_be_read_leaves_none_of_itself_behind():
    converted, text, _ = _flow("flowchart LR\n  K --> L\n  M --> [broken\n")
    assert not any("M" in line for line in _lines(text) if line.startswith("+M"))
    assert converted.counts == {"element": 2, "connection": 1}


def test_front_matter_and_directives_are_listed():
    converted, _text, _ = _flow('---\ntitle: Plan\n---\n%%{init: {"theme": "dark"}}%%\nflowchart LR\n  A\n')
    messages = " ".join(_kinds(converted)["unsupported"])
    assert "Front matter" in messages and "directive" in messages


def test_adjustments_are_reported_once_each_with_their_first_line():
    converted, _text, _ = _flow(
        "flowchart LR\n  A(a) -.-> B((b))\n  C(c) ==> D(d)\n  E[<b>Bold</b>] --> F[ELM-001<br/>Named]\n",
    )
    adjusted = [f for f in converted.notices if f.kind == "adjusted"]
    assert sorted(f.message.split(" ")[0] for f in adjusted) == ["Line", "Node", "Text", "The"]
    assert {f.line for f in adjusted} == {2, 4}


def test_a_record_code_that_heads_a_label_is_not_kept_but_a_label_that_is_only_a_code_is():
    _converted, text, _ = _flow('flowchart LR\n  A["ELM-001<br/>Gateway"] --> B["ELM-002"]\n')
    names = [line.name for line in parse_text(text).document.lines if line.kind == "element"]
    assert names == ["Gateway", "ELM-002"]


def test_markup_and_script_in_a_label_stay_text_and_run_nothing():
    _converted, text, _ = _flow('flowchart LR\n  A["<script>alert(1)</script>x #lt;b#gt;"]\n')
    name = parse_text(text).document.lines[0].name
    assert name == "alert(1)x <b>" and "<script" not in text


def test_control_characters_in_a_label_become_spaces():
    _converted, text, _ = _flow("flowchart LR\n  A[a\x07b]\n")
    _reads(text)


@pytest.mark.parametrize("source, message", [
    ("", "Paste"), ("sequenceDiagram\n  A->>B: hi\n", "must start with"), ("flowchart LR\n", "no nodes"),
    ("---\ntitle: x\nflowchart LR\n  A\n", "front matter"), ("flowchart LR\n" + "A\n" * (MAX_SOURCE_LINES + 1), "lines"),
])
def test_a_source_that_cannot_be_read_is_refused_with_a_reason(source, message):
    with pytest.raises(MermaidError, match=f"(?i){message}"):
        convert_mermaid(source, "block", "", "Component", "REST API", TYPES)


def test_a_very_long_statement_is_listed_and_not_read():
    converted, _text, _ = _flow("flowchart LR\n  A\n  B[" + "x" * 12_000 + "]\n")
    assert any("longer than" in f.message for f in converted.notices)


def test_hostile_text_costs_one_pass():
    source = "flowchart LR\n  K\n" + "A" + "-" * 9_000 + "\n" + "A[" * 3_000 + "\n" + ("A --> B " * 1_000) + "\n"
    converted, _text, _ = _flow(source)
    assert converted.counts["element"] == 1 and len(converted.notices) >= 3


def test_hostile_input_of_every_shape_is_read_in_linear_time():
    """Repeated brackets, semicolons after entity codes, arrows, guards and unclosed text at the longest statement length."""
    limit = 9_900
    flow = [
        "A[" * (limit // 2), "A" + "#a;" * (limit // 3), "subgraph " + "[" * limit, "A --" + " x --" * (limit // 5), "A " + "--> B " * (limit // 6),
        "A -->|" + "|" * limit, "A[" + '"' * limit, "A@{" * (limit // 3), "A:::" + "x:::" * (limit // 4),
    ]
    states = [
        "A --> B : " + "[" * limit, "A --> B : " + "/ " * (limit // 2), "state " + "<<" * (limit // 2), "A : " + "#a;" * (limit // 3),
        "note right of A : " + "<b>" * (limit // 3), "A --> B : " + "x [" * (limit // 3),
    ]
    started = time.process_time()
    for row in flow:
        for tail in ("", "\n  K --> L\n"):
            try:
                convert_mermaid(f"flowchart LR\n  {row}{tail}", "block", "", "Component", "REST API", TYPES)
            except MermaidError:
                pass
    for row in states:
        try:
            convert_mermaid(f"stateDiagram-v2\n  K --> L\n  {row}\n", "state", "", None, None, [])
        except MermaidError:
            pass
    assert time.process_time() - started < 5


def test_a_source_nested_thousands_of_levels_deep_is_read_without_exhausting_the_call_stack():
    """Nested subgraphs and composite states are walked with a stack of their own, so depth costs memory, not recursion."""
    depth = 2_400
    flow = "flowchart LR\n" + "".join(f"subgraph S{i}\n" for i in range(depth)) + "end\n" * depth
    flowchart = convert_mermaid(flow, "block", "", "Component", "REST API", TYPES)
    assert flowchart.counts["element"] == depth
    machine = "stateDiagram-v2\n" + "".join(f"state S{i} {{\n" for i in range(depth)) + "}\n" * depth
    assert convert_mermaid(machine, "state", "", None, None, []).counts["state"] == depth


def test_a_flowchart_needs_an_element_type_and_a_connection_type_when_it_has_arrows():
    with pytest.raises(MermaidError, match="element type"):
        convert_mermaid("flowchart LR\n  A\n", "block", "", None, "REST API", TYPES)
    with pytest.raises(MermaidError, match="connection type"):
        convert_mermaid("flowchart LR\n  A --> B\n", "block", "", "Component", None, TYPES)
    assert convert_mermaid("flowchart LR\n  A\n", "block", "", "Component", None, TYPES).counts["element"] == 1


def test_each_kind_of_mermaid_belongs_to_one_kind_of_diagram():
    with pytest.raises(MermaidError, match="flowchart imports into a block"):
        convert_mermaid("flowchart LR\n  A\n", "state", "", "Component", "REST API", TYPES)
    with pytest.raises(MermaidError, match="state diagram imports into a state"):
        convert_mermaid("stateDiagram-v2\n  A --> B\n", "block", "", "Component", "REST API", TYPES)


# --- state diagram ----------------------------------------------------------


def test_a_state_diagram_becomes_states_markers_transitions_and_notes():
    converted, text, _ = _state(
        "stateDiagram-v2\n  [*] --> Idle\n  state \"Run mode\" as Run {\n    [*] --> Fast\n    Fast --> [*]\n  }\n"
        "  Idle --> Run : go [ready] / spin\n  Idle : entry / init\n  Idle : exit / stop\n  Idle : do / tick\n  Idle : text one\n"
        "  state Pick <<choice>>\n  note right of Idle : a note\n  note left of Run\n    two\n    lines\n  end note\n",
    )
    assert _lines(text) == [
        "+start [initial]", '+Idle "Idle" entry="init" exit="stop" do="tick" desc="text one"', '+Run "Run mode"', "  +start_2 [initial]",
        '  +Fast "Fast"', "  +end [final]", "+Pick [choice]", "+start -> +Idle", "+start_2 -> +Fast", "+Fast -> +end",
        "+Idle -> +Run : go [ready] / spin", 'note text="a note" to=+Idle', 'note text="two\\nlines" to=+Run',
    ]
    assert converted.counts == {"state": 7, "transition": 4, "note": 2}
    _reads(text)


def test_a_transition_label_keeps_a_slash_inside_a_word_in_the_event():
    _converted, text, _ = _state("stateDiagram-v2\n  A --> B : on/off [x] / do it\n")
    line = parse_text(text).document.lines[-1]
    assert (line.event, line.guard, line.action) == ("on/off", "x", "do it")


def test_a_fork_is_an_ordinary_state_and_says_so():
    converted, text, _ = _state("stateDiagram-v2\n  state F <<fork>>\n  F --> A\n")
    assert '+F "F"' in text
    assert any("fork" in m for m in _kinds(converted)["unsupported"])


@pytest.mark.parametrize("statement, fragment", [
    ("classDef a fill:#fff", "class definition"), ("class A a", "class assignment"), ("style A fill:#f00", "style"),
    ("click A call f()", "click"), ("scale 350 width", "scale"), ("hide empty description", "display"), ("--", "concurrency"),
    ("A:::x", "class"), ("A -> B", "not a state diagram statement"),
])
def test_every_state_statement_that_is_not_read_is_listed(statement, fragment):
    converted, _text, _ = _state(f"stateDiagram-v2\n  K --> L\n  {statement}\n")
    assert any(fragment.lower() in f.message.lower() and f.line == 3 for f in converted.notices if f.kind == "unsupported"), converted.notices


def test_an_unclosed_note_keeps_what_was_read_and_is_listed():
    converted, text, _ = _state("stateDiagram-v2\n  A --> B\n  note right of A\n    kept\n")
    assert 'note text="kept" to=+A' in text
    assert any("not closed" in f.message for f in converted.notices)


def test_a_state_diagram_without_states_is_refused():
    with pytest.raises(MermaidError, match="no states"):
        convert_mermaid("stateDiagram-v2\n  direction LR\n", "state", "", None, None, [])


# --- routes -----------------------------------------------------------------


def _parse(client, token, pid, diagram_id, payload, *, state=False, expect=200):
    base = "state-machine-diagrams" if state else "diagrams"
    resp = client.post(f"{project_base(pid)}/{base}/{diagram_id}/text/mermaid/parse", json=payload, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json()


def _text_url(pid, diagram_id, suffix="", state=False):
    return f"{project_base(pid)}/{'state-machine-diagrams' if state else 'diagrams'}/{diagram_id}/text{suffix}"


def _current_text(client, token, pid, diagram_id, state=False) -> dict:
    return client.get(_text_url(pid, diagram_id, state=state), headers=auth_headers(token)).json()


def _names(client, token, pid) -> list[str]:
    rows = client.get(f"{project_base(pid)}/elements", headers=auth_headers(token)).json()
    return sorted(r["name"] for r in rows)


def test_a_flowchart_is_converted_previewed_and_applied_like_any_text(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch mermaid block")
    pid = project["id"]
    diagram = make_diagram(client, token, pid, "Flow")
    before = _current_text(client, token, pid, diagram["id"])
    body = _parse(client, token, pid, diagram["id"], {
        "mermaid": 'flowchart LR\n  G["Gateway"] -->|Uplink| R(Router)\n  style G fill:#f00\n',
        "text": before["text"], "element_type": "component", "connection_type": "rest api",
    })
    assert body["kind"] == "block" and body["counts"] == {"element": 2, "connection": 1}
    assert body["text"].startswith(before["text"]) and body["text"].splitlines()[body["first_line"] - 1] == "# Imported from Mermaid"
    assert {f["kind"] for f in body["notices"]} == {"unsupported", "adjusted"}
    assert _names(client, token, pid) == []  # converting stores nothing

    preview = client.post(_text_url(pid, diagram["id"], "/preview"), json={"text": body["text"]}, headers=auth_headers(token)).json()
    assert preview["ok"] and preview["counts"]["create:element"] == 2 and preview["counts"]["create:connection"] == 1
    applied = client.post(
        _text_url(pid, diagram["id"], "/apply"), json={"version": before["version"], "text": body["text"]}, headers=auth_headers(token),
    )
    assert applied.status_code == 200, applied.text
    assert _names(client, token, pid) == ["Gateway", "Router"]


def test_a_state_diagram_is_converted_previewed_and_applied_like_any_text(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch mermaid state")
    pid = project["id"]
    element = make_element(client, token, pid, "Pump")
    machine = make_machine(client, token, pid, element["id"], "Modes")
    before = _current_text(client, token, pid, machine["id"], state=True)
    body = _parse(client, token, pid, machine["id"], {
        "mermaid": "stateDiagram-v2\n  [*] --> Idle\n  Idle --> Running : go [ready] / spin\n  Running --> [*]\n",
        "text": before["text"],
    }, state=True)
    assert body["kind"] == "state" and body["counts"] == {"state": 4, "transition": 3, "note": 0}
    preview = client.post(
        _text_url(pid, machine["id"], "/preview", state=True), json={"text": body["text"]}, headers=auth_headers(token),
    ).json()
    assert preview["ok"], preview["issues"]
    applied = client.post(
        _text_url(pid, machine["id"], "/apply", state=True), json={"version": before["version"], "text": body["text"]},
        headers=auth_headers(token),
    )
    assert applied.status_code == 200, applied.text
    model = client.get(f"{project_base(pid)}/state-machine-diagrams/{machine['id']}/model", headers=auth_headers(token)).json()
    assert sorted(s["name"] for s in model["states"] if s["kind"] == "state") == ["Idle", "Running"]
    assert any(t["event"] == "go" and t["guard"] == "ready" and t["action"] == "spin" for t in model["transitions"])


def test_the_mermaid_export_of_a_diagram_reads_back_as_the_same_elements_and_connections(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch mermaid roundtrip")
    pid = project["id"]
    sensor = make_element(client, token, pid, "Sensor", type_name="Sensor")
    firewall = make_element(client, token, pid, "Firewall", type_name="Component", note="Edge")
    cloud = make_element(client, token, pid, "Cloud", type_name="System")
    make_connection(client, token, pid, sensor["id"], firewall["id"], name="In", protocol="MQTT")
    make_connection(client, token, pid, firewall["id"], cloud["id"], name="Out")
    source = place_all(client, token, pid, make_diagram(client, token, pid, "Flow"), sensor["id"], firewall["id"], cloud["id"])
    mermaid = client.get(f"{project_base(pid)}/diagrams/{source['id']}/mermaid", headers=auth_headers(token)).text
    target = make_diagram(client, token, pid, "Copy")
    body = _parse(client, token, pid, target["id"], {
        "mermaid": mermaid, "text": _current_text(client, token, pid, target["id"])["text"], "element_type": "Component",
        "connection_type": "REST API",
    })
    assert not [f for f in body["notices"] if f["kind"] == "unsupported"], body["notices"]
    assert body["counts"] == {"element": 3, "connection": 2}
    document = parse_text(body["text"]).document
    assert sorted(line.name or "" for line in document.lines if line.kind == "element") == ["Cloud", "Firewall", "Sensor"]
    assert len([line for line in document.lines if line.kind == "connection"]) == 2
    preview = client.post(_text_url(pid, target["id"], "/preview"), json={"text": body["text"]}, headers=auth_headers(token)).json()
    assert preview["ok"] and preview["counts"]["create:element"] == 3


def test_the_state_machine_mermaid_export_reads_back_as_the_same_states_and_transitions(client, admin_token):
    from app.modules.architecture.tests._helpers import sound_machine

    _org, project, token = setup(client, admin_token, "Arch mermaid state roundtrip")
    pid = project["id"]
    element = make_element(client, token, pid, "Pump")
    machine, _states = sound_machine(client, token, pid, element["id"], "Modes")
    mermaid = client.get(f"{project_base(pid)}/state-machine-diagrams/{machine['id']}/mermaid", headers=auth_headers(token)).text
    other = make_machine(client, token, pid, element["id"], "Copy")
    body = _parse(client, token, pid, other["id"], {
        "mermaid": mermaid, "text": _current_text(client, token, pid, other["id"], state=True)["text"],
    }, state=True)
    assert not [f for f in body["notices"] if f["kind"] == "unsupported"], body["notices"]
    document = parse_text(body["text"]).document
    names = [line.name for line in document.lines if line.kind == "state" and line.name]
    assert names == ["Running"] and document.lines[-1].kind == "transition"
    assert [(t.event, t.guard, t.action) for t in document.lines if t.kind == "transition"] == [("", "", ""), ("halt", "", "")]
    preview = client.post(
        _text_url(pid, other["id"], "/preview", state=True), json={"text": body["text"]}, headers=auth_headers(token),
    ).json()
    assert preview["ok"], preview["issues"]


def test_the_import_is_refused_for_the_wrong_kind_a_missing_or_unknown_type_and_a_person_without_the_right(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch mermaid refusals")
    pid = project["id"]
    diagram = make_diagram(client, token, pid, "Flow")
    text = _current_text(client, token, pid, diagram["id"])["text"]
    ok = {"mermaid": "flowchart LR\n  A --> B\n", "text": text, "element_type": "Component", "connection_type": "REST API"}
    _parse(client, token, pid, diagram["id"], {**ok, "mermaid": "stateDiagram-v2\n  A --> B\n"}, expect=422)
    _parse(client, token, pid, diagram["id"], {**ok, "element_type": None}, expect=422)
    _parse(client, token, pid, diagram["id"], {**ok, "connection_type": None}, expect=422)
    unknown = _parse(client, token, pid, diagram["id"], {**ok, "element_type": "Nothing"}, expect=422)
    assert "not a type" in unknown["detail"]
    _parse(client, token, pid, diagram["id"], {**ok, "mermaid": ""}, expect=422)
    _parse(client, token, pid, "00000000-0000-0000-0000-000000000000", ok, expect=404)
    _user_id, member = add_member(client, token, project["organization_id"], pid, "reader@arch-mermaid-rights.example.com")
    _parse(client, member, pid, diagram["id"], ok, expect=403)
    assert _names(client, token, pid) == []


def test_the_sources_the_importer_is_tested_with_are_accepted_by_the_real_parser_and_by_the_importer(tmp_path):
    """Every source of the corpus parses with Mermaid itself and converts without a refusal. Skipped where `node` or the
    parser's packages (`scripts/mermaid_parse.mjs`) are not installed."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    files = []
    for index, source in enumerate([*FLOWCHARTS, *STATE_DIAGRAMS]):
        file = tmp_path / f"case{index}.mmd"
        file.write_text(source, encoding="utf-8")
        files.append(str(file))
    script = REPO_ROOT / "scripts" / "mermaid_parse.mjs"
    done = subprocess.run(["node", str(script), *files], capture_output=True, text=True, timeout=180, check=False)
    if done.returncode == 2:
        pytest.skip("the Mermaid parser is not installed (npm ci in frontend and docs/website)")
    assert done.returncode == 0, done.stdout + done.stderr
    for source in FLOWCHARTS:
        _reads(_flow(source)[1])
    for source in STATE_DIAGRAMS:
        _reads(_state(source)[1])
