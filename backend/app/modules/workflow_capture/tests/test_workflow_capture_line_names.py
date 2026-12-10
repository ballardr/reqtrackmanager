"""
Module: modules.workflow_capture.tests.test_workflow_capture_line_names

The *Line names* setting of a workflow, which says where its service blueprint writes the names of the lines between
areas: stored with the workflow, validated, kept by a version, copied by Derive, carried by a project bundle and the
list's CSV, and followed by the downloaded picture. Each test builds its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    built_workflow,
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


def test_a_workflow_names_its_lines_in_the_header_column_until_told_otherwise_and_rejects_other_values(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Line Names Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Default")
    assert workflow["line_names"] == "header" and workflow["content"]["line_names"] == "header"
    assert create_workflow(client, token, base, "Right", line_names="right")["line_names"] == "right"
    assert client.post(
        f"{base}/workflows", json={"title": "Bad", "line_names": "left"}, headers=auth_headers(token),
    ).status_code == 422
    changed = _put(client, token, base, workflow["id"], line_names="hidden")
    assert changed.status_code == 200, changed.text
    assert changed.json()["line_names"] == "hidden" and changed.json()["content"]["line_names"] == "hidden"
    assert _put(client, token, base, workflow["id"], line_names="elsewhere").status_code == 422
    assert detail(client, token, base, workflow["id"])["line_names"] == "hidden"


def test_the_downloaded_blueprint_follows_the_setting(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Line Picture Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, *_ = built_workflow(client, token, base, "Pictured")
    wf = f"{base}/workflows/{workflow['id']}"
    assert client.post(f"{wf}/areas/standard", headers=headers).status_code in (200, 201)
    lane = client.post(f"{wf}/lanes", json={"name": "Staff"}, headers=headers)
    assert lane.status_code == 201, lane.text
    areas = client.get(wf, headers=headers).json()["content"]["areas"]
    back = next(a for a in areas if a["name"] == "Backstage actions")
    moved = client.put(f"{wf}/lanes/{lane.json()['id']}", json={"area_id": back["id"]}, headers=headers)
    assert moved.status_code == 200, moved.text

    def picture() -> str:
        found = client.get(f"{wf}/views/blueprint", headers=headers)
        assert found.status_code == 200, found.text
        return found.text

    assert "Line of internal interaction" in picture()
    assert _put(client, token, base, workflow["id"], line_names="right").status_code == 200
    right = picture()
    assert 'text-anchor="end"' in right and "Line of internal interaction" in right
    assert _put(client, token, base, workflow["id"], line_names="hidden").status_code == 200
    assert "Line of internal interaction" not in picture()


def test_derive_a_version_a_bundle_and_the_csv_carry_the_setting(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Line Carry Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Source", line_names="right")

    derived = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": workflow["id"], "title": "Proposal"}, headers=headers,
    )
    assert derived.status_code == 201, derived.text
    assert derived.json()["line_names"] == "right"

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    copy = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WF Line Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert copy.status_code in (200, 201), copy.text
    copied = copy.json().get("project", copy.json())
    listed = client.get(f"{project_base(copied['id'])}/workflows", headers=headers).json()
    assert {w["title"]: w["line_names"] for w in listed} == {"Source": "right", "Proposal": "right"}

    url = f"/api/v1/projects/{project['id']}/records/workflow"
    exported = client.get(f"{url}/export", params={"format": "csv"}, headers=headers)
    assert exported.status_code == 200, exported.text
    assert "line_names" in exported.text.splitlines()[0] and ",Right edge," in exported.text
    applied = client.post(
        f"{url}/import", files={"file": ("workflows.csv", exported.text.replace(",Right edge,", ",Hidden,").encode(), "text/csv")},
        params={"dry_run": "false"}, headers=headers,
    )
    assert applied.status_code == 200, applied.text
    assert {w["line_names"] for w in client.get(f"{base}/workflows", headers=headers).json()} == {"hidden"}
