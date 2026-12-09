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


def add_diagram(client, token, base: str, workflow_id: str, name: str = "Outline", **fields) -> dict:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/diagrams", json={"name": name, **fields}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def add_step(client, token, base: str, workflow_id: str, diagram_id: str, name: str, **fields) -> dict:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}/steps", json={"name": name, **fields},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def built_workflow(client, token, base: str, title: str = "Order goods") -> tuple[dict, dict, dict, dict]:
    """A workflow that passes the flow check, with one written diagram of two steps, the first with a failure path to the
    second: `(workflow, diagram, first, second)`."""
    workflow = create_workflow(client, token, base, title, default_failure_description="Tell the requester.")
    diagram = add_diagram(client, token, base, workflow["id"])
    first = add_step(client, token, base, workflow["id"], diagram["id"], "Raise the order", step_type="user_task")
    second = add_step(client, token, base, workflow["id"], diagram["id"], "Approve the order")
    resp = client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/flows",
        json={
            "source_step_id": first["id"], "target_step_id": second["id"], "label": "Submitted", "flow_kind": "failure",
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return workflow, diagram, first, second


def detail(client, token, base: str, workflow_id: str) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def make_valid(client, token, base: str, workflow_id: str) -> None:
    """Gives a workflow what the flow check asks of its first diagram: a default failure mode, a start and an end event,
    and the connections from and to them."""
    headers = auth_headers(token)
    current = detail(client, token, base, workflow_id)
    resp = client.put(
        f"{base}/workflows/{workflow_id}",
        json={"row_version": current["row_version"], "default_failure_description": "Tell the requester."},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    diagram = current["diagrams"][0]
    sequence = [f for f in diagram["flows"] if f["flow_kind"] == "sequence"]
    entered = {f["target_step_id"] for f in sequence}
    left = {f["source_step_id"] for f in sequence}
    types = {s["step_type"] for s in diagram["steps"]}

    def connect(source: str, target: str) -> None:
        made = client.post(
            f"{base}/workflows/{workflow_id}/diagrams/{diagram['id']}/flows",
            json={"source_step_id": source, "target_step_id": target}, headers=headers,
        )
        assert made.status_code == 201, made.text

    if "start_event" not in types:
        start = add_step(client, token, base, workflow_id, diagram["id"], "Begin", step_type="start_event")
        connect(start["id"], next(s["id"] for s in diagram["steps"] if s["id"] not in entered))
    if "end_event" not in types:
        end = add_step(client, token, base, workflow_id, diagram["id"], "Done", step_type="end_event")
        for step in diagram["steps"]:
            if step["id"] not in left:
                connect(step["id"], end["id"])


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
