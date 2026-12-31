"""The `actions` toolset of the MCP server and the requirement move tool: every tool resolves against a real route in its
toolset, `update_action` merges, the routes the tools call behave as their descriptions say (create, update, archive,
link, unlink, create-and-link, the approved-requirement lock, the action type list), and an archived requirement is refused a move."""

from __future__ import annotations

import pytest

from app.modules.registry import get_module
from app.services.mcp_core_tools import build_core_mcp_family_manifest, build_core_mcp_tool_manifest
from tests.conftest import auth_headers, create_component_and_category, create_project

ACTION_TOOLS = {
    "list_action_types", "list_actions", "get_action", "list_action_requirements", "create_action", "update_action",
    "archive_action", "unarchive_action", "list_requirement_actions", "link_action_to_requirement",
    "create_action_type", "rename_action_type", "move_action_type", "delete_action_type",
    "unlink_action_from_requirement", "create_and_link_action", "record_action_result", "clear_action_result",
}


def _url(project_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/{tail}"


def _world(client, token, org_id, name):
    project = create_project(client, token, org_id, name)
    component_id, category_id = create_component_and_category(client, token, project["id"])
    action_type = client.get(_url(project["id"], "action-types"), headers=auth_headers(token)).json()[0]
    return project, component_id, category_id, action_type


def _requirement(client, token, project_id, component_id, category_id, name="Requirement"):
    resp = client.post(
        _url(project_id, "requirements"), json={"name": name, "component_id": component_id, "category_id": category_id},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _action(client, token, project_id, action_type_id, title="Review it", **extra):
    resp = client.post(
        _url(project_id, "actions"), json={"title": title, "action_type_id": action_type_id, **extra}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_the_action_tools_resolve_in_the_actions_toolset_and_move_requirement_in_requirements():
    resolved = {tool.name: tool for tool in build_core_mcp_tool_manifest()}
    assert ACTION_TOOLS <= set(resolved)
    assert {resolved[name].toolset for name in ACTION_TOOLS} == {"actions"}
    assert resolved["move_requirement"].toolset == "requirements" and resolved["move_requirement"].mutates
    assert resolved["move_stage"].toolset == "stages" and resolved["move_stage"].mutates
    reads = {name for name in ACTION_TOOLS if not resolved[name].mutates}
    assert reads == {"list_action_types", "list_actions", "get_action", "list_action_requirements", "list_requirement_actions"}


def test_update_action_merges_so_an_omitted_argument_keeps_its_value():
    update = next(tool for tool in build_core_mcp_tool_manifest() if tool.name == "update_action")
    assert set(update.merge_fields) == {"title", "description", "action_type_id", "assignee", "due_date"}
    required = {p["name"] for p in update.params if p["required"]}
    assert required == {"project_id", "action_id"}
    nullable = {p["name"] for p in update.params if p["nullable"]}
    assert {"assignee", "due_date"} <= nullable
    assert "keeps its current value" in update.description


def test_move_tools_take_a_position_or_a_direction():
    """Neither is required alone, since a call sends one of the two, and the direction publishes its values."""
    tools = {tool.name: tool for tool in build_core_mcp_tool_manifest()}
    compliance = {tool.name: tool for tool in get_module("compliance").mcp_tools}
    moves = [tools[name] for name in ("move_stage", "move_requirement", "move_action_type")] + [
        compliance[name] for name in ("move_requirement", "move_required_action", "move_action_type", "move_mapping_relationship_type")
    ]
    for tool in moves:
        params = {p["name"]: p for p in tool.params}
        assert params["position"]["type"] == "integer" and not params["position"]["required"], tool.name
        assert not params["direction"]["required"], tool.name
    for name in ("move_stage", "move_requirement", "move_action_type"):
        assert next(p for p in tools[name].params if p["name"] == "direction").get("enum") == ["up", "down"], name


def test_an_action_is_created_edited_completed_archived_and_restored(client, admin_token, org_id):
    project, _, _, action_type = _world(client, admin_token, org_id, "Action lifecycle")
    action = _action(client, admin_token, project["id"], action_type["id"], due_date="2026-12-31")
    assert action["results"] == []

    edited = client.patch(
        _url(project["id"], f"actions/{action['id']}"),
        json={"title": "Review it again", "description": "", "action_type_id": action_type["id"], "due_date": "2026-12-31",
              "outcome_status": "completed"},
        headers=auth_headers(admin_token),
    )
    assert edited.status_code == 200, edited.text
    assert [r["result"] for r in edited.json()["results"]] == ["passed"]
    recorded = client.put(
        _url(project["id"], f"actions/{action['id']}/results"), json={"result": "failed", "note": "Re-run"},
        headers=auth_headers(admin_token),
    )
    assert recorded.status_code == 200 and recorded.json()["result_summary"]["failed"] == 1
    assert client.delete(
        _url(project["id"], f"actions/{action['id']}/results"), headers=auth_headers(admin_token)
    ).json()["results"] == []
    assert client.patch(
        _url(project["id"], f"actions/{action['id']}"),
        json={"title": "Review it again", "description": "", "action_type_id": action_type["id"], "due_date": "2026-12-31",
              "outcome_status": "completed"},
        headers=auth_headers(admin_token),
    ).status_code == 200

    listed = client.get(_url(project["id"], "actions?outcome_status=completed"), headers=auth_headers(admin_token)).json()
    assert [a["id"] for a in listed] == [action["id"]]
    assert client.post(_url(project["id"], f"actions/{action['id']}/archive"), headers=auth_headers(admin_token)).status_code == 200
    # An ended action is left as it is.
    assert client.post(_url(project["id"], f"actions/{action['id']}/archive"), headers=auth_headers(admin_token)).status_code == 200
    assert client.get(_url(project["id"], "actions?open_only=true"), headers=auth_headers(admin_token)).json() == []
    everything = client.get(_url(project["id"], "actions?include_archived=true"), headers=auth_headers(admin_token)).json()
    assert [a["id"] for a in everything] == [action["id"]]
    assert client.post(_url(project["id"], f"actions/{action['id']}/unarchive"), headers=auth_headers(admin_token)).status_code == 200


def test_linking_unlinking_and_create_and_link_follow_the_documented_rules(client, admin_token, org_id):
    project, component_id, category_id, action_type = _world(client, admin_token, org_id, "Action links")
    requirement = _requirement(client, admin_token, project["id"], component_id, category_id)
    base = _url(project["id"], f"requirements/{requirement['id']}/actions")
    action = _action(client, admin_token, project["id"], action_type["id"])

    assert client.post(base, json={"action_id": action["id"]}, headers=auth_headers(admin_token)).status_code == 204
    assert client.post(base, json={"action_id": action["id"]}, headers=auth_headers(admin_token)).status_code == 400
    assert [a["id"] for a in client.get(base, headers=auth_headers(admin_token)).json()] == [action["id"]]
    reverse = client.get(_url(project["id"], f"actions/{action['id']}/requirements"), headers=auth_headers(admin_token)).json()
    assert [r["id"] for r in reverse] == [requirement["id"]]

    created = client.post(
        f"{base}/create-and-link", json={"title": "Test it", "action_type_id": action_type["id"]}, headers=auth_headers(admin_token),
    )
    assert created.status_code == 201, created.text
    assert len(client.get(base, headers=auth_headers(admin_token)).json()) == 2

    assert client.delete(f"{base}/{action['id']}", headers=auth_headers(admin_token)).status_code == 204
    assert client.delete(f"{base}/{action['id']}", headers=auth_headers(admin_token)).status_code == 404
    assert client.get(_url(project["id"], f"actions/{action['id']}"), headers=auth_headers(admin_token)).status_code == 200


def test_an_action_type_of_another_project_is_refused_on_create_and_link(client, admin_token, org_id):
    project, component_id, category_id, _ = _world(client, admin_token, org_id, "Action type scope")
    _, _, _, foreign_type = _world(client, admin_token, org_id, "Action type elsewhere")
    requirement = _requirement(client, admin_token, project["id"], component_id, category_id)
    resp = client.post(
        _url(project["id"], f"requirements/{requirement['id']}/actions/create-and-link"),
        json={"title": "Wrong type", "action_type_id": foreign_type["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


@pytest.mark.parametrize("direction", ["up", "down"])
def test_an_archived_requirement_is_refused_a_move_not_a_server_error(client, admin_token, org_id, direction):
    project, component_id, category_id, _ = _world(client, admin_token, org_id, f"Move archived {direction}")
    requirement = _requirement(client, admin_token, project["id"], component_id, category_id)
    assert client.delete(_url(project["id"], f"requirements/{requirement['id']}"), headers=auth_headers(admin_token)).status_code in (200, 204)
    resp = client.post(
        _url(project["id"], f"requirements/{requirement['id']}/move"), json={"direction": direction}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 409 and "ended" in resp.json()["detail"]


def test_the_action_type_vocabulary_is_listed_created_changed_and_deleted():
    vocabulary = next(v for v in build_core_mcp_family_manifest().vocabularies if v.vocabulary == "core.action_types")
    assert vocabulary.operations == {"list": "list_action_types", "create": "create_action_type", "delete": "delete_action_type"}
    assert vocabulary.changes == {"rename": "rename_action_type", "move": "move_action_type"}


def test_an_action_type_is_created_renamed_moved_and_deleted_with_its_actions_reassigned(client, admin_token, org_id):
    project, _, _, first = _world(client, admin_token, org_id, "Action types")
    headers, url = auth_headers(admin_token), _url(project["id"], "action-types")
    created = client.post(url, json={"name": "Inspection"}, headers=headers)
    assert created.status_code == 201, created.text
    new = f"{url}/{created.json()['id']}"
    assert client.post(url, json={"name": "Inspection"}, headers=headers).status_code == 400
    assert client.patch(new, json={"name": "Site inspection"}, headers=headers).json()["name"] == "Site inspection"
    assert client.post(f"{new}/move", json={"direction": "up"}, headers=headers).status_code == 200
    action = _action(client, admin_token, project["id"], created.json()["id"])
    refused = client.delete(new, headers=headers)
    assert refused.status_code == 409 and "1" in refused.json()["detail"]
    assert client.delete(new, params={"reassign_to_id": first["id"]}, headers=headers).status_code == 204
    assert client.get(_url(project["id"], f"actions/{action['id']}"), headers=headers).json()["action_type_id"] == first["id"]


def test_the_first_type_of_a_child_project_replaces_the_list_it_inherits(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Action types parent", can_be_parent=True)
    headers = auth_headers(admin_token)
    child = create_project(client, admin_token, org_id, "Action types child", parent_project_id=parent["id"])
    url = _url(child["id"], "action-types")
    inherited = client.get(url, headers=headers).json()
    assert inherited and {entry["project_id"] for entry in inherited} == {parent["id"]}
    assert client.patch(f"{url}/{inherited[0]['id']}", json={"name": "Renamed"}, headers=headers).status_code == 404
    assert client.post(url, json={"name": "Own"}, headers=headers).status_code == 201
    assert [entry["name"] for entry in client.get(url, headers=headers).json()] == ["Own"]


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_a_blank_or_overlong_action_type_name_is_refused(client, admin_token, org_id, name):
    project, _, _, first = _world(client, admin_token, org_id, "Action type names")
    headers, url = auth_headers(admin_token), _url(project["id"], "action-types")
    assert client.post(url, json={"name": name}, headers=headers).status_code == 422
    assert client.patch(f"{url}/{first['id']}", json={"name": name}, headers=headers).status_code == 422
