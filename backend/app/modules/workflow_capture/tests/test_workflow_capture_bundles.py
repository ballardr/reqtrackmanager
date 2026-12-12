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

from app.database import SessionLocal
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.modules.workflow_capture.tests._helpers import (
    add_step,
    built_workflow,
    create_workflow,
    detail,
    link,
    make_valid,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_component_and_category, create_project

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
    workflow, first, second = built_workflow(client, token, base, title)
    wf = f"{base}/workflows/{workflow['id']}"
    pool = client.post(f"{wf}/lanes", json={"name": "Company", "kind": "pool"}, headers=headers).json()
    lane = client.post(f"{wf}/lanes", json={"name": "Buyer", "pool_id": pool["id"]}, headers=headers).json()
    area = client.post(f"{wf}/areas", json={"name": "Front of house", "line_above": True}, headers=headers).json()
    stage = client.post(f"{wf}/stages", json={"name": "Request"}, headers=headers).json()
    resp = client.post(f"{wf}/lanes", json={"name": "Back office", "area_id": area["id"]}, headers=headers)
    assert resp.status_code == 201, resp.text
    resp = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": 1, "lane_id": lane["id"], "stage_id": stage["id"]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    child = add_step(client, token, base, workflow["id"], "Check stock", parent_step_id=second["id"])
    assert child["parent_step_id"] == second["id"]
    return workflow, first


def _shape(shown: dict) -> list:
    """What a bundle must preserve of a workflow's one step set, without ids or codes."""
    content = shown["content"]
    names = {s["id"]: s["name"] for s in content["steps"]}
    lanes = {lane["id"]: lane["name"] for lane in content["lanes"]}
    areas = {area["id"]: area["name"] for area in content["areas"]}
    return [
        [(lane["name"], lane["kind"], lanes.get(lane["pool_id"]), areas.get(lane["area_id"])) for lane in content["lanes"]],
        [(a["name"], a["position"], a["line_above"], a["line_label"]) for a in content["areas"]],
        [(stage["name"], stage["position"]) for stage in content["stages"]],
        [
            (
                s["name"], s["step_type"], names.get(s["parent_step_id"]), s["lane_name"], s["stage_name"], s["position"],
            )
            for s in content["steps"]
        ],
        [(names[f["source_step_id"]], names[f["target_step_id"]], f["flow_kind"], f["label"]) for f in content["flows"]],
        content["hidden_views"],
    ]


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
        client, token, project["id"], "requirement", requirement["id"], "workflow_step", first["id"], "Implements", org["id"],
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
    step = next(s for s in imported["content"]["steps"] if s["name"] == first["name"])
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

    from app.models.file import FileAsset
    from app.modules.workflow_capture.models import WorkflowFile
    from app.modules.workflow_capture.shapes import content_out

    db = SessionLocal()
    try:
        rows = {w.title: w for w in db.query(Workflow).filter(Workflow.organization_id == copy_id)}
        assert set(rows) == {"Company onboarding", "Next"}
        copied = rows["Company onboarding"]
        assert rows["Next"].derived_from_workflow_id == copied.id
        assert _shape({"content": content_out(db, copied).model_dump(mode="json")}) == before
        attached = db.query(WorkflowFile).filter(WorkflowFile.workflow_id == copied.id).one()
        asset = db.get(FileAsset, attached.file_id)
        assert asset is not None and asset.filename == "board.png" and asset.is_org_resource
        assert copied.description == f"![The board](attachment:{asset.id})" and str(asset.id) != file_id
    finally:
        db.close()


def test_a_bundle_carries_when_a_proposal_was_adopted_and_a_template_starts_without_it(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Adopted Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    current, _, _ = built_workflow(client, token, base, "Order goods")
    derived = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": current["id"], "title": "Order goods, faster"},
        headers=headers,
    )
    assert derived.status_code == 201, derived.text
    proposal = derived.json()
    make_valid(client, token, base, proposal["id"])
    resp = client.post(
        f"{base}/workflows/{proposal['id']}/transition",
        json={"to": "active", "row_version": detail(client, token, base, proposal["id"])["row_version"], "comment": ""},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    resp = client.post(
        f"{base}/workflows/{proposal['id']}/adopt",
        json={"row_version": detail(client, token, base, proposal["id"])["row_version"], "archive_previous": False},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    adopted = detail(client, token, base, proposal["id"])
    assert adopted["adopted_at"] is not None

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    copy = _import_project(client, token, org["id"], export.content, "WF Adopted Bundle Copy")
    listed = {w["title"]: w for w in client.get(f"{project_base(copy['id'])}/workflows", headers=headers).json()}
    assert listed["Order goods, faster"]["adopted_at"] == adopted["adopted_at"]
    assert listed["Order goods, faster"]["perspective"] == "current"
    assert listed["Order goods, faster"]["derived_from"]["id"] == listed["Order goods"]["id"]
    assert listed["Order goods"]["adopted_at"] is None

    marked = client.patch(f"/api/v1/projects/{project['id']}", json={"is_template": True}, headers=headers)
    assert marked.status_code == 200, marked.text
    made = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "WF Adopted Template", "summary": "", "template_project_id": project["id"]},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    starter = client.get(f"{project_base(made.json()['id'])}/workflows", headers=headers).json()
    assert {w["adopted_at"] for w in starter} == {None}


def test_a_project_made_from_a_template_gets_fresh_drafts_without_comments(client, admin_token):
    org, template, token = setup(client, admin_token, "WF Template Co")
    base = project_base(template["id"])
    headers = auth_headers(token)
    workflow, _, _ = built_workflow(client, token, base, "Starter")
    add_step(client, token, base, workflow["id"], "Third")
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
        entry["steps"][0].update(
            step_type="teleport", lane_ref="lane-that-does-not-exist", parent="STP-999", call={"workflow_ref": "nowhere"},
        )
        entry["steps"][1].update(parent=entry["steps"][1]["ref"])
        entry["flows"].append({"source": "STP-999", "target": "STP-001", "flow_kind": "sequence"})
        entry["hidden_views"] = ["outline", "bpmn", "blueprint", "unknown"]

    copy = _import_project(client, token, org["id"], _rewritten(export.content, damage), "WF Bundle Hostile Copy")
    base = project_base(copy["id"])
    listed = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    imported = detail(client, token, base, listed[0]["id"])
    assert imported["title"] == "x" * 200
    assert (imported["perspective"], imported["status"]) == ("current", "draft")
    content = imported["content"]
    assert (content["steps"][0]["step_type"], content["steps"][0]["lane_id"]) == ("task", None)
    assert [s["parent_step_id"] for s in content["steps"]] == [None, None]
    assert len(content["flows"]) == 1
    assert len(imported["hidden_views"]) < 3


def _revised(client, token, base: str) -> tuple[dict, str]:
    """An active workflow with a pending revision that renames its first step and deletes its second."""
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base, "Revised")
    moved = client.post(
        f"{base}/workflows/{workflow['id']}/transition",
        json={"to": "active", "row_version": detail(client, token, base, workflow["id"])["row_version"]}, headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert client.put(
        f"{base}/steps/{first['id']}", json={"row_version": 1, "name": "Changed"}, headers=headers,
    ).status_code == 200
    assert client.delete(f"{base}/steps/{second['id']}", headers=headers).status_code == 204
    return workflow, second["unique_code"]


def test_a_bundle_carries_versions_and_the_approval_choices_and_serves_nothing(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Version Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    _revised(client, token, base)
    chosen = client.put(f"{base}/approval-settings", json={"approval_required": True}, headers=headers)
    assert chosen.status_code == 200, chosen.text
    assert client.put(f"{base}/review-settings", json={"review_guard": True}, headers=headers).status_code == 200
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text

    copy = _import_project(client, token, org["id"], export.content, "WF Bundle Version Copy")
    copy_base = project_base(copy["id"])
    assert client.get(f"{copy_base}/approval-settings", headers=headers).json()["own_approval_required"] is True
    assert client.get(f"{copy_base}/review-settings", headers=headers).json()["own_review_guard"] is True
    listed = client.get(f"{copy_base}/workflows", headers=headers).json()
    imported = listed[0]
    assert (imported["status"], imported["has_pending_revision"]) == ("draft", False)
    kept = client.get(f"{copy_base}/workflows/{imported['id']}/versions", headers=headers).json()
    assert [v["event"] for v in kept] == ["activated"]
    assert kept[0]["is_active"] is False
    held = client.get(f"{copy_base}/workflows/{imported['id']}/versions/{kept[0]['id']}", headers=headers).json()
    assert [s["name"] for s in held["content"]["steps"]] == ["Raise the order", "Approve the order"]
    # The step both hold is the imported record, under its new code.
    draft = detail(client, token, copy_base, imported["id"])
    assert held["content"]["steps"][0]["id"] == draft["content"]["steps"][0]["id"]
    assert held["content"]["steps"][0]["unique_code"] == draft["content"]["steps"][0]["unique_code"]

    restored = client.post(
        f"{copy_base}/workflows/{imported['id']}/versions/{kept[0]['id']}/restore",
        json={"row_version": draft["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    steps = restored.json()["content"]["steps"]
    assert [s["name"] for s in steps] == ["Raise the order", "Approve the order"]
    assert len({s["unique_code"] for s in steps}) == 2


def test_an_organisation_that_keeps_no_imported_approval_state_gets_drafts(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Strip Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    _revised(client, token, base)
    create_workflow(client, token, base, "Retired")
    retired = next(w for w in client.get(f"{base}/workflows", headers=headers).json() if w["title"] == "Retired")
    assert client.post(
        f"{base}/workflows/{retired['id']}/transition", json={"to": "archived", "row_version": retired["row_version"]},
        headers=headers,
    ).status_code == 200
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    settings = client.get(f"/api/v1/orgs/{org['id']}/advanced-settings", headers=headers).json()
    settings.pop("smtp_password", None)
    off = client.put(
        f"/api/v1/orgs/{org['id']}/advanced-settings", json={**settings, "allow_imported_approval_state": False},
        headers=headers,
    )
    assert off.status_code == 200, off.text

    copy = _import_project(client, token, org["id"], export.content, "WF Bundle Strip Copy")
    copy_base = project_base(copy["id"])
    listed = {w["title"]: w for w in client.get(f"{copy_base}/workflows?include_archived=true", headers=headers).json()}
    assert (listed["Revised"]["status"], listed["Revised"]["has_pending_revision"]) == ("draft", False)
    assert listed["Retired"]["status"] == "draft"
    kept = client.get(f"{copy_base}/workflows/{listed['Revised']['id']}/versions", headers=headers).json()
    assert [v["event"] for v in kept] == ["saved"]


def test_an_approved_version_travels_as_history_and_is_not_an_approval_where_imported_state_is_refused(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Approved Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    assert client.put(f"{base}/approval-settings", json={"approval_required": True}, headers=headers).status_code == 200
    workflow, _, _ = built_workflow(client, token, base, "Approved")
    for target in ("in_review", "active"):
        moved = client.post(
            f"{base}/workflows/{workflow['id']}/transition",
            json={"to": target, "row_version": detail(client, token, base, workflow["id"])["row_version"]}, headers=headers,
        )
        assert moved.status_code == 200, moved.text
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)

    def events(name: str, content: bytes) -> list[str]:
        copy_base = project_base(_import_project(client, token, org["id"], content, name)["id"])
        copied = client.get(f"{copy_base}/workflows", headers=headers).json()[0]
        return [v["event"] for v in client.get(f"{copy_base}/workflows/{copied['id']}/versions", headers=headers).json()]

    assert events("WF Bundle Approved Copy", export.content) == ["approved", "submitted"]
    settings = client.get(f"/api/v1/orgs/{org['id']}/advanced-settings", headers=headers).json()
    settings.pop("smtp_password", None)
    off = client.put(
        f"/api/v1/orgs/{org['id']}/advanced-settings", json={**settings, "allow_imported_approval_state": False},
        headers=headers,
    )
    assert off.status_code == 200, off.text
    assert "approved" not in events("WF Bundle Approved Stripped Copy", export.content)


def test_hand_edited_versions_are_read_as_untrusted_input(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Bundle Hostile Version Co")
    _revised(client, token, project_base(project["id"]))
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))

    def damage(data: dict) -> None:
        entry = data["workflows"][0]
        version = entry["versions"][0]
        version.update(event="blessed", created_at="yesterday", comment="y" * 9000)
        content = version["content"]
        content["steps"][0].update(step_type="teleport", name="z" * 5000, lane_ref="nowhere")
        content["flows"].append({"source": "STP-999", "target": "STP-001"})
        entry["versions"].append({"version_no": "two"})

    copy = _import_project(client, token, org["id"], _rewritten(export.content, damage), "WF Hostile Version Copy")
    base = project_base(copy["id"])
    headers = auth_headers(token)
    imported = client.get(f"{base}/workflows", headers=headers).json()[0]
    assert imported["has_pending_revision"] is False
    kept = client.get(f"{base}/workflows/{imported['id']}/versions", headers=headers).json()
    assert [(v["event"], len(v["comment"])) for v in kept] == [("saved", 2000)]
    shown = client.get(f"{base}/workflows/{imported['id']}/versions/{kept[0]['id']}", headers=headers).json()
    step = shown["content"]["steps"][0]
    assert (step["step_type"], len(step["name"]), step["lane_id"]) == ("task", 200, None)
    assert len(shown["content"]["flows"]) == 1


def _export_zip(client, token, project_id: str) -> bytes:
    resp = client.get(f"/api/v1/projects/{project_id}/export", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.content


def _calls(shown: dict) -> dict[str, tuple[str | None, str | None] | None]:
    """`{step name: called workflow's title}`."""
    return {s["name"]: s["call"]["title"] if s["call"] else None for s in shown["content"]["steps"]}


def test_a_project_bundle_carries_calls_and_publish_keys_but_not_where_a_copy_came_from(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Bundle Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    relative = create_project(client, token, org["id"], "WF Call Bundle Child", parent_project_id=project["id"])
    in_child, _, _ = built_workflow(client, token, project_base(relative["id"]), "In the child")
    in_organisation, _, _ = built_workflow(client, token, shared, "Company check")
    callee, _, _ = built_workflow(client, token, base, "Local check")
    caller = create_workflow(client, token, base, "Caller")
    for name, target in (("Local", callee), ("Company", in_organisation), ("Child", in_child)):
        add_step(client, token, base, caller["id"], name, called_workflow_id=target["id"])
    assert client.post(f"{base}/workflows/{caller['id']}/versions", json={}, headers=headers).status_code == 201

    bundle = _export_zip(client, token, project["id"])
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        data = json.loads(archive.read("project.json"))
    # Nothing of the other project's workflow is in the file.
    assert "In the child" not in json.dumps(data)
    copy = _import_project(client, token, org["id"], bundle, "WF Call Bundle Copy")
    copied_base = project_base(copy["id"])
    rows = {w["title"]: w for w in client.get(f"{copied_base}/workflows", headers=headers).json()}
    shown = detail(client, token, copied_base, rows["Caller"]["id"])
    assert _calls(shown) == {"Local": "Local check", "Company": "Company check", "Child": None}
    local = next(s for s in shown["content"]["steps"] if s["name"] == "Local")
    assert local["call"]["workflow_id"] == rows["Local check"]["id"] != callee["id"]
    kept = client.get(f"{copied_base}/workflows/{rows['Caller']['id']}/versions", headers=headers).json()
    version = client.get(
        f"{copied_base}/workflows/{rows['Caller']['id']}/versions/{kept[-1]['id']}", headers=headers,
    ).json()
    assert _calls(version)["Local"] == "Local check"

    db = SessionLocal()
    try:
        def keys(project_id: str) -> list[str]:
            return sorted(str(s.publish_key) for s in db.query(WorkflowStep).filter(WorkflowStep.project_id == project_id))

        assert keys(copy["id"]) == keys(project["id"])
    finally:
        db.close()


def test_an_import_says_when_a_call_is_left_out(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Lost Call Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    relative = create_project(client, token, org["id"], "WF Lost Call Child", parent_project_id=project["id"])
    in_child, _, _ = built_workflow(client, token, project_base(relative["id"]), "In the child")
    caller = create_workflow(client, token, base, "Caller")
    add_step(client, token, base, caller["id"], "Child", called_workflow_id=in_child["id"])
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WF Lost Call Copy"},
        files={"file": ("bundle.zip", _export_zip(client, token, project["id"]), "application/zip")}, headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    assert any("1 call to another workflow was left out" in w for w in resp.json()["warnings"])


def test_an_organisation_bundle_carries_calls_between_its_workflows_and_no_republish_path(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Call Bundle Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    called, _, _ = built_workflow(client, token, shared, "Company check")
    caller = create_workflow(client, token, shared, "Company caller")
    add_step(client, token, shared, caller["id"], "Check", called_workflow_id=called["id"])
    source, *_ = built_workflow(client, token, base, "Published one")
    published = client.post(
        f"{base}/workflows/{source['id']}/publish",
        json={"source": "draft", "mode": "new", "row_version": detail(client, token, base, source["id"])["row_version"]},
        headers=headers,
    )
    assert published.status_code == 200, published.text

    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    resp = client.post(
        "/api/v1/orgs/import", data={"name": "WF Org Call Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    copy_id = body.get("organization", body)["id"]
    db = SessionLocal()
    try:
        rows = {w.title: w for w in db.query(Workflow).filter(Workflow.organization_id == copy_id)}
        step = db.query(WorkflowStep).filter(WorkflowStep.organization_id == copy_id, WorkflowStep.name == "Check").one()
        assert step.called_workflow_id == rows["Company check"].id
        arrived = rows["Published one"]
        assert (arrived.published_from_workflow_id, arrived.takes_republish) == (None, False)
    finally:
        db.close()
