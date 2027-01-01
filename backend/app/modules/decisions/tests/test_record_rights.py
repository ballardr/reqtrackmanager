"""
Module: modules.decisions.tests.test_record_rights

What the page of a Decision or an options comparison is told the reader may do (`GET .../artefacts/{type}/{id}/rights`), held
against what the routes then allow, so a screen offers a control exactly when the server would accept it.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.modules.decisions.tests.comparison_helpers import Matrix
from app.modules.registry import get_module_registry
from tests.conftest import auth_headers


@pytest.fixture
def world(client, admin_token) -> Matrix:
    """An organisation and project with Decision Management on."""
    return Matrix(client, admin_token, f"Rights {uuid.uuid4().hex[:8]}")


def _rights(world: Matrix, artefact_type: str, record_id: str, token: str) -> set[str]:
    """The rights the person with `token` is told."""
    path = f"/api/v1/projects/{world.project['id']}/artefacts/{artefact_type}/{record_id}/rights"
    return set(world.ok(world.client.get(path, headers=auth_headers(token)))["rights"])


def _decisions(world: Matrix, method: str, path: str, body: dict[str, Any] | None, token: str) -> Any:
    """The response to a request below the project's Decisions."""
    return world.client.request(
        method, f"/api/v1/projects/{world.project['id']}/modules/decisions{path}", json=body, headers=auth_headers(token),
    )


def test_the_rights_on_a_comparison_are_what_its_routes_allow(world):
    people = {name: world.person(name, *roles)[1] for name, roles in {
        "lead": ["comparison_lead"], "approver": ["comparison_approver"], "member": [],
    }.items()}
    record = world.create()["id"]
    told = {name: _rights(world, "options_comparison", record, token) for name, token in people.items()}
    assert told == {"lead": {"edit", "save_template"}, "approver": {"approve"}, "member": set()}

    for name, token in people.items():
        assert (world.move(record, "start", token=token).status_code != 403) is ("edit" in told[name])
        assert (world.move(record, "approve", token=token).status_code != 403) is ("approve" in told[name])


def test_the_owner_may_edit_their_comparison_and_not_its_type(world):
    owner_id, token = world.person("owner")
    record = world.create(owner={"type": "user", "id": owner_id})["id"]
    assert _rights(world, "options_comparison", record, token) == {"edit"}


def test_the_rights_on_a_decision_are_what_its_routes_allow(world):
    people = {name: world.person(name, *roles) for name, roles in {
        "owner": ["decision_owner"], "approver": ["decision_approver"], "author": [], "member": [],
    }.items()}
    type_id = world.ok(_decisions(world, "GET", "/decision-types", None, world.token))[0]["id"]
    content = {
        "title": "Use one database", "decision_statement": "One.", "decision_type_id": type_id,
        "owner": {"type": "user", "id": people["author"][0]},
    }
    made = world.ok(_decisions(world, "POST", "", content, world.token))
    told = {name: _rights(world, "decision", made["id"], token) for name, (_, token) in people.items()}
    assert told == {"owner": {"edit", "submit"}, "approver": {"approve"}, "author": {"submit"}, "member": set()}

    for name, (_, token) in people.items():
        edit = _decisions(world, "PUT", f"/{made['id']}", content, token)
        assert (edit.status_code != 403) is ("edit" in told[name])
        approve = _decisions(world, "POST", f"/{made['id']}/approve", {}, token)
        assert (approve.status_code != 403) is ("approve" in told[name])
        submit = _decisions(world, "POST", f"/{made['id']}/submit-for-review", {}, token)
        assert (submit.status_code != 403) is ("submit" in told[name])


def test_a_record_of_another_project_is_not_found(world, client, admin_token):
    other = Matrix(client, admin_token, f"Rights Other {uuid.uuid4().hex[:8]}")
    record = world.create()["id"]
    path = "/api/v1/projects/{}/artefacts/options_comparison/{}/rights"
    assert client.get(path.format(other.project["id"], record), headers=other.headers).status_code == 404
    assert client.get(path.format(world.project["id"], record), headers=other.headers).status_code in (403, 404)


def test_a_provider_is_registered_only_for_a_type_of_its_module():
    for definition in get_module_registry().values():
        assert set(definition.record_rights) <= set(definition.artefact_types)
