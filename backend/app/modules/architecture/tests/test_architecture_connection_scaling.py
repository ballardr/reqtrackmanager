"""Tests that joining two elements on a diagram and reading the diagram back issue the same number of statements however
many elements and connections the diagram and the project hold (the editor draws a connection from these requests)."""

from __future__ import annotations

from sqlalchemy import event

from app.database import engine
from app.modules.architecture.tests._helpers import (
    connection_types,
    make_connection,
    make_diagram,
    make_element,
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


def _measure(client, token, pid: str, size: int) -> dict[str, int]:
    """Builds a diagram of `size` placed elements, chained by connections, then counts the statements of one more
    connection between its first two elements and of the three reads the editor makes after it."""
    headers = auth_headers(token)
    elements = [make_element(client, token, pid, f"Box {size}-{i}") for i in range(size)]
    for left, right in zip(elements[2:], elements[3:], strict=False):
        make_connection(client, token, pid, left["id"], right["id"])
    diagram = place_all(client, token, pid, make_diagram(client, token, pid, f"Scale {size}"), *(e["id"] for e in elements))
    base = project_base(pid)
    body = {
        "connection_type_id": connection_types(client, token, pid)["REST API"],
        "source_element_id": elements[0]["id"], "target_element_id": elements[1]["id"],
    }
    results = {"create": _statements(lambda: client.post(f"{base}/connections", json=body, headers=headers))}
    for name in ("view", "model", ""):
        path = f"{base}/diagrams/{diagram['id']}" + (f"/{name}" if name else "")
        results[name or "record"] = _statements(lambda path=path: client.get(path, headers=headers))
    return results


def test_joining_two_elements_and_reading_the_diagram_costs_the_same_statements_at_any_size(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch connection scaling")
    small = _measure(client, token, project["id"], 4)
    large = _measure(client, token, project["id"], 14)
    assert all(count > 0 for count in small.values()), small
    assert small == large, (small, large)
