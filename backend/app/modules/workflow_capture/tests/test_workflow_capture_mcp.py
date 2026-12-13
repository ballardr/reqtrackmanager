"""
Module: modules.workflow_capture.tests.test_workflow_capture_mcp

The module's MCP tools: every declared tool reaches a real route (a tool whose path or method does not match is dropped
silently from the manifest), and an approval made through the MCP server (the `X-Reqtrack-Client: mcp-server` header) is
held to the project's and organisation's AI approval switches while the same call from the application is not. Each test
has its own organisation.
"""

from __future__ import annotations

from app.modules.registry import build_mcp_tool_manifest
from app.modules.workflow_capture.mcp_tools import build_mcp_tools
from app.modules.workflow_capture.reports import REPORT_DEFINITIONS
from app.modules.workflow_capture.tests._helpers import (
    add_member,
    approve,
    audit_events,
    built_workflow,
    detail,
    grant_project_role,
    make_valid,
    project_base,
    setup,
)
from app.services.report_framework import report_mcp_tools
from tests.conftest import auth_headers

_PREFIX = "/api/v1/projects/{project_id}/modules/workflow_capture"


def _mcp(token: str) -> dict:
    return {**auth_headers(token), "X-Reqtrack-Client": "mcp-server"}


def test_every_declared_tool_reaches_a_route():
    declared = {f"workflow_capture_{t.name}" for t in build_mcp_tools(_PREFIX)}
    declared |= {f"workflow_capture_{t.name}" for t in report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=_PREFIX)}
    live = {t.name for t in build_mcp_tool_manifest() if t.name.startswith("workflow_capture_")}
    assert declared == live
    assert len(live) == 47


def test_the_tools_that_change_a_workflow_are_writes_and_the_reads_are_not():
    tools = {t.name: t for t in build_mcp_tool_manifest() if t.name.startswith("workflow_capture_")}
    reads = {n for n, t in tools.items() if not t.mutates}
    assert {
        "workflow_capture_list_workflows", "workflow_capture_get_workflow", "workflow_capture_check_workflow",
        "workflow_capture_get_linked_records", "workflow_capture_preview_adopt", "workflow_capture_preview_publish",
    } <= reads
    assert "workflow_capture_transition_workflow" not in reads and "workflow_capture_derive_proposal" not in reads


def _person(client, token, org, project, email: str, *roles: str) -> str:
    user_id, member = add_member(client, token, org["id"], project["id"], email)
    for role in roles:
        grant_project_role(client, token, project["id"], user_id, role)
    return member


def _ai_approvals(client, token, org_id: str, project_id: str, enabled: bool) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/advanced-settings", json={"allow_ai_approvals": enabled}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    resp = client.patch(
        f"/api/v1/projects/{project_id}", json={"allow_ai_approvals": enabled}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _move(client, headers: dict, base: str, workflow_id: str, row_version: int, to: str):
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version}, headers=headers,
    )


def _submitted(client, org, project, token, name: str):
    """A submitted workflow and the people involved: `(base, workflow, author,
    approver)`."""
    base = project_base(project["id"])
    author = _person(client, token, org, project, f"{name}.author@example.com", "workflow_author")
    approver = _person(client, token, org, project, f"{name}.approver@example.com", "workflow_approver")
    workflow, *_ = built_workflow(client, author, base)
    make_valid(client, author, base, workflow["id"])
    moved = _move(client, auth_headers(author), base, workflow["id"], detail(client, author, base, workflow["id"])["row_version"], "in_review")
    assert moved.status_code == 200, moved.text
    return base, workflow, author, approver


