"""
Module: modules.workflow_capture.tests._helpers

Shared set-up for the module's tests: an organisation with the module enabled and a project, members with and without
the authoring roles, and the requests that build a workflow.
"""

from __future__ import annotations

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY
from tests.conftest import (
    auth_headers,
    create_component_and_category,
    create_org_admin_in,
    create_org_user,
    create_project,
    login,
)

KEY = WORKFLOW_CAPTURE_MODULE_KEY


def project_base(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/{KEY}"


def org_base(org_id: str) -> str:
    return f"/api/v1/orgs/{org_id}/modules/{KEY}"


def enable_module(client, token, org_id) -> None:
    resp = client.put(f"/api/v1/orgs/{org_id}/modules/{KEY}", json={"enabled": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text


def setup(client, admin_token, org_name: str):
    """`(org, project, organisation administrator token)` with the module enabled."""
    org, token = create_org_admin_in(client, admin_token, org_name)
    enable_module(client, token, org["id"])
    return org, create_project(client, token, org["id"], f"{org_name} Project", can_be_parent=True), token


def add_member(client, org_admin_token, org_id, project_id, email) -> tuple[str, str]:
    """A project member with no module role: `(user id, token)`."""
    user_id = create_org_user(client, org_admin_token, org_id, email)
    resp = client.post(
        f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": "member"},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text
    return user_id, login(client, email, "Password123!")


def grant_project_role(client, token, project_id, user_id, role_key) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/members/{user_id}/module-roles",
        json={"module_key": KEY, "role_key": role_key}, headers=auth_headers(token),
    )
    assert resp.status_code == 204, resp.text


def grant_org_role(client, token, org_id, user_id, role_key) -> None:
    resp = client.post(
        f"/api/v1/orgs/{org_id}/users/{user_id}/module-roles",
        json={"module_key": KEY, "role_key": role_key}, headers=auth_headers(token),
    )
    assert resp.status_code == 204, resp.text


def create_workflow(client, token, base: str, title: str = "Order goods", **fields) -> dict:
    resp = client.post(f"{base}/workflows", json={"title": title, **fields}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def add_step(client, token, base: str, workflow_id: str, name: str, **fields) -> dict:
    resp = client.post(f"{base}/workflows/{workflow_id}/steps", json={"name": name, **fields}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def add_flow(client, token, base: str, workflow_id: str, source: str, target: str, **fields) -> dict:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/flows", json={"source_step_id": source, "target_step_id": target, **fields},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def built_workflow(client, token, base: str, title: str = "Order goods") -> tuple[dict, dict, dict]:
    """A workflow that passes the flow check's activity rule, with two steps, the first with a failure path to the second:
    `(workflow, first, second)`."""
    workflow = create_workflow(client, token, base, title, default_failure_description="Tell the requester.")
    first = add_step(client, token, base, workflow["id"], "Raise the order", step_type="user_task")
    second = add_step(client, token, base, workflow["id"], "Approve the order")
    add_flow(client, token, base, workflow["id"], first["id"], second["id"], label="Submitted", flow_kind="failure")
    return workflow, first, second


def detail(client, token, base: str, workflow_id: str) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def move_to(client, token, base: str, workflow_id: str, to: str, comment: str = ""):
    """Requests a move of the workflow at its current `row_version`; returns the response."""
    current = detail(client, token, base, workflow_id)
    return client.post(
        f"{base}/workflows/{workflow_id}/transition",
        json={"to": to, "row_version": current["row_version"], "comment": comment}, headers=auth_headers(token),
    )


def approve(client, token, base: str, workflow_id: str, comment: str = "") -> dict:
    """Approves a draft workflow: through Under review where the project uses that step, directly where it does not. The
    person needs the approver role; returns the approved workflow."""
    if "under_review" in detail(client, token, base, workflow_id)["allowed_next_statuses"]:
        submitted = move_to(client, token, base, workflow_id, "under_review")
        assert submitted.status_code == 200, submitted.text
    resp = move_to(client, token, base, workflow_id, "approved", comment)
    assert resp.status_code == 200, resp.text
    return resp.json()


def start_revision(client, token, base: str, workflow_id: str) -> dict:
    """Starts a revision of an Approved workflow; returns the draft revision."""
    current = detail(client, token, base, workflow_id)
    resp = client.post(
        f"{base}/workflows/{workflow_id}/start-revision", json={"row_version": current["row_version"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def revising_workflow(client, token, base: str, title: str = "Order goods") -> dict:
    """A workflow that was approved and now holds a draft revision: a step may call it (its approved version is in use)
    and it accepts edits."""
    workflow = built_workflow(client, token, base, title)[0]
    approve(client, token, base, workflow["id"])
    return start_revision(client, token, base, workflow["id"])


def skip_review(client, token, project_id: str) -> None:
    """Turns the optional Under review step off for a project, so a draft is approved directly."""
    resp = client.put(
        f"/api/v1/projects/{project_id}/lifecycles/workflow", json={"disabled_states": ["under_review"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def make_valid(client, token, base: str, workflow_id: str) -> None:
    """Gives a workflow what the flow check asks of it: a default failure mode and an event at each end, which the
    outline connects to the steps between them."""
    headers = auth_headers(token)
    current = detail(client, token, base, workflow_id)
    resp = client.put(
        f"{base}/workflows/{workflow_id}",
        json={"row_version": current["row_version"], "default_failure_description": "Tell the requester."},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    steps = [s for s in current["content"]["steps"] if s["parent_step_id"] is None]
    if not steps or steps[0]["step_type"] != "event":
        add_step(client, token, base, workflow_id, "Begin", step_type="event", position=0)
    if not steps or steps[-1]["step_type"] != "event":
        add_step(client, token, base, workflow_id, "Done", step_type="event")


def audit_events(entity_id: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return db.query(AuditEvent).filter(AuditEvent.entity_id == str(entity_id)).order_by(AuditEvent.created_at, AuditEvent.id).all()
    finally:
        db.close()


def link(client, token, project_id: str, artefact_type: str, artefact_id: str, other_type: str, other_id: str,
         link_type: str, org_id: str):
    """Links two records with the organisation's link type named `link_type`."""
    types = client.get(f"/api/v1/orgs/{org_id}/link-types", headers=auth_headers(token)).json()
    link_type_id = next(row["id"] for row in types if row["forward_name"] == link_type)
    return client.post(
        f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/links",
        json={"link_type_id": link_type_id, "direction": "outgoing", "other_type": other_type, "other_id": other_id},
        headers=auth_headers(token),
    )


def requirement(client, token, project_id: str, name: str = "Orders are approved") -> str:
    """A requirement of the project; returns its id."""
    component, category = create_component_and_category(client, token, project_id)
    resp = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component, "category_id": category},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def pain_point(client, token, project_id: str, title: str) -> dict:
    base = f"/api/v1/projects/{project_id}/modules/context_strategy"
    types = client.get(f"{base}/pain-point-types", headers=auth_headers(token)).json()
    resp = client.post(
        f"{base}/pain-points", json={"pain_point_type_id": types[0]["id"], "title": title}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def enable_pain_points(client, token, org_id: str) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/context_strategy", json={"enabled": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def occurs_at(client, token, org: dict, project: dict, pain_point: dict, step: dict) -> None:
    made = link(
        client, token, project["id"], "pain_point", pain_point["id"], "workflow_step", step["id"], "Occurs at", org["id"],
    )
    assert made.status_code == 201, made.text
