"""The combined reads of the application shell and of a record's detail page (`services.combined_reads`): each part is what
its own route answers, a part the caller may not read is absent, and the answer costs fewer statements than its parts."""

from __future__ import annotations

import uuid

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import event

from app.database import engine
from app.main import app
from app.modules.registry import get_record_page_reads, get_shell_reads
from app.modules.seams import PageRead
from app.services import combined_reads
from tests.conftest import (
    auth_headers,
    create_component_and_category,
    create_org_admin_in,
    create_org_user,
    create_project,
    login,
)


@pytest.fixture
def world(client, admin_token):
    """An organisation with its administrator, a project and a requirement in it."""
    org, token = create_org_admin_in(client, admin_token, f"Combined {uuid.uuid4().hex[:8]}")
    headers = auth_headers(token)
    project = create_project(client, token, org["id"])
    component_id, category_id = create_component_and_category(client, token, project["id"])
    made = client.post(
        f"/api/v1/projects/{project['id']}/requirements", headers=headers,
        json={"name": "Combined", "reasoning": "r", "component_id": component_id, "category_id": category_id},
    )
    assert made.status_code == 201, made.text
    return {"org": org["id"], "project": project["id"], "headers": headers, "token": token, "requirement": made.json()["id"]}


def _panels(world, record_id=None, artefact_type="requirement") -> str:
    return f"/api/v1/projects/{world['project']}/artefacts/{artefact_type}/{record_id or world['requirement']}/page-panels"


def _parts(response) -> dict[str, dict]:
    assert response.status_code == 200, response.text
    return {part["path"]: part for part in response.json()["parts"]}


def _statements(run) -> int:
    count = 0

    def counted(*_args) -> None:
        nonlocal count
        count += 1

    event.listen(engine, "before_cursor_execute", counted)
    try:
        run()
    finally:
        event.remove(engine, "before_cursor_execute", counted)
    return count


def test_every_declared_read_names_a_route():
    paths = {route.path for route in app.routes if isinstance(route, APIRoute) and "GET" in route.methods}
    declared = [
        *combined_reads.SHELL_READS, *combined_reads.ORGANIZATION_SHELL_READS, *combined_reads.PROJECT_SHELL_READS, *combined_reads.RECORD_PAGE_READS,
        *get_shell_reads(), *get_record_page_reads(),
    ]
    assert [read.path for read in declared if read.path not in paths] == []


def test_an_unknown_placeholder_is_refused():
    with pytest.raises(ValueError, match="unknown placeholders: other_id"):
        PageRead("/api/v1/things/{other_id}")


# The bare shell's parts share little but the person asking; a project's and a record's share its project, roles and modules.
@pytest.mark.parametrize(("kind", "share"), [("shell", 0.9), ("project", 0.7), ("record", 0.7)])
def test_each_part_is_what_its_own_route_answers_and_the_whole_costs_less(client, world, kind, share):
    path = {
        "shell": "/api/v1/me/page-shell", "project": f"/api/v1/projects/{world['project']}/page-shell", "record": _panels(world),
    }[kind]
    client.get(path, headers=world["headers"])
    parts = {}
    combined = _statements(lambda: parts.update(_parts(client.get(path, headers=world["headers"]))))
    assert len(parts) >= (8 if kind == "project" else 12)

    def ask_alone() -> None:
        for address, part in parts.items():
            alone = client.get(address, headers=world["headers"])
            assert alone.status_code == 200, address
            assert alone.json() == part["body"], address
            assert alone.headers.get("x-total-count") == part["headers"].get("x-total-count"), address

    separate = _statements(ask_alone)
    assert combined < separate * share, f"{combined} statements together, {separate} apart"


def test_a_combined_read_that_creates_nothing_does_not_commit(client, world):
    """A commit expires everything the parts have loaded, so each later part would read it again."""
    paths = (_panels(world), "/api/v1/me/page-shell", f"/api/v1/projects/{world['project']}/page-shell")
    for path in paths:
        assert client.get(path, headers=world["headers"]).status_code == 200  # the first read may create shipped types
    commits: list[str] = []

    def committed(_connection) -> None:
        commits.append(path)

    event.listen(engine, "commit", committed)
    try:
        for path in paths:
            assert client.get(path, headers=world["headers"]).status_code == 200
    finally:
        event.remove(engine, "commit", committed)
    assert commits == []


def test_the_project_shell_carries_the_project_and_its_organisation(client, world):
    parts = _parts(client.get(f"/api/v1/projects/{world['project']}/page-shell", headers=world["headers"]))
    assert parts[f"/api/v1/projects/{world['project']}"]["body"]["id"] == world["project"]
    assert parts[f"/api/v1/orgs/{world['org']}"]["body"]["id"] == world["org"]
    assert parts[f"/api/v1/projects/{world['project']}"]["live"] is False
    shell = _parts(client.get("/api/v1/me/page-shell", headers=world["headers"]))
    assert shell["/api/v1/notifications"]["live"] is True
    assert f"/api/v1/orgs/{world['org']}/managed-groups" in shell


def test_nobody_reads_through_a_combined_read_what_they_may_not_read_alone(client, world):
    """A member with no project role is refused the project's reads, and holds a part exactly when its route answers them."""
    outsider = f"member-{uuid.uuid4().hex[:8]}@example.com"
    create_org_user(client, world["token"], world["org"], outsider)
    headers = auth_headers(login(client, outsider, "Password123!"))
    for path in (f"/api/v1/projects/{world['project']}/page-shell", _panels(world)):
        assert client.get(path, headers=headers).status_code == 403
        assert client.get(path).status_code == 401
    parts = _parts(client.get("/api/v1/me/page-shell", headers=headers))
    for address, part in parts.items():
        assert client.get(address, headers=headers).json() == part["body"], address


def test_an_administrator_with_no_project_role_gets_only_the_parts_their_role_answers(client, world):
    """An organisation administrator may open the project's settings and not its records: each part follows its own gate."""
    email = f"second-{uuid.uuid4().hex[:8]}@example.com"
    create_org_user(client, world["token"], world["org"], email, role="org_admin")
    headers = auth_headers(login(client, email, "Password123!"))
    project_path = f"/api/v1/projects/{world['project']}"
    for path in (f"{project_path}/page-shell", _panels(world)):
        parts = _parts(client.get(path, headers=headers))
        full = _parts(client.get(path, headers=world["headers"]))
        for address in full:
            alone = client.get(address, headers=headers)
            assert (alone.status_code == 200) is (address in parts), address


def test_a_record_that_does_not_exist_and_a_type_that_does_not_leave_their_parts_out(client, world):
    missing = _parts(client.get(_panels(world, record_id=uuid.uuid4()), headers=world["headers"]))
    assert not any("/artefacts/" in address for address in missing)
    unknown = _parts(client.get(_panels(world, artefact_type="nothing"), headers=world["headers"]))
    assert not any("/artefacts/" in address for address in unknown)
    assert client.get(_panels(world, artefact_type="..%2Fx"), headers=world["headers"]).status_code in (404, 422)


def test_a_part_that_fails_is_left_out_and_the_rest_answer(client, world, monkeypatch):
    route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path.endswith("/{artefact_id}/tags") and "GET" in r.methods)

    async def broken(_scope, _receive, _send):
        raise RuntimeError("no")

    monkeypatch.setattr(route, "app", broken)
    parts = _parts(client.get(_panels(world), headers=world["headers"]))
    assert not any(address.endswith("/tags") for address in parts)
    assert any(address.endswith("/watchers") for address in parts)
