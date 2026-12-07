"""The `stages` toolset of the MCP server: the tools resolve against real routes in the `stages` toolset, the AI-approval
gate on a stage or component move (each status kind, both levels of the opt-in, the uniform 403 for a caller without the
right, the audit marker), duplicate names answering 409 on create, a stage update that sends only some fields and the
per-stage usage preview."""

from __future__ import annotations

import re

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.services.mcp_core_tools import build_core_mcp_tool_manifest
from tests.conftest import auth_headers, create_component_and_category, create_org_user, create_project, login


def _mcp(token: str) -> dict:
    return {**auth_headers(token), "X-Reqtrack-Client": "mcp-server"}


def _url(project_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/{tail}"


def _stage(client, token, project_id) -> dict:
    return client.get(_url(project_id, "stages"), headers=auth_headers(token)).json()[0]


def _phase_id(client, token, project_id, stage: dict, name: str) -> str:
    workflows = client.get(_url(project_id, "stage-workflows"), headers=auth_headers(token)).json()
    workflow = next(w for w in workflows if w["id"] == stage["workflow_id"])
    return next(p["id"] for p in workflow["phases"] if p["name"] == name)


def _move(client, headers, project_id, stage_id, phase_id):
    return client.post(_url(project_id, f"stages/{stage_id}/transition"), json={"phase_id": phase_id}, headers=headers)


def _flags(client, token, org_id, project_id, *, org: bool, project: bool) -> None:
    assert client.put(f"/api/v1/orgs/{org_id}/advanced-settings", json={"allow_ai_approvals": org}, headers=auth_headers(token)).status_code == 200
    assert client.patch(_url(project_id), json={"allow_ai_approvals": project}, headers=auth_headers(token)).status_code == 200


def _audit(entity_type: str, entity_id: str, action: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.query(AuditEvent).filter_by(entity_type=entity_type, entity_id=entity_id, action=action)
                    .order_by(AuditEvent.created_at, AuditEvent.id))
    finally:
        db.close()


STAGE_TOOLS = {
    "create_stage", "update_stage", "delete_stage", "get_stage_usage", "set_stage_status", "list_stage_workflows",
    "create_stage_workflow", "replace_stage_workflow", "delete_stage_workflow", "list_organization_stage_workflows",
    "create_organization_stage_workflow", "replace_organization_stage_workflow", "delete_organization_stage_workflow",
    "get_component_stage_statuses", "set_component_statuses_mode", "update_component_stage_track",
    "set_component_stage_status", "get_status_schedule", "set_status_schedule", "set_status_reminder_days",
}


def test_every_stage_tool_resolves_in_the_stages_toolset():
    resolved = {tool.name: tool for tool in build_core_mcp_tool_manifest()}
    assert STAGE_TOOLS <= set(resolved)
    assert {resolved[name].toolset for name in STAGE_TOOLS} == {"stages"}
    assert resolved["get_stage_usage"].mutates is False and resolved["set_stage_status"].mutates is True


def test_stage_tool_descriptions_call_a_workflow_position_a_status():
    for tool in build_core_mcp_tool_manifest():
        if tool.toolset == "stages":
            text = " ".join([tool.description, *(p["description"] for p in tool.params)]).lower()
            assert "phase" not in re.sub(r"`?phases?(_id)?`?", "", text), tool.name  # the field names keep the stored word


# --- the gate on a stage move -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "gated"),
    [("Review", False), ("Approved", True), ("Completed", True), ("Archived", False)],
)
def test_an_mcp_stage_move_into_each_kind_is_gated_only_when_it_approves_or_completes(client, admin_token, org_id, target, gated):
    project = create_project(client, admin_token, org_id, f"Gate {target}")
    stage = _stage(client, admin_token, project["id"])
    phase = _phase_id(client, admin_token, project["id"], stage, target)

    refused = _move(client, _mcp(admin_token), project["id"], stage["id"], phase)
    if gated:
        assert refused.status_code == 403 and "AI approval is not enabled" in refused.text
        _flags(client, admin_token, org_id, project["id"], org=True, project=True)
        allowed = _move(client, _mcp(admin_token), project["id"], stage["id"], phase)
        assert allowed.status_code == 200, allowed.text
        events = _audit("project_stage", stage["id"], "approved" if target == "Approved" else "completed")
        assert events[-1].detail is not None and events[-1].detail["via"] == "mcp"
    else:
        assert refused.status_code == 200, refused.text
        assert all("via" not in (e.detail or {}) or e.detail["via"] == "mcp" for e in _audit("project_stage", stage["id"], "status_changed"))


