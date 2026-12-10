"""
Module: modules.workflow_capture.tests.test_workflow_capture_connection_routing

The *Connection routing* setting of a workflow, which says whether connections that share a side of a shape merge or are
drawn apart: stored with the workflow, validated, copied by Derive, carried by a project bundle and the list's CSV,
followed by the downloaded BPMN file and pictures, and kept by a version restore. Each test builds its own organisation.
"""

from __future__ import annotations

import re

from app.modules.workflow_capture.bpmn_xml import BpmnDocument
from app.modules.workflow_capture.tests._helpers import (
    add_flow,
    add_step,
    create_workflow,
    detail,
    project_base,
    setup,
)
from tests.conftest import auth_headers


def _put(client, token, base: str, workflow_id: str, **fields):
    current = detail(client, token, base, workflow_id)
    return client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": current["row_version"], **fields}, headers=auth_headers(token),
    )


def _waypoints(xml: str) -> dict[str, list[tuple[int, int]]]:
    """The waypoints of each edge of a BPMN file, by the element it draws."""
    found: dict[str, list[tuple[int, int]]] = {}
    for edge in re.finditer(r'<bpmndi:BPMNEdge id="[^"]*" bpmnElement="([^"]*)">(.*?)</bpmndi:BPMNEdge>', xml, re.S):
        found[edge.group(1)] = [(int(x), int(y)) for x, y in re.findall(r'<di:waypoint x="(-?\d+)" y="(-?\d+)"', edge.group(2))]
    return found


def test_a_workflow_merges_connections_until_told_otherwise_and_rejects_other_values(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Routing Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Default")
    assert workflow["connection_routing"] == "merge" and workflow["content"]["connection_routing"] == "merge"
    assert create_workflow(client, token, base, "Apart", connection_routing="separate")["connection_routing"] == "separate"
    assert client.post(
        f"{base}/workflows", json={"title": "Bad", "connection_routing": "angled"}, headers=auth_headers(token),
    ).status_code == 422
    changed = _put(client, token, base, workflow["id"], connection_routing="separate")
    assert changed.status_code == 200, changed.text
    assert changed.json()["connection_routing"] == "separate" and changed.json()["content"]["connection_routing"] == "separate"
    assert _put(client, token, base, workflow["id"], connection_routing="spread").status_code == 422
    assert detail(client, token, base, workflow["id"])["connection_routing"] == "separate"


def test_the_downloaded_bpmn_file_has_the_waypoints_the_setting_gives(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Routing File Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Pictured")
    wf = f"{base}/workflows/{workflow['id']}"
    ids = {
        name: add_step(client, token, base, workflow["id"], name, step_type=kind)["id"]
        for name, kind in (("Intake", "task"), ("Route", "exclusive_gateway"), ("Approve", "task"), ("Decline", "task"))
    }
    add_flow(client, token, base, workflow["id"], ids["Intake"], ids["Route"])
    add_flow(client, token, base, workflow["id"], ids["Route"], ids["Approve"])
    add_flow(client, token, base, workflow["id"], ids["Route"], ids["Decline"])
    add_flow(client, token, base, workflow["id"], ids["Approve"], ids["Intake"])
    add_flow(client, token, base, workflow["id"], ids["Decline"], ids["Intake"])

    def edges() -> dict[str, list[tuple[int, int]]]:
        found = client.get(f"{wf}/views/bpmn", headers=headers)
        assert found.status_code == 200, found.text
        BpmnDocument.from_text(found.text)
        return _waypoints(found.text)

    merged = edges()
    assert _put(client, token, base, workflow["id"], connection_routing="separate").status_code == 200
    separate = edges()
    assert merged.keys() == separate.keys() and len(merged) >= 5
    assert merged != separate
    picture = client.get(f"{wf}/views/bpmn?format=svg", headers=headers)
    assert picture.status_code == 200 and picture.text.startswith("<svg")


def test_derive_a_bundle_and_the_csv_carry_the_setting(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Routing Carry Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Source", connection_routing="separate")

    derived = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": workflow["id"], "title": "Proposal"}, headers=headers,
    )
    assert derived.status_code == 201, derived.text
    assert derived.json()["connection_routing"] == "separate"

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    copy = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WF Routing Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert copy.status_code in (200, 201), copy.text
    copied = copy.json().get("project", copy.json())
    listed = client.get(f"{project_base(copied['id'])}/workflows", headers=headers).json()
    assert {w["title"]: w["connection_routing"] for w in listed} == {"Source": "separate", "Proposal": "separate"}

    url = f"/api/v1/projects/{project['id']}/records/workflow"
    exported = client.get(f"{url}/export", params={"format": "csv"}, headers=headers)
    assert exported.status_code == 200, exported.text
    assert "connection_routing" in exported.text.splitlines()[0] and ",Separate," in exported.text
    applied = client.post(
        f"{url}/import", files={"file": ("workflows.csv", exported.text.replace(",Separate,", ",Merge,").encode(), "text/csv")},
        params={"dry_run": "false"}, headers=headers,
    )
    assert applied.status_code == 200, applied.text
    assert {w["connection_routing"] for w in client.get(f"{base}/workflows", headers=headers).json()} == {"merge"}


def test_a_saved_version_keeps_the_setting_and_a_restore_returns_it(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Routing Version Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Versioned", connection_routing="separate")
    saved = client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers)
    assert saved.status_code == 201, saved.text
    assert saved.json()["content"]["connection_routing"] == "separate"
    assert _put(client, token, base, workflow["id"], connection_routing="merge").status_code == 200
    current = detail(client, token, base, workflow["id"])
    restored = client.post(
        f"{base}/workflows/{workflow['id']}/versions/{saved.json()['id']}/restore", json={"row_version": current["row_version"]},
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["connection_routing"] == "separate"
