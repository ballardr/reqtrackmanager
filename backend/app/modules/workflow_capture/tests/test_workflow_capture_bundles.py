"""
Module: modules.workflow_capture.tests.test_workflow_capture_bundles

Workflows travel with a project and with an organisation: structure, owner, derivation, attachments, pictures, tags,
comments and links survive an export and an import into a fresh target, codes are numbered afresh, and a project made
from a template gets fresh drafts without comments. Each test builds its own organisation.
"""

from __future__ import annotations

import io
import json
import zipfile

from app.modules.workflow_capture.tests._helpers import (
    add_step,
    built_workflow,
    create_workflow,
    detail,
    link,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_component_and_category

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00"
    b"\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _with_picture(client, token, base: str, workflow_id: str) -> str:
    """Attaches a picture to the workflow and shows it in the description; returns the file id."""
    headers = auth_headers(token)
    upload = client.post(
        f"{base}/workflows/{workflow_id}/files", files={"file": ("board.png", PNG, "image/png")}, headers=headers,
    )
    assert upload.status_code == 201, upload.text
    file_id = upload.json()["id"]
    version = detail(client, token, base, workflow_id)["row_version"]
    resp = client.put(
        f"{base}/workflows/{workflow_id}",
        json={"row_version": version, "description": f"![The board](attachment:{file_id})"}, headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return file_id


def _build(client, token, base: str, title: str) -> tuple[dict, dict]:
    """A workflow with a lane, two connected steps, a tag, a comment and a picture."""
    headers = auth_headers(token)
    workflow, diagram, first, second = built_workflow(client, token, base, title)
    lane = client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/lanes", json={"name": "Buyer", "kind": "pool"},
        headers=headers,
    ).json()
    resp = client.put(f"{base}/steps/{first['id']}", json={"row_version": 1, "lane_id": lane["id"]}, headers=headers)
    assert resp.status_code == 200, resp.text
    return workflow, first


def _shape(shown: dict) -> list:
    """What a bundle must preserve of a workflow's diagrams, without ids or codes."""
    out = []
    for diagram in shown["diagrams"]:
        names = {s["id"]: s["name"] for s in diagram["steps"]}
        out.append((
            diagram["name"], diagram["kind"], diagram["is_primary"],
            [(lane["name"], lane["kind"]) for lane in diagram["lanes"]],
            [(s["name"], s["step_type"], s["lane_name"], s["position"]) for s in diagram["steps"]],
            [(names[f["source_step_id"]], names[f["target_step_id"]], f["flow_kind"], f["label"]) for f in diagram["flows"]],
        ))
    return out


def _import_project(client, token, org_id: str, content: bytes, name: str) -> dict:
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body.get("project", body)


def test_a_project_bundle_carries_workflows_with_everything_they_hold(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, first = _build(client, token, base, "Order goods")
    file_id = _with_picture(client, token, base, workflow["id"])
    company = create_workflow(client, token, org_base(org["id"]), "Company standard")
    create_workflow(client, token, base, "Proposal", perspective="proposed", derived_from_workflow_id=workflow["id"])
    create_workflow(client, token, base, "From company", derived_from_workflow_id=company["id"])
    for path in (f"workflows/{workflow['id']}", f"steps/{first['id']}"):
        assert client.post(f"{base}/{path}/comments", json={"body": "Discuss"}, headers=headers).status_code == 201
    tagged = client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{first['id']}/tags", json={"tags": ["manual"]},
        headers=headers,
    )
    assert tagged.status_code == 200, tagged.text
    component, category = create_component_and_category(client, token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Approval", "component_id": component, "category_id": category}, headers=headers,
    ).json()
    made = link(
        client, token, project["id"], "workflow_step", first["id"], "requirement", requirement["id"], "Addresses", org["id"],
    )
    assert made.status_code == 201, made.text
    before = _shape(detail(client, token, base, workflow["id"]))

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    copy = _import_project(client, token, org["id"], export.content, "WF Bundle Copy")
    copy_base = project_base(copy["id"])
    listed = {w["title"]: w for w in client.get(f"{copy_base}/workflows", headers=headers).json()}
    assert set(listed) == {"Order goods", "Proposal", "From company"}
    imported = detail(client, token, copy_base, listed["Order goods"]["id"])
    assert _shape(imported) == before
    assert imported["unique_code"] == "WFL-001"
    assert listed["Proposal"]["derived_from"]["id"] == imported["id"]
    assert listed["From company"]["derived_from"]["id"] == company["id"]

    files = client.get(f"{copy_base}/workflows/{imported['id']}/files", headers=headers).json()
    assert [f["filename"] for f in files] == ["board.png"] and files[0]["id"] != file_id
    assert imported["description"] == f"![The board](attachment:{files[0]['id']})"
    step = next(s for s in imported["diagrams"][0]["steps"] if s["name"] == first["name"])
    thread = client.get(f"{copy_base}/steps/{step['id']}/comments", headers=headers).json()
    assert [c["body"] for c in thread["comments"]] == ["Discuss"]
    tags = client.get(f"/api/v1/projects/{copy['id']}/artefacts/workflow_step/{step['id']}/tags", headers=headers)
    assert "manual" in tags.text
    graph = client.get(f"/api/v1/projects/{copy['id']}/artefacts/workflow_step/{step['id']}/link-graph", headers=headers)
    assert graph.status_code == 200 and "Approval" in graph.text


def test_an_organisation_bundle_carries_its_workflows_with_attachments_and_pictures(client, admin_token):
    org, _, token = setup(client, admin_token, "WF Org Bundle Co")
    shared = org_base(org["id"])
    headers = auth_headers(token)
    workflow, first = _build(client, token, shared, "Company onboarding")
    file_id = _with_picture(client, token, shared, workflow["id"])
    create_workflow(client, token, shared, "Next", perspective="proposed", derived_from_workflow_id=workflow["id"])
    before = _shape(detail(client, token, shared, workflow["id"]))
    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    resp = client.post(
        "/api/v1/orgs/import", data={"name": "WF Org Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    copy_id = body.get("organization", body)["id"]

    from app.database import SessionLocal
    from app.models.file import FileAsset
    from app.modules.workflow_capture.models import Workflow, WorkflowFile
    from app.modules.workflow_capture.records import diagram_outs

    db = SessionLocal()
    try:
        rows = {w.title: w for w in db.query(Workflow).filter(Workflow.organization_id == copy_id)}
        assert set(rows) == {"Company onboarding", "Next"}
        copied = rows["Company onboarding"]
        assert rows["Next"].derived_from_workflow_id == copied.id
        assert _shape({"diagrams": [d.model_dump(mode="json") for d in diagram_outs(db, copied)]}) == before
        attached = db.query(WorkflowFile).filter(WorkflowFile.workflow_id == copied.id).one()
        asset = db.get(FileAsset, attached.file_id)
        assert asset is not None and asset.filename == "board.png" and asset.is_org_resource
        assert copied.description == f"![The board](attachment:{asset.id})" and str(asset.id) != file_id
    finally:
        db.close()


def test_a_project_made_from_a_template_gets_fresh_drafts_without_comments(client, admin_token):
    org, template, token = setup(client, admin_token, "WF Template Co")
    base = project_base(template["id"])
    headers = auth_headers(token)
    workflow, diagram, _, _ = built_workflow(client, token, base, "Starter")
    add_step(client, token, base, workflow["id"], diagram["id"], "Third")
    assert client.post(
        f"{base}/workflows/{workflow['id']}/comments", json={"body": "Old discussion"}, headers=headers,
    ).status_code == 201
    marked = client.patch(f"/api/v1/projects/{template['id']}", json={"is_template": True}, headers=headers)
    assert marked.status_code == 200, marked.text
    made = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "WF From Template", "summary": "", "template_project_id": template["id"]},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    child_base = project_base(made.json()["id"])
    listed = client.get(f"{child_base}/workflows", headers=headers).json()
    assert [(w["title"], w["status"], w["step_count"]) for w in listed] == [("Starter", "draft", 3)]
    thread = client.get(f"{child_base}/workflows/{listed[0]['id']}/comments", headers=headers).json()
    assert thread["comments"] == []


def test_a_bundle_does_not_describe_a_source_workflow_of_another_project(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Bundle Source Co")
    child = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "WF Bundle Child", "summary": "", "parent_project_id": parent["id"]},
        headers=auth_headers(token),
    )
    assert child.status_code == 201, child.text
    source = create_workflow(client, token, project_base(parent["id"]), "Confidential parent process")
    create_workflow(client, token, project_base(child.json()["id"]), "Child copy", derived_from_workflow_id=source["id"])
    export = client.get(f"/api/v1/projects/{child.json()['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200, export.text
    data = zipfile.ZipFile(io.BytesIO(export.content)).read("project.json").decode()
    assert "Child copy" in data and "Confidential parent process" not in data


def _rewritten(content: bytes, change) -> bytes:
    """The bundle with `project.json` changed by `change(data)`."""
    source = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            body = source.read(name)
            if name == "project.json":
                data = json.loads(body)
                change(data)
                body = json.dumps(data).encode()
            target.writestr(name, body)
    return out.getvalue()


def test_a_hand_edited_bundle_is_read_as_untrusted_input(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Hostile Co")
    built_workflow(client, token, project_base(project["id"]), "Order goods")
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200, export.text

    def damage(data: dict) -> None:
        entry = data["workflows"][0]
        entry.update(title="x" * 5000, perspective="imaginary", status="signed_off")
        diagram = entry["diagrams"][0]
        diagram["kind"] = "hologram"
        diagram["steps"][0].update(step_type="teleport", lane_ref="lane-that-does-not-exist")
        diagram["flows"].append({"source": "STP-999", "target": "STP-001", "flow_kind": "sequence"})

    copy = _import_project(client, token, org["id"], _rewritten(export.content, damage), "WF Bundle Hostile Copy")
    base = project_base(copy["id"])
    listed = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    imported = detail(client, token, base, listed[0]["id"])
    assert imported["title"] == "x" * 200
    assert (imported["perspective"], imported["status"]) == ("current", "draft")
    diagram = imported["diagrams"][0]
    assert diagram["kind"] == "written"
    assert (diagram["steps"][0]["step_type"], diagram["steps"][0]["lane_id"]) == ("task", None)
    assert len(diagram["flows"]) == 1