@pytest.mark.parametrize(("org_on", "project_on"), [(True, False), (False, True), (False, False)])
def test_both_levels_of_the_opt_in_are_needed_for_a_gated_stage_move(client, admin_token, org_id, org_on, project_on):
    project = create_project(client, admin_token, org_id, "Both levels")
    stage = _stage(client, admin_token, project["id"])
    _flags(client, admin_token, org_id, project["id"], org=org_on, project=project_on)
    resp = _move(client, _mcp(admin_token), project["id"], stage["id"], _phase_id(client, admin_token, project["id"], stage, "Approved"))
    assert resp.status_code == 403
    assert _stage(client, admin_token, project["id"])["phase_name"] == "Scoping"


def test_leaving_a_locked_status_over_mcp_is_gated_and_a_person_is_not(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Leaving locked")
    stage = _stage(client, admin_token, project["id"])
    approved = _phase_id(client, admin_token, project["id"], stage, "Approved")
    review = _phase_id(client, admin_token, project["id"], stage, "Review")
    assert _move(client, auth_headers(admin_token), project["id"], stage["id"], approved).status_code == 200

    assert _move(client, _mcp(admin_token), project["id"], stage["id"], review).status_code == 403
    assert _stage(client, admin_token, project["id"])["phase_name"] == "Approved"
    assert _move(client, auth_headers(admin_token), project["id"], stage["id"], review).status_code == 200


def test_a_move_by_a_person_is_unaffected_by_the_opt_in_and_leaves_no_via_marker(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Person moves")
    stage = _stage(client, admin_token, project["id"])
    resp = _move(client, auth_headers(admin_token), project["id"], stage["id"], _phase_id(client, admin_token, project["id"], stage, "Approved"))
    assert resp.status_code == 200
    assert "via" not in (_audit("project_stage", stage["id"], "approved")[-1].detail or {})


def test_a_caller_without_the_right_gets_the_uniform_403_not_the_opt_in_message(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Uniform 403")
    stage = _stage(client, admin_token, project["id"])
    user_id = create_org_user(client, admin_token, org_id, "gate-viewer@example.com")
    granted = client.post(_url(project["id"], "roles"), json={"user_id": user_id, "role": "stakeholder"}, headers=auth_headers(admin_token))
    assert granted.status_code in (200, 201, 204), granted.text
    token = login(client, "gate-viewer@example.com", "Password123!")
    approved = _phase_id(client, admin_token, project["id"], stage, "Approved")
    for flags in (False, True):
        _flags(client, admin_token, org_id, project["id"], org=flags, project=flags)
        resp = _move(client, _mcp(token), project["id"], stage["id"], approved)
        assert resp.status_code == 403 and resp.json()["detail"] == "Insufficient project permissions."


# --- the gate on a component move ---------------------------------------------------------------------------------------


def _component_world(client, token, org_id, name):
    project = create_project(client, token, org_id, name)
    assert client.put(_url(project["id"], "component-phases-settings"), json={"mode": "on"}, headers=auth_headers(token)).status_code == 200
    component = client.post(_url(project["id"], "components"), json={"name": "Software", "prefix": "SW"}, headers=auth_headers(token)).json()
    return project, component, _stage(client, token, project["id"])


def _move_track(client, headers, project_id, component_id, stage, phase_id):
    return client.post(
        _url(project_id, f"components/{component_id}/stages/{stage['id']}/transition"), json={"phase_id": phase_id}, headers=headers,
    )


@pytest.mark.parametrize(("target", "gated"), [("Review", False), ("Approved", True), ("Completed", True)])
def test_an_mcp_component_move_is_gated_like_a_stage_move(client, admin_token, org_id, target, gated):
    project, component, stage = _component_world(client, admin_token, org_id, f"Track gate {target}")
    phase = _phase_id(client, admin_token, project["id"], stage, target)
    resp = _move_track(client, _mcp(admin_token), project["id"], component["id"], stage, phase)
    if not gated:
        assert resp.status_code == 200, resp.text
        return
    assert resp.status_code == 403 and "AI approval is not enabled" in resp.text
    _flags(client, admin_token, org_id, project["id"], org=True, project=True)
    resp = _move_track(client, _mcp(admin_token), project["id"], component["id"], stage, phase)
    assert resp.status_code == 200, resp.text
    db = SessionLocal()
    try:
        events = db.query(AuditEvent).filter(
            AuditEvent.entity_type == "component_stage_state", AuditEvent.project_id == project["id"],
            AuditEvent.action == ("approved" if target == "Approved" else "completed"),
        ).all()
    finally:
        db.close()
    assert events and events[-1].detail is not None and events[-1].detail.get("via") == "mcp"


# --- duplicate names ----------------------------------------------------------------------------------------------------


def test_creating_a_stage_with_an_existing_name_answers_409_and_adds_nothing(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Duplicate stage")
    first = client.post(_url(project["id"], "stages"), json={"name": "Build"}, headers=auth_headers(admin_token))
    assert first.status_code == 201
    again = client.post(_url(project["id"], "stages"), json={"name": " build "}, headers=auth_headers(admin_token))
    assert again.status_code == 409
    assert [s["name"] for s in client.get(_url(project["id"], "stages"), headers=auth_headers(admin_token)).json()].count("Build") == 1


def test_creating_a_component_or_category_with_an_existing_name_answers_409(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Duplicate structure")
    headers = auth_headers(admin_token)
    component = client.post(_url(project["id"], "components"), json={"name": "Platform"}, headers=headers)
    assert component.status_code == 201
    assert client.post(_url(project["id"], "components"), json={"name": "platform"}, headers=headers).status_code == 409
    other = client.post(_url(project["id"], "components"), json={"name": "Hardware"}, headers=headers).json()
    category = {"name": "Power", "component_id": component.json()["id"]}
    assert client.post(_url(project["id"], "categories"), json=category, headers=headers).status_code == 201
    assert client.post(_url(project["id"], "categories"), json=category, headers=headers).status_code == 409
    assert client.post(_url(project["id"], "categories"), json={**category, "component_id": other["id"]}, headers=headers).status_code == 201
    assert len(client.get(_url(project["id"], "components"), headers=headers).json()) == 2


def test_existing_duplicate_stage_names_are_left_alone_by_a_rename_of_another_field(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Existing duplicates")
    headers = auth_headers(admin_token)
    stage = client.post(_url(project["id"], "stages"), json={"name": "Later"}, headers=headers).json()
    me = client.get("/api/v1/auth/me", headers=headers).json()
    resp = client.patch(_url(project["id"], f"stages/{stage['id']}"), json={"owner": {"type": "user", "id": me["id"]}}, headers=headers)
    assert resp.status_code == 200 and resp.json()["name"] == "Later" and resp.json()["owner"] is not None


# --- a partial stage update ---------------------------------------------------------------------------------------------


def test_a_stage_update_without_a_name_keeps_the_name_and_logs_no_rename(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Partial update")
    stage = _stage(client, admin_token, project["id"])
    me = client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).json()
    resp = client.patch(
        _url(project["id"], f"stages/{stage['id']}"), json={"owner": {"type": "user", "id": me["id"]}}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200 and resp.json()["name"] == stage["name"]
    assert _audit("project_stage", stage["id"], "renamed") == []
    cleared = client.patch(_url(project["id"], f"stages/{stage['id']}"), json={"owner": None}, headers=auth_headers(admin_token))
    assert cleared.status_code == 200 and cleared.json()["owner"] is None and cleared.json()["name"] == stage["name"]


# --- the per-stage usage preview ----------------------------------------------------------------------------------------


def test_the_usage_preview_counts_what_the_stage_holds(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Usage preview")
    headers = auth_headers(admin_token)
    stage = _stage(client, admin_token, project["id"])
    empty = client.get(_url(project["id"], f"stages/{stage['id']}/usage"), headers=headers).json()
    assert empty == {
        "stage_id": stage["id"], "requirements": 0, "change_request_proposals": 0, "component_tracks": 0,
        "status_schedule_rows": 0, "baselines": 0, "can_delete": False,
        "delete_blocked_reason": "A project always has at least one stage, so its only stage cannot be deleted.",
    }

    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    created = client.post(
        _url(project["id"], "requirements"), json={"name": "Boot fast", "component_id": component_id, "category_id": category_id},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert client.post(_url(project["id"], "stages"), json={"name": "Next"}, headers=headers).status_code == 201
    assert client.put(
        _url(project["id"], f"stages/{stage['id']}/phase-plan"),
        json={"phase_id": stage["phase_id"], "expected_from": "2026-12-01", "expected_to": "2026-12-31"}, headers=headers,
    ).status_code == 200

    preview = client.get(_url(project["id"], f"stages/{stage['id']}/usage"), headers=headers).json()
    assert preview["requirements"] == 1 and preview["status_schedule_rows"] == 1
    assert preview["can_delete"] is True and preview["delete_blocked_reason"] is None

    approved = _phase_id(client, admin_token, project["id"], stage, "Approved")
    assert _move(client, headers, project["id"], stage["id"], approved).status_code == 200
    blocked = client.get(_url(project["id"], f"stages/{stage['id']}/usage"), headers=headers).json()
    assert blocked["baselines"] == 1 and blocked["can_delete"] is False
    assert "baseline" in blocked["delete_blocked_reason"]


def test_the_usage_preview_is_for_project_members_and_the_stages_own_project(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Usage access")
    other = create_project(client, admin_token, org_id, "Usage elsewhere")
    stage = _stage(client, admin_token, project["id"])
    assert client.get(_url(other["id"], f"stages/{stage['id']}/usage"), headers=auth_headers(admin_token)).status_code == 404
    create_org_user(client, admin_token, org_id, "usage-preview-outsider@example.com")
    token = login(client, "usage-preview-outsider@example.com", "Password123!")
    assert client.get(_url(project["id"], f"stages/{stage['id']}/usage"), headers=auth_headers(token)).status_code in (403, 404)
