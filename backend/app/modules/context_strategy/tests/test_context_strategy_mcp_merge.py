"""
The five merging `update_*` MCP tools of this module against the real routes.

The MCP server builds each update body from the record's current values (`merge_fields` of the manifest entry, read from
`merge_path`) with the caller's arguments applied on top. These tests build that body the same way and send it to the
real `PUT` route, so what is pinned is that the route accepts it and that every field the caller left out, including
one the tool does not expose (a Pain Point's identified date) and an owner read back as a principal with a label, is
unchanged afterwards.
"""

from __future__ import annotations

import pytest

from app.modules.registry import build_mcp_tool_manifest
from tests.conftest import auth_headers, create_org_admin_in, create_project

MODULE_KEY = "context_strategy"

_PROJECT_BASE = "/api/v1/projects/{project_id}/modules/context_strategy"


def _tool(local_name: str):
    (tool,) = (t for t in build_mcp_tool_manifest() if t.name == f"{MODULE_KEY}_{local_name}")
    return tool


def _merged_body(tool, current: dict, arguments: dict) -> dict:
    """The body the MCP server sends: the record's own values for the carried fields, then the caller's arguments."""
    body = {name: current[name] for name in tool.merge_fields if current.get(name) is not None}
    body.update(arguments)
    return body


@pytest.fixture
def workspace(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Merge Org")
    resp = client.put(f"/api/v1/orgs/{org['id']}/modules/{MODULE_KEY}", json={"enabled": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    project = create_project(client, token, org["id"], "Merge Project")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    return {"token": token, "project_id": project["id"], "user_id": me["id"], "client": client}


def _post(w, path: str, payload: dict) -> dict:
    resp = w["client"].post(
        _PROJECT_BASE.format(project_id=w["project_id"]) + path, json=payload, headers=auth_headers(w["token"])
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _get(w, path: str) -> dict:
    resp = w["client"].get(_PROJECT_BASE.format(project_id=w["project_id"]) + path, headers=auth_headers(w["token"]))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _call(w, local_name: str, record_id: str, arguments: dict) -> tuple[dict, dict]:
    """Runs the tool as the MCP server does: read the record, merge, send. Returns the record before and after."""
    tool = _tool(local_name)
    path = tool.merge_path.format(project_id=w["project_id"], **{tool.merge_path.split("{")[-1].rstrip("}"): record_id})
    before = w["client"].get(path, headers=auth_headers(w["token"])).json()
    resp = w["client"].put(path, json=_merged_body(tool, before, arguments), headers=auth_headers(w["token"]))
    assert resp.status_code == 200, resp.text
    after = w["client"].get(path, headers=auth_headers(w["token"])).json()
    return before, after


def _assert_only_changed(tool, before: dict, after: dict, changed: dict) -> None:
    for name in tool.merge_fields:
        expected = changed.get(name, before.get(name))
        assert after.get(name) == expected, f"{tool.name}.{name}: {before.get(name)!r} became {after.get(name)!r}"


def test_update_pain_point_keeps_every_field_left_out(workspace):
    w = workspace
    types = _get(w, "/pain-point-types")
    owner = {"type": "user", "id": w["user_id"]}
    created = _post(w, "/pain-points", {
        "pain_point_type_id": types[0]["id"], "title": "Slow export", "description": "Takes minutes", "source": "Support",
        "impact": "Daily", "evidence": "Ticket 12", "priority": "high", "date_identified": "2026-03-04",
        "is_intentional": True,
    })
    resp = w["client"].put(
        _PROJECT_BASE.format(project_id=w["project_id"]) + f"/pain-points/{created['id']}",
        json={**{k: created[k] for k in ("pain_point_type_id", "title", "description", "source", "impact", "evidence", "priority")},
              "owner": owner, "date_identified": "2026-03-04", "is_intentional": True},
        headers=auth_headers(w["token"]),
    )
    assert resp.status_code == 200, resp.text
    tool = _tool("update_pain_point")
    before, after = _call(w, "update_pain_point", created["id"], {"title": "Slower export"})
    assert before["owner"]["id"] == w["user_id"] and before["date_identified"] == "2026-03-04"
    _assert_only_changed(tool, before, after, {"title": "Slower export"})
    assert after["owner"]["id"] == w["user_id"]


def test_update_pain_point_clears_an_owner_only_on_an_explicit_null(workspace):
    w = workspace
    created = _post(w, "/pain-points", {
        "pain_point_type_id": _get(w, "/pain-point-types")[0]["id"], "title": "Owned", "priority": "low",
    })
    path = f"/pain-points/{created['id']}"
    tool = _tool("update_pain_point")
    base = _PROJECT_BASE.format(project_id=w["project_id"]) + path
    headers = auth_headers(w["token"])
    owner = {"type": "user", "id": w["user_id"]}
    assert w["client"].put(base, json={**_merged_body(tool, _get(w, path), {}), "owner": owner}, headers=headers).status_code == 200
    _, kept = _call(w, "update_pain_point", created["id"], {"impact": "Some"})
    assert kept["owner"]["id"] == w["user_id"]
    _, cleared = _call(w, "update_pain_point", created["id"], {"owner": None})
    assert cleared["owner"] is None


def test_update_open_question_keeps_every_field_left_out(workspace):
    w = workspace
    created = _post(w, "/open-questions", {
        "question": "Which region?", "context": "EU or US", "evidence": "Legal memo", "priority": "high",
        "due_date": "2026-06-30",
    })
    tool = _tool("update_open_question")
    before, after = _call(w, "update_open_question", created["id"], {"context": "EU, US or both"})
    assert before["due_date"] == "2026-06-30"
    _assert_only_changed(tool, before, after, {"context": "EU, US or both"})


@pytest.mark.parametrize(
    ("collection", "local_name", "create", "changed"),
    [
        (
            "/strategies", "update_strategy",
            {"title": "Grow", "objective": "Enter a market", "rationale": "Demand", "priority": "high",
             "time_horizon": "long_term", "constraints": "Budget"},
            {"objective": "Enter two markets"},
        ),
        (
            "/future-states", "update_future_state",
            {"title": "Live", "current_state": "Pilot", "desired_state": "General release", "target_date": "2027-01-15",
             "outcomes": "Revenue", "assumptions": "Staffing"},
            {"outcomes": "Revenue and retention"},
        ),
        (
            "/guiding-principles", "update_guiding_principle",
            {"name": "Simple", "principle_statement": "Prefer the simpler design", "rationale": "Cost", "priority": "high"},
            {"rationale": "Cost and risk"},
        ),
    ],
)
def test_update_of_a_versioned_record_keeps_every_field_left_out(workspace, collection, local_name, create, changed):
    w = workspace
    created = _post(w, collection, create)
    tool = _tool(local_name)
    before, after = _call(w, local_name, created["id"], {**changed, "change_note": "Reviewed"})
    for name, value in create.items():
        assert before[name] == value, f"{local_name}.{name}"
    _assert_only_changed(tool, before, after, changed)
