"""Decision authoring through MCP: the four declared tools resolve against the real routes, an update keeps the fields it
leaves out, and approval stays out of the authoring tools (a Decision is only moved to Proposed and Under review)."""

from __future__ import annotations

from app.modules.decisions.tests.test_decisions_api import _base, _first_decision_type_id, _setup
from app.modules.registry import build_mcp_tool_manifest
from tests.conftest import auth_headers

AUTHORING = ("create_decision", "update_decision", "propose_decision", "submit_decision_for_review")


def _tools() -> dict:
    return {tool.name: tool for tool in build_mcp_tool_manifest()}


def test_the_authoring_tools_resolve_and_none_is_an_approval():
    tools = _tools()
    for name in AUTHORING:
        assert tools[f"decisions_{name}"].mutates is True
    assert tools["decisions_create_decision"].method == "POST"
    assert tools["decisions_propose_decision"].path_template.endswith("/{decision_id}/propose")
    assert tools["decisions_submit_decision_for_review"].path_template.endswith("/{decision_id}/submit-for-review")
    assert not any("approve" in name or "reject" in name for name in AUTHORING)


def test_create_requires_the_content_every_decision_needs_and_names_who_to_ask_for_people():
    params = {p["name"]: p for p in _tools()["decisions_create_decision"].params}
    required = {name for name, p in params.items() if p["required"]}
    assert required == {"project_id", "title", "decision_statement", "decision_type_id"}
    assert "`find_assignees`" in params["owner"]["description"] and "`find_assignees`" in params["decision_maker"]["description"]
    assert "`decisions_list_decision_types`" in params["decision_type_id"]["description"]


def test_update_merges_so_only_the_project_and_decision_are_required():
    tool = _tools()["decisions_update_decision"]
    assert {p["name"] for p in tool.params if p["required"]} == {"project_id", "decision_id"}
    assert {"title", "owner", "decision_type_id", "rationale"} <= set(tool.merge_fields)
    assert tool.merge_path is None or tool.merge_path.endswith("/{decision_id}")


def test_a_draft_created_edited_and_submitted_through_the_routes_the_tools_call(client, admin_token):
    _org, project, token = _setup(client, admin_token, "Authoring Org")
    type_id = _first_decision_type_id(client, token, project["id"])
    created = client.post(
        _base(project["id"]), json={"title": "Use a queue", "decision_statement": "We use a queue.", "decision_type_id": type_id},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    decision = created.json()
    assert decision["status"] == "draft"

    update = {name: decision[name] for name in ("title", "decision_statement", "decision_type_id")}
    update["owner"] = {"type": decision["owner"]["type"], "id": decision["owner"]["id"]}
    update["rationale"] = "Decouples producers."
    edited = client.put(f"{_base(project['id'])}/{decision['id']}", json=update, headers=auth_headers(token))
    assert edited.status_code == 200, edited.text
    assert edited.json()["rationale"] == "Decouples producers."

    proposed = client.post(f"{_base(project['id'])}/{decision['id']}/propose", headers=auth_headers(token))
    assert proposed.status_code == 200 and proposed.json()["status"] == "proposed"
    reviewing = client.post(f"{_base(project['id'])}/{decision['id']}/submit-for-review", headers=auth_headers(token))
    assert reviewing.status_code == 200 and reviewing.json()["status"] == "under_review"