def test_approving_through_mcp_needs_both_ai_approval_switches_and_is_marked(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Mcp Approve Co")
    base, workflow, author, approver = _submitted(client, org, project, token, "wf.mcp")
    version = detail(client, approver, base, workflow["id"])["row_version"]

    refused = _move(client, _mcp(approver), base, workflow["id"], version, "approved")
    assert refused.status_code == 403 and "AI approval is not enabled" in refused.text
    assert detail(client, approver, base, workflow["id"])["status"] == "in_review"

    resp = client.put(
        f"/api/v1/orgs/{org['id']}/advanced-settings", json={"allow_ai_approvals": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert _move(client, _mcp(approver), base, workflow["id"], version, "approved").status_code == 403

    _ai_approvals(client, token, org["id"], project["id"], True)
    approved = _move(client, _mcp(approver), base, workflow["id"], version, "approved")
    assert approved.status_code == 200, approved.text
    event = next(e for e in audit_events(workflow["id"]) if e.action == "approved")
    assert event.detail is not None and event.detail["via"] == "mcp"


def test_approving_from_the_application_is_not_held_to_the_switches(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Mcp Ui Co")
    base, workflow, _, approver = _submitted(client, org, project, token, "wf.ui")
    version = detail(client, approver, base, workflow["id"])["row_version"]
    approved = _move(client, auth_headers(approver), base, workflow["id"], version, "approved")
    assert approved.status_code == 200, approved.text
    event = next(e for e in audit_events(workflow["id"]) if e.action == "approved")
    assert "via" not in (event.detail or {})


def test_the_other_moves_through_mcp_need_no_ai_approval_switch(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Mcp Moves Co")
    base, workflow, author, _ = _submitted(client, org, project, token, "wf.moves")
    version = detail(client, author, base, workflow["id"])["row_version"]
    withdrawn = _move(client, _mcp(author), base, workflow["id"], version, "draft")
    assert withdrawn.status_code == 200, withdrawn.text
    event = next(e for e in audit_events(workflow["id"]) if e.action == "withdrawn")
    assert event.detail is not None and event.detail["via"] == "mcp"


def test_starting_a_revision_through_mcp_is_marked_and_an_approved_workflow_is_locked(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Mcp Revision Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    approve(client, token, base, workflow["id"])
    edit = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "name": "Changed"}, headers=_mcp(token),
    )
    assert edit.status_code == 409 and "Start a revision" in str(edit.json()["detail"])

    version = detail(client, token, base, workflow["id"])["row_version"]
    started = client.post(
        f"{base}/workflows/{workflow['id']}/start-revision", json={"row_version": version}, headers=_mcp(token),
    )
    assert started.status_code == 200, started.text
    assert (started.json()["status"], started.json()["has_pending_revision"]) == ("draft", True)
    event = next(e for e in audit_events(workflow["id"]) if e.action == "revision_started")
    assert event.detail is not None and event.detail["via"] == "mcp"


def _adopt(client, headers: dict, base: str, workflow_id: str, row_version: int):
    return client.post(
        f"{base}/workflows/{workflow_id}/adopt", json={"row_version": row_version}, headers=headers,
    )


def test_adopting_through_mcp_needs_both_switches(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Mcp Adopt Co")
    base = project_base(project["id"])
    author = _person(client, token, org, project, "wf.adopt.author@example.com", "workflow_author")
    approver = _person(client, token, org, project, "wf.adopt.approver@example.com", "workflow_approver")
    current, *_ = built_workflow(client, author, base, "Order goods")
    make_valid(client, author, base, current["id"])
    for who, to in ((author, "in_review"), (approver, "approved")):
        assert _move(client, auth_headers(who), base, current["id"], detail(client, who, base, current["id"])["row_version"], to).status_code == 200
    derived = client.post(f"{base}/workflows/derive", json={"source_workflow_id": current["id"]}, headers=auth_headers(author))
    proposal = derived.json()
    for who, to in ((author, "in_review"), (approver, "approved")):
        assert _move(client, auth_headers(who), base, proposal["id"], detail(client, who, base, proposal["id"])["row_version"], to).status_code == 200
    version = detail(client, approver, base, proposal["id"])["row_version"]

    refused = _adopt(client, _mcp(approver), base, proposal["id"], version)
    assert refused.status_code == 403 and "AI approval is not enabled" in refused.text
    _ai_approvals(client, token, org["id"], project["id"], True)
    adopted = _adopt(client, _mcp(approver), base, proposal["id"], version)
    assert adopted.status_code == 200, adopted.text
    event = next(e for e in audit_events(proposal["id"]) if e.action == "adopted")
    assert event.detail is not None and event.detail["via"] == "mcp"
