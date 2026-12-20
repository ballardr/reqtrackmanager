"""
Module: modules.workflow_capture.tests.test_workflow_capture_lock

The lock on an Approved workflow and the Start revision move that opens it: every write route of the module is
classified (locked, or open with its reason) so a new route cannot skip the lock, each locked route answers 409 with the
message that names Start revision, and what stays open stays open. Each test has its own organisation.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.main import app
from app.modules.workflow_capture.tests._helpers import (
    add_flow,
    approve,
    audit_events,
    built_workflow,
    detail,
    project_base,
    setup,
    start_revision,
)
from tests.conftest import auth_headers

_PREFIX = "/api/v1/projects/{project_id}/modules/workflow_capture"
_LOCK_MESSAGE = "Start a revision to change it"

#: A request to send: keyword arguments of `client.request`, built from the ids of the Approved workflow.
Ids = dict[str, Any]
Call = Callable[[Ids], dict[str, Any]]


def _json(body: dict[str, Any]) -> dict[str, Any]:
    return {"json": body}


#: Routes that change a workflow's settings or content: each is refused while the workflow is Approved.
LOCKED: dict[tuple[str, str], Call] = {
    ("PUT", "/workflows/{workflow_id}"): lambda i: _json({"row_version": i["row_version"], "title": "Changed"}),
    ("PUT", "/workflows/{workflow_id}/views"): lambda i: _json({"hidden_views": ["blueprint"]}),
    ("PUT", "/workflows/{workflow_id}/places"): lambda i: _json({"places": {"auto-start-top-none": {"x": 10, "y": 10}}}),
    ("POST", "/workflows/{workflow_id}/steps"): lambda i: _json({"name": "Another step"}),
    ("PUT", "/steps/{step_id}"): lambda i: _json({"row_version": i["step_version"], "name": "Renamed"}),
    ("DELETE", "/steps/{step_id}"): lambda i: {},
    ("PUT", "/steps/{step_id}/move"): lambda i: _json({"position": 1}),
    ("POST", "/workflows/{workflow_id}/flows"): lambda i: _json({"source_step_id": i["step_id"], "target_step_id": i["other_step_id"]}),
    ("PUT", "/workflows/{workflow_id}/flows/{flow_id}"): lambda i: _json({"label": "Changed"}),
    ("DELETE", "/workflows/{workflow_id}/flows/{flow_id}"): lambda i: {},
    ("POST", "/workflows/{workflow_id}/lanes"): lambda i: _json({"name": "Another lane"}),
    ("PUT", "/workflows/{workflow_id}/lanes/{lane_id}"): lambda i: _json({"name": "Renamed"}),
    ("DELETE", "/workflows/{workflow_id}/lanes/{lane_id}"): lambda i: {},
    ("PUT", "/workflows/{workflow_id}/lanes/{lane_id}/actor"): lambda i: _json({"actor": {"type": "persona", "id": i["persona_id"]}}),
    ("POST", "/workflows/{workflow_id}/areas"): lambda i: _json({"name": "Another area"}),
    ("POST", "/workflows/{workflow_id}/areas/standard"): lambda i: {},
    ("PUT", "/workflows/{workflow_id}/areas/{area_id}"): lambda i: _json({"name": "Renamed"}),
    ("DELETE", "/workflows/{workflow_id}/areas/{area_id}"): lambda i: {},
    ("POST", "/workflows/{workflow_id}/stages"): lambda i: _json({"name": "Another stage"}),
    ("PUT", "/workflows/{workflow_id}/stages/{stage_id}"): lambda i: _json({"name": "Renamed"}),
    ("DELETE", "/workflows/{workflow_id}/stages/{stage_id}"): lambda i: {},
}

#: Routes that stay open on an Approved workflow, with why. Each has a test of its own behaviour.
OPEN: dict[tuple[str, str], str] = {
    ("PUT", "/content-settings"): "a project setting, not a workflow",
    ("PUT", "/review-settings"): "a project setting, not a workflow",
    ("PUT", "/type-settings"): "a project setting, not a workflow",
    ("PUT", "/step-type-settings"): "a project setting, not a workflow",
    ("POST", "/workflow-types"): "the project's type list, not a workflow",
    ("PUT", "/workflow-types/{type_ref_id}"): "the project's type list, not a workflow",
    ("DELETE", "/workflow-types/{type_ref_id}"): "the project's type list, not a workflow",
    ("POST", "/workflow-types/restore"): "the project's type list, not a workflow",
    ("POST", "/steps/{record_id}/comments"): "comments are not content",
    ("POST", "/workflows/{record_id}/comments"): "comments are not content",
    ("POST", "/workflows"): "creates another workflow",
    ("POST", "/workflows/copy"): "creates another workflow and reads the source",
    ("POST", "/workflows/{workflow_id}/archive"): "a flag and a withdrawal that Archive records; an approved workflow is never edited",
    ("POST", "/workflows/{workflow_id}/unarchive"): "clears the flag and reinstates inside the window",
    ("POST", "/workflows/{workflow_id}/supersede"): "a link to another workflow, not content; it archives the replaced one",
    ("DELETE", "/workflows/{workflow_id}/supersede/{replaced_workflow_id}"): "removes a link, not content",
    ("POST", "/workflows/{workflow_id}/addresses"): "a link to a record, not content",
    ("POST", "/workflows/import-bpmn"): "creates another workflow",
    ("POST", "/workflows/import-bpmn/preview"): "reads a file and changes nothing",
    ("DELETE", "/workflows/{workflow_id}"): "refused for any workflow that is not a draft",
    ("POST", "/workflows/{workflow_id}/files"): "attachments are not content",
    ("DELETE", "/workflows/{workflow_id}/files/{file_id}"): "attachments are not content",
    ("POST", "/workflows/{workflow_id}/discard-revision"): "ends a revision; refused where none is pending",
    ("POST", "/workflows/{workflow_id}/publish"): "copies from this workflow and starts a revision of the target",
    ("POST", "/workflows/{workflow_id}/start-revision"): "the move that opens the lock",
    ("POST", "/workflows/{workflow_id}/transition"): "a move of the status",
    ("POST", "/workflows/{workflow_id}/versions"): "keeps a copy of the content and changes nothing in it",
    ("POST", "/workflows/{workflow_id}/versions/{version_id}/restore"): "starts a revision itself",
}


def _write_routes() -> set[tuple[str, str]]:
    found = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith(_PREFIX):
            continue
        for method in getattr(route, "methods", None) or ():
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                found.add((method, path[len(_PREFIX):]))
    return found


def test_every_write_route_of_the_module_is_classified():
    classified = set(LOCKED) | set(OPEN)
    routes = _write_routes()
    assert routes - classified == set(), "Classify each new write route as LOCKED or OPEN, with the reason."
    assert classified - routes == set(), "A classified route no longer exists."
    assert not set(LOCKED) & set(OPEN)


def _approved_with_everything(client, token, base: str, org_id: str, project_id: str) -> Ids:
    """x"""
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base)
    wf = f"{base}/workflows/{workflow['id']}"
    flow = add_flow(client, token, base, workflow["id"], second["id"], first["id"], label="Back")
    lane = client.post(f"{wf}/lanes", json={"name": "Buyer"}, headers=headers).json()
    area = client.post(f"{wf}/areas", json={"name": "Front of house"}, headers=headers).json()
    stage = client.post(f"{wf}/stages", json={"name": "Request"}, headers=headers).json()
    resp = client.put(f"/api/v1/orgs/{org_id}/modules/stakeholders", json={"enabled": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    persona = client.post(
        f"/api/v1/projects/{project_id}/modules/stakeholders/personas", json={"name": "Shopper"}, headers=headers,
    )
    assert persona.status_code == 201, persona.text
    approve(client, token, base, workflow["id"])
    return {
        "persona_id": persona.json()["id"],
        "workflow_id": workflow["id"], "step_id": first["id"], "other_step_id": second["id"], "flow_id": flow["id"],
        "lane_id": lane["id"], "area_id": area["id"], "stage_id": stage["id"],
        "row_version": detail(client, token, base, workflow["id"])["row_version"],
        "step_version": detail(client, token, base, workflow["id"])["content"]["steps"][0]["row_version"],
    }


def test_every_change_route_refuses_an_approved_workflow_and_names_start_revision(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Lock Walker Co")
    base = project_base(project["id"])
    ids = _approved_with_everything(client, token, base, org["id"], project["id"])
    before = detail(client, token, base, ids["workflow_id"])
    refused: list[str] = []
    for (method, template), build in LOCKED.items():
        resp = client.request(method, base + template.format(**ids), headers=auth_headers(token), **build(ids))
        if resp.status_code != 409 or _LOCK_MESSAGE not in resp.text:
            refused.append(f"{method} {template}: {resp.status_code} {resp.text[:120]}")
    assert refused == [], "\n".join(refused)
    after = detail(client, token, base, ids["workflow_id"])
    assert (after["row_version"], after["status"], after["title"]) == (before["row_version"], "approved", before["title"])
    assert after["content"] == before["content"]


def test_start_revision_opens_the_workflow_keeps_the_approved_version_and_is_audited(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Revision Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    approved = approve(client, token, base, workflow["id"])
    assert approved["status"] == "approved"

    started = start_revision(client, token, base, workflow["id"])
    assert (started["status"], started["has_pending_revision"]) == ("draft", True)
    assert started["revision"] == {"approved_version_no": 2} and started["shown_version"] is None
    renamed = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "name": "Raise the request"},
        headers=auth_headers(token),
    )
    assert renamed.status_code == 200, renamed.text
    served = client.get(f"{base}/workflows/{workflow['id']}", params={"view": "approved"}, headers=auth_headers(token)).json()
    assert "Raise the order" in [s["name"] for s in served["content"]["steps"]]
    assert [e.action for e in audit_events(workflow["id"])].count("revision_started") == 1


def test_start_revision_is_refused_for_a_workflow_that_is_not_approved_and_for_a_stale_page(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Revision Refused Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, *_ = built_workflow(client, token, base)
    version = detail(client, token, base, workflow["id"])["row_version"]
    url = f"{base}/workflows/{workflow['id']}/start-revision"
    assert client.post(url, json={"row_version": version}, headers=headers).status_code == 409

    approve(client, token, base, workflow["id"])
    assert client.post(url, json={"row_version": version}, headers=headers).status_code == 409
    current = detail(client, token, base, workflow["id"])["row_version"]
    assert client.post(url, json={"row_version": current}, headers=headers).status_code == 200


def test_what_stays_open_on_an_approved_workflow_stays_open(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Lock Open Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    ids = _approved_with_everything(client, token, base, org["id"], project["id"])
    comment = client.post(f"{base}/workflows/{ids['workflow_id']}/comments", json={"body": "Looks right."}, headers=headers)
    assert comment.status_code in (200, 201), comment.text
    attached = client.post(
        f"{base}/workflows/{ids['workflow_id']}/files", files={"file": ("a.txt", b"a", "text/plain")}, headers=headers,
    )
    assert attached.status_code == 201, attached.text
    removed = client.delete(f"{base}/workflows/{ids['workflow_id']}/files/{attached.json()['id']}", headers=headers)
    assert removed.status_code == 204, removed.text
    kept = client.post(f"{base}/workflows/{ids['workflow_id']}/versions", json={}, headers=headers)
    assert kept.status_code == 201, kept.text
    tagged = client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{ids['workflow_id']}/tags", json={"tags": ["Core"]},
        headers=headers,
    )
    assert tagged.status_code == 200, tagged.text
    archived = client.post(
        f"{base}/workflows/{ids['workflow_id']}/transition",
        json={"to": "archived", "row_version": detail(client, token, base, ids["workflow_id"])["row_version"]},
        headers=headers,
    )
    assert archived.status_code == 200, archived.text
