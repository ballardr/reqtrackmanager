"""
Tests for Decision types in nested projects: a child project with no configuration of its own shows its nearest
ancestor's list, and its first change copies that list in so later changes to the ancestor no longer reach it.
Through the real HTTP API.
"""

from __future__ import annotations

from app.modules.decisions.tests.test_decisions_api import _base, _create_decision, _enable_decisions_module
from tests.conftest import auth_headers, create_org_admin_in, create_project

_DEFAULTS = ["Architecture", "Design", "Engineering", "Strategy", "Operational"]


def _decision_types(client, token, project_id):
    return client.get(f"{_base(project_id)}/decision-types", headers=auth_headers(token)).json()


def _names(client, token, project_id) -> list[str]:
    return [t["name"] for t in _decision_types(client, token, project_id)]


def _world(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    _enable_decisions_module(client, token, org["id"])
    parent = create_project(client, token, org["id"], f"{name} Parent", can_be_parent=True)
    child = create_project(client, token, org["id"], f"{name} Child", parent_project_id=parent["id"])
    return token, parent, child


def test_child_without_configuration_shows_the_organisation_list(client, admin_token):
    token, _parent, child = _world(client, admin_token, "Decision Fallback Org")

    assert _names(client, token, child["id"]) == _DEFAULTS


def test_child_follows_a_parent_that_hides_a_type_until_it_changes_its_own_list(client, admin_token):
    token, parent, child = _world(client, admin_token, "Decision Follow Org")
    headers = auth_headers(token)
    design = next(t for t in _decision_types(client, token, parent["id"]) if t["name"] == "Design")
    assert client.delete(f"{_base(parent['id'])}/decision-types/{design['id']}", headers=headers).status_code == 204
    assert "Design" not in _names(client, token, child["id"])

    # The child's first change copies the parent's configuration in, so it no longer follows the parent.
    assert client.post(f"{_base(child['id'])}/decision-types", json={"name": "Child Only"}, headers=headers).status_code == 201
    assert _names(client, token, child["id"]) == ["Architecture", "Engineering", "Strategy", "Operational", "Child Only"]
    assert client.post(f"{_base(parent['id'])}/decision-types/restore", json={}, headers=headers).status_code == 200
    assert "Design" in _names(client, token, parent["id"])
    assert "Design" not in _names(client, token, child["id"])


def test_a_project_may_hide_every_type_and_a_child_without_configuration_follows_it(client, admin_token):
    token, parent, child = _world(client, admin_token, "Decision Empty Org")
    headers = auth_headers(token)
    for t in _decision_types(client, token, parent["id"]):
        assert client.delete(f"{_base(parent['id'])}/decision-types/{t['id']}", headers=headers).status_code == 204
    assert _names(client, token, parent["id"]) == []
    assert _names(client, token, child["id"]) == []

    assert client.post(f"{_base(parent['id'])}/decision-types/restore", json={}, headers=headers).status_code == 200
    assert _names(client, token, parent["id"]) == _DEFAULTS
    assert _names(client, token, child["id"]) == _DEFAULTS


def test_decision_on_child_can_use_a_type_its_parent_defines(client, admin_token):
    token, parent, child = _world(client, admin_token, "Inherited Decision Org")
    parent_type = client.post(
        f"{_base(parent['id'])}/decision-types", json={"name": "Parent Only"}, headers=auth_headers(token),
    ).json()
    inherited = next(t for t in _decision_types(client, token, child["id"]) if t["name"] == "Parent Only")
    assert inherited["id"] == parent_type["id"]

    decision = _create_decision(client, token, child["id"], inherited["id"])

    assert decision["decision_type_id"] == parent_type["id"]
    assert decision["decision_type_name"] == "Parent Only"


def test_the_type_filter_finds_a_decision_made_with_an_inherited_type(client, admin_token):
    token, parent, child = _world(client, admin_token, "Decision Filter Org")
    headers = auth_headers(token)
    assert client.post(f"{_base(parent['id'])}/decision-types", json={"name": "Site"}, headers=headers).status_code == 201

    def type_id(name: str) -> str:
        return next(t["id"] for t in _decision_types(client, token, child["id"]) if t["name"] == name)

    def found() -> list[str]:
        resp = client.get(f"{_base(child['id'])}?decision_type_id={type_id('Site')}", headers=headers)
        assert resp.status_code == 200, resp.text
        return [d["id"] for d in resp.json()]

    made = client.post(
        _base(child["id"]), json={"title": "T", "decision_statement": "S", "decision_type_id": type_id("Site")}, headers=headers,
    )
    assert made.status_code == 201, made.text
    assert found() == [made.json()["id"]]
    assert client.post(f"{_base(child['id'])}/decision-types", json={"name": "Own"}, headers=headers).status_code == 201
    assert found() == [made.json()["id"]]
