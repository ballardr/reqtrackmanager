"""Tests that reading a diagram as text and previewing a text issue the same number of statements however large the
diagram is (the reads are in bulk, not one per line)."""

from __future__ import annotations

from sqlalchemy import event

from app.database import engine
from app.modules.architecture.tests._helpers import (
    add_state,
    add_transition,
    make_connection,
    make_diagram,
    make_element,
    make_machine,
    place_all,
    project_base,
    setup,
)
from tests.conftest import auth_headers


def _statements(call) -> int:
    counted: list[int] = []

    def count(*_args) -> None:
        counted.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(counted)


def _measure(client, token, base: str, text: str) -> tuple[int, int]:
    """The statements a read and a preview of an unchanged text take, after checking the preview finds nothing wrong."""
    headers = auth_headers(token)
    counts = (
        _statements(lambda: client.get(base, headers=headers)),
        _statements(lambda: client.post(f"{base}/preview", json={"text": text}, headers=headers)),
    )
    assert client.post(f"{base}/preview", json={"text": text}, headers=headers).json()["ok"] is True
    return counts


def _block(client, token, pid, size: int, name: str) -> tuple[dict, list[str]]:
    elements = [make_element(client, token, pid, f"{name} {i}", ports=[{"name": "p"}]) for i in range(size)]
    for left, right in zip(elements, elements[1:], strict=False):
        make_connection(client, token, pid, left["id"], right["id"], source_port_id=left["ports"][0]["id"])
    diagram = place_all(client, token, pid, make_diagram(client, token, pid, name), *(e["id"] for e in elements))
    return diagram, [e["unique_code"] for e in elements]


def test_a_block_diagram_text_costs_the_same_statements_at_any_size(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch text scaling block")
    pid = project["id"]
    counts = {}
    for size in (3, 9):
        diagram, _codes = _block(client, token, pid, size, f"Size{size}")
        base = f"{project_base(pid)}/diagrams/{diagram['id']}/text"
        text = client.get(base, headers=auth_headers(token)).json()["text"]
        counts[size] = _measure(client, token, base, text)
    assert counts[3] == counts[9]


def test_a_state_machine_text_costs_the_same_statements_at_any_size(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch text scaling state")
    pid = project["id"]
    element = make_element(client, token, pid, "Pump")
    counts = {}
    for size in (3, 9):
        machine = make_machine(client, token, pid, element["id"], f"Modes {size}")
        states = [add_state(client, token, pid, machine["id"], f"S{size}-{i}") for i in range(size)]
        for left, right in zip(states, states[1:], strict=False):
            add_transition(client, token, pid, machine["id"], left["id"], right["id"], event="next")
        base = f"{project_base(pid)}/state-machine-diagrams/{machine['id']}/text"
        text = client.get(base, headers=auth_headers(token)).json()["text"]
        counts[size] = _measure(client, token, base, text)
    assert counts[3] == counts[9]
