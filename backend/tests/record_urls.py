"""
Module: tests.record_urls

Test helper that reaches a record through the shared routes (`routers.withdrawal`, `routers.record_comments`), given the
address of the record under its module's own path (`/api/v1/projects/{id}/modules/{module}/{kind}/{record id}`).

Responsibilities:
- `end_record`: Archive, accepted as Withdraw for an approved record and Abandon for one in a working state.
- `restore_record`: Reinstate inside the window for a withdrawn record, otherwise Restart.
- `comments_url`: the shared comments route of the record.
- `record_type_of`: the registered type a module address names.

Design decisions:
- Tests name a record by the address they already hold, so a call site changes in one place only.
"""

from __future__ import annotations

import re

from httpx import Response

#: The last path segment before a record id, per module kind, and the record type it names.
_KIND_TYPES: dict[str, str] = {
    "elements": "architecture_element",
    "connections": "architecture_connection",
    "diagrams": "architecture_diagram",
    "state-machine-diagrams": "architecture_state_machine_diagram",
    "evidence": "compliance_evidence",
    "strategies": "strategy",
    "guiding-principles": "guiding_principle",
    "open-questions": "open_question",
    "pain-points": "pain_point",
    "risks": "risk",
    "personas": "persona",
    "stakeholders": "stakeholder",
    "needs": "stakeholder_need",
    "requests": "enhancement_request",
    "workflows": "workflow",
    "steps": "workflow_step",
}

_ADDRESS = re.compile(
    r"^(?P<owner>/api/v1/(?:projects|orgs)/[0-9a-f-]{36})/modules/(?P<module>[a-z_]+)/(?:(?P<kind>[a-z-]+)/)?(?P<id>[0-9a-f-]{36})$"
)


def record_type_of(record_url: str) -> str:
    """The registered record type a module record address names (`decisions` has no kind segment).

    Raises:
        ValueError: When the address is not a module record address.
    """
    match = _ADDRESS.match(record_url)
    if match is None:
        raise ValueError(f"Not a module record address: {record_url}")
    kind = match["kind"]
    return "decision" if kind is None and match["module"] == "decisions" else _KIND_TYPES[kind]


def _generic(record_url: str, move: str) -> str:
    """The shared end-state route for `move` on the record at `record_url`."""
    match = _ADDRESS.match(record_url)
    if match is None:
        raise ValueError(f"Not a module record address: {record_url}")
    return f"{match['owner']}/artefacts/{record_type_of(record_url)}/{match['id']}/{move}"


def comments_url(record_url: str) -> str:
    """The shared comments route of the record at `record_url` (`GET` reads the thread, `POST` adds a comment)."""
    return _generic(record_url, "comments")


def end_record(client, record_url: str, headers: dict[str, str], note: str | None = None) -> Response:
    """Archives the record: an approved record is withdrawn (reason Retired) and one in a working state is abandoned.

    Args:
        client: The test client.
        record_url: The record's address under its module's path.
        headers: Authorisation headers.
        note: An optional note kept on the end.

    Returns:
        The response carrying the record's end state.
    """
    return client.post(_generic(record_url, "archive"), json={"note": note} if note else {}, headers=headers)


def restore_record(client, record_url: str, headers: dict[str, str]) -> Response:
    """Brings an ended record back: a withdrawn one is reinstated inside the window and otherwise, like an abandoned or
    rejected one, started again.

    Returns:
        The response carrying the record's end state.
    """
    state = client.get(_generic(record_url, "end-state"), headers=headers)
    if state.status_code == 200 and state.json()["can_reinstate"]:
        return client.post(_generic(record_url, "reinstate"), json={"comment": "Restored."}, headers=headers)
    return client.post(_generic(record_url, "restart"), json={}, headers=headers)
