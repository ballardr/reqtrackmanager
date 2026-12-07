"""
Module: modules.workflow_capture.tests.test_workflow_capture_records

The behaviour of workflows, diagrams, lanes, steps and flows through the API: codes, ordering, optimistic versions,
deletion that protects recorded links, derivation, who may read and change what at project and organisation scope, and
the audit trail. Each test builds its own organisation.
"""

from __future__ import annotations

import json
import uuid

from app.database import SessionLocal
from app.modules.workflow_capture.summaries import STEP_SUMMARY_PROVIDER, WORKFLOW_SUMMARY_PROVIDER
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    grant_org_role,
    grant_project_role,
    link,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_component_and_category, create_org_user, create_project, login


def _requirement(client, token, project_id: str) -> str:
    component, category = create_component_and_category(client, token, project_id)
    resp = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": "Orders are approved", "component_id": component, "category_id": category},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_a_workflow_gets_a_code_and_starts_as_a_current_draft(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Codes Co")
    base = project_base(project["id"])
    first = create_workflow(client, token, base, "First", purpose="To order", description="**How** it runs")
    second = create_workflow(client, token, base, "Second")
    assert (first["unique_code"], second["unique_code"]) == ("WFL-001", "WFL-002")
    assert first["status"] == "draft" and first["perspective"] == "current" and first["row_version"] == 1
    assert first["project_id"] == project["id"] and first["organization_id"] is None
    listed = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    assert [w["unique_code"] for w in listed] == ["WFL-001", "WFL-002"]


def test_steps_are_numbered_ordered_and_connected(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Steps Co")
    base = project_base(project["id"])
    workflow, diagram, first, second = built_workflow(client, token, base)
    assert (first["unique_code"], second["unique_code"]) == ("STP-001", "STP-002")
    inserted = add_step(client, token, base, workflow["id"], diagram["id"], "Check stock", position=1)
    shown = detail(client, token, base, workflow["id"])
    assert shown["step_count"] == 3 and shown["diagram_count"] == 1
    outline = shown["diagrams"][0]
    assert outline["is_primary"] is True
    assert [s["name"] for s in outline["steps"]] == ["Raise the order", "Check stock", "Approve the order"]
    assert [s["position"] for s in outline["steps"]] == [0, 1, 2]
    assert outline["flows"][0]["label"] == "Submitted"
    # Every change to what the diagram holds advances its version.
    assert outline["row_version"] > diagram["row_version"]
    listed = client.get(f"{base}/steps", params={"workflow_id": workflow["id"]}, headers=auth_headers(token)).json()
    assert [s["id"] for s in listed] == [first["id"], second["id"], inserted["id"]]
    assert listed[0]["workflow_code"] == workflow["unique_code"] and listed[0]["diagram_name"] == "Outline"


def test_a_stale_row_version_is_refused(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Versions Co")
    base = project_base(project["id"])
    workflow, diagram, first, _ = built_workflow(client, token, base)
    headers = auth_headers(token)
    ok = client.put(f"{base}/workflows/{workflow['id']}", json={"row_version": 1, "title": "Order goods v2"}, headers=headers)
    assert ok.status_code == 200 and ok.json()["row_version"] == 2
    stale = client.put(f"{base}/workflows/{workflow['id']}", json={"row_version": 1, "title": "Lost"}, headers=headers)
    assert stale.status_code == 409
    step = client.put(f"{base}/steps/{first['id']}", json={"row_version": 1, "name": "Raise it"}, headers=headers)
    assert step.status_code == 200 and step.json()["row_version"] == 2
    assert client.put(f"{base}/steps/{first['id']}", json={"row_version": 1, "name": "Lost"}, headers=headers).status_code == 409
    renamed = client.put(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}", json={"row_version": 1, "name": "Lost"},
        headers=headers,
    )
    assert renamed.status_code == 409


def test_diagram_names_are_unique_and_one_diagram_is_primary(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Diagrams Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    first = add_diagram(client, token, base, workflow["id"], "Happy path")
    second = add_diagram(client, token, base, workflow["id"], "Exceptions", kind="bpmn", is_primary=True)
    headers = auth_headers(token)
    duplicate = client.post(f"{base}/workflows/{workflow['id']}/diagrams", json={"name": "happy PATH"}, headers=headers)
    assert duplicate.status_code == 400
    shown = {d["name"]: d for d in detail(client, token, base, workflow["id"])["diagrams"]}
    assert shown["Exceptions"]["is_primary"] and not shown["Happy path"]["is_primary"]
    assert client.delete(f"{base}/workflows/{workflow['id']}/diagrams/{second['id']}", headers=headers).status_code == 204
    left = detail(client, token, base, workflow["id"])["diagrams"]
    assert [(d["id"], d["is_primary"], d["position"]) for d in left] == [(first["id"], True, 0)]


def test_lanes_hold_steps_and_a_flow_stays_inside_its_diagram(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Lanes Co")
    base = project_base(project["id"])
    workflow, diagram, first, _ = built_workflow(client, token, base)
    other = add_diagram(client, token, base, workflow["id"], "Other")
    elsewhere = add_step(client, token, base, workflow["id"], other["id"], "Elsewhere")
    headers = auth_headers(token)
    lanes = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/lanes"
    lane = client.post(lanes, json={"name": "Buyer"}, headers=headers).json()
    placed = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": 1, "lane_id": lane["id"]}, headers=headers,
    )
    assert placed.status_code == 200 and placed.json()["lane_name"] == "Buyer"
    wrong = client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/{other['id']}/steps", json={"name": "x", "lane_id": lane["id"]},
        headers=headers,
    )
    assert wrong.status_code == 404
    crossing = client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/flows",
        json={"source_step_id": first["id"], "target_step_id": elsewhere["id"]}, headers=headers,
    )
    assert crossing.status_code == 400
    assert client.delete(f"{lanes}/{lane['id']}", headers=headers).status_code == 204
    assert client.get(f"{base}/steps/{first['id']}", headers=headers).json()["lane_id"] is None


def test_a_step_with_a_link_or_comment_is_deleted_only_on_request_and_its_code_is_not_reused(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Delete Co")
    base = project_base(project["id"])
    workflow, diagram, first, second = built_workflow(client, token, base)
    headers = auth_headers(token)
    requirement = _requirement(client, token, project["id"])
    made = link(client, token, project["id"], "requirement", requirement, "workflow_step", first["id"], "Implements", org["id"])
    assert made.status_code == 201, made.text
    comment = client.post(f"{base}/steps/{second['id']}/comments", json={"body": "Why twice?"}, headers=headers)
    assert comment.status_code == 201, comment.text

    for step in (first, second):
        refused = client.delete(f"{base}/steps/{step['id']}", headers=headers)
        assert refused.status_code == 409 and step["unique_code"] in refused.json()["detail"]["steps"]
    for path in (f"{base}/workflows/{workflow['id']}", f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}"):
        refused = client.delete(path, headers=headers)
        assert refused.status_code == 409 and first["unique_code"] in refused.json()["detail"]["steps"]

    assert client.delete(f"{base}/steps/{first['id']}", params={"delete_links": True}, headers=headers).status_code == 204
    assert client.get(f"{base}/steps/{first['id']}", headers=headers).status_code == 404
    outline = detail(client, token, base, workflow["id"])["diagrams"][0]
    assert [s["id"] for s in outline["steps"]] == [second["id"]] and outline["flows"] == []
    graph = client.get(f"/api/v1/projects/{project['id']}/artefacts/requirement/{requirement}/link-graph", headers=headers)
    assert graph.status_code == 200 and first["id"] not in graph.text
    third = add_step(client, token, base, workflow["id"], diagram["id"], "Pay")
    assert third["unique_code"] == "STP-003"

    assert client.delete(f"{base}/workflows/{workflow['id']}", params={"delete_links": True}, headers=headers).status_code == 204
    assert client.get(f"{base}/workflows/{workflow['id']}", headers=headers).status_code == 404
    assert create_workflow(client, token, base, "Next")["unique_code"] == "WFL-002"


def test_reading_follows_membership_and_changing_needs_the_author_role(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Rights Co")
    base = project_base(project["id"])
    workflow, diagram, first, _ = built_workflow(client, token, base)
    user_id, member = add_member(client, token, org["id"], project["id"], "wf.member@example.com")
    headers = auth_headers(member)
    assert client.get(f"{base}/workflows/{workflow['id']}", headers=headers).status_code == 200
    assert client.get(f"{base}/capabilities", headers=headers).json() == {
        "manage_workflows": False, "manage_steps": False, "approve_workflows": False, "approval_required": False,
    }
    attempts = [
        client.post(f"{base}/workflows", json={"title": "No"}, headers=headers),
        client.put(f"{base}/workflows/{workflow['id']}", json={"row_version": 1, "title": "No"}, headers=headers),
        client.delete(f"{base}/workflows/{workflow['id']}", headers=headers),
        client.post(f"{base}/workflows/{workflow['id']}/diagrams", json={"name": "No"}, headers=headers),
        client.put(f"{base}/steps/{first['id']}", json={"row_version": 1, "name": "No"}, headers=headers),
        client.delete(f"{base}/steps/{first['id']}", headers=headers),
        client.post(f"{base}/workflows/{workflow['id']}/files", files={"file": ("a.txt", b"a", "text/plain")}, headers=headers),
    ]
    assert [r.status_code for r in attempts] == [403] * len(attempts)
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    assert client.get(f"{base}/capabilities", headers=headers).json() == {
        "manage_workflows": True, "manage_steps": True, "approve_workflows": False, "approval_required": False,
    }
    assert client.post(f"{base}/workflows", json={"title": "Yes"}, headers=headers).status_code == 201

    outsider_id = create_org_user(client, token, org["id"], "wf.outsider@example.com")
    assert outsider_id
    outsider = login(client, "wf.outsider@example.com", "Password123!")
    assert client.get(f"{base}/workflows", headers=auth_headers(outsider)).status_code == 404


def test_another_projects_and_another_organisations_records_are_unreachable(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Isolation Co")
    base = project_base(project["id"])
    workflow, diagram, first, _ = built_workflow(client, token, base)
    sibling = create_project(client, token, org["id"], "WF Isolation Sibling")
    other_org, other_project, other_token = setup(client, admin_token, "WF Isolation Other Co")
    for wrong_base, who in ((project_base(sibling["id"]), token), (project_base(other_project["id"]), other_token)):
        headers = auth_headers(who)
        assert client.get(f"{wrong_base}/workflows/{workflow['id']}", headers=headers).status_code == 404
        assert client.get(f"{wrong_base}/steps/{first['id']}", headers=headers).status_code == 404
        assert client.put(
            f"{wrong_base}/steps/{first['id']}", json={"row_version": 1, "name": "No"}, headers=headers,
        ).status_code == 404
        assert client.delete(f"{wrong_base}/workflows/{workflow['id']}", headers=headers).status_code == 404
    assert client.get(f"{base}/workflows", headers=auth_headers(other_token)).status_code == 404
    assert client.get(f"{org_base(org['id'])}/workflows", headers=auth_headers(other_token)).status_code == 404


def test_the_module_switched_off_answers_not_found(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Off Co")
    base = project_base(project["id"])
    create_workflow(client, token, base)
    resp = client.put(f"/api/v1/orgs/{org['id']}/modules/workflow_capture", json={"enabled": False}, headers=auth_headers(token))
    assert resp.status_code == 200
    assert client.get(f"{base}/workflows", headers=auth_headers(token)).status_code == 404
    assert client.get(f"{org_base(org['id'])}/workflows", headers=auth_headers(token)).status_code == 404


def test_organisation_workflows_are_read_by_every_member_and_changed_only_by_an_organisation_author(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Co")
    shared = org_base(org["id"])
    workflow, diagram, first, _ = built_workflow(client, token, shared, "Company onboarding")
    assert workflow["unique_code"] == "WFL-001" and workflow["project_id"] is None
    assert workflow["organization_id"] == org["id"] and first["organization_id"] == org["id"]
    user_id, member = add_member(client, token, org["id"], project["id"], "wf.orgmember@example.com")
    headers = auth_headers(member)
    assert [w["id"] for w in client.get(f"{shared}/workflows", headers=headers).json()] == [workflow["id"]]
    assert client.get(f"{shared}/workflows/{workflow['id']}", headers=headers).status_code == 200
    assert client.post(f"{shared}/workflows", json={"title": "No"}, headers=headers).status_code == 403

    # A project reads the organisation's workflow, but cannot change it and does not list it as its own.
    base = project_base(project["id"])
    assert client.get(f"{base}/workflows/{workflow['id']}", headers=headers).status_code == 200
    assert client.get(f"{base}/workflows", headers=headers).json() == []
    assert client.put(
        f"{base}/workflows/{workflow['id']}", json={"row_version": 1, "title": "No"}, headers=auth_headers(token),
    ).status_code == 404

    grant_org_role(client, token, org["id"], user_id, "org_workflow_author")
    assert client.post(f"{shared}/workflows", json={"title": "Yes"}, headers=headers).status_code == 201

    off = client.put(
        f"/api/v1/orgs/{org['id']}/modules/workflow_capture/subcomponents/organization_workflows",
        json={"enabled": False}, headers=auth_headers(token),
    )
    assert off.status_code == 200, off.text
    assert client.get(f"{shared}/workflows", headers=headers).status_code == 404
    assert client.get(f"{base}/workflows/{workflow['id']}", headers=headers).status_code == 404
    # Switched off, the organisation's records are not offered to code resolution either.
    db = SessionLocal()
    try:
        for provider in (WORKFLOW_SUMMARY_PROVIDER, STEP_SUMMARY_PROVIDER):
            assert provider.list_for_organization is not None
            assert provider.list_for_organization(db, uuid.UUID(org["id"])) == []
    finally:
        db.close()


def test_a_workflow_is_derived_from_its_own_scope_a_related_project_or_the_organisation(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Derive Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    current = create_workflow(client, token, base, "Today")
    child = create_project(client, token, org["id"], "WF Derive Child", parent_project_id=project["id"])
    unrelated = create_project(client, token, org["id"], "WF Derive Unrelated")
    company = create_workflow(client, token, org_base(org["id"]), "Company standard")
    elsewhere = create_workflow(client, token, project_base(unrelated["id"]), "Elsewhere")

    same = create_workflow(client, token, base, "Tomorrow", perspective="proposed", derived_from_workflow_id=current["id"])
    assert same["derived_from"]["unique_code"] == current["unique_code"] and same["derived_from"]["locked"] is False
    from_child_base = project_base(child["id"])
    create_workflow(client, token, from_child_base, "Child proposal", derived_from_workflow_id=current["id"])
    create_workflow(client, token, base, "From company", derived_from_workflow_id=company["id"])

    refused = [
        client.post(f"{base}/workflows", json={"title": "x", "derived_from_workflow_id": elsewhere["id"]}, headers=headers),
        client.post(
            f"{org_base(org['id'])}/workflows", json={"title": "x", "derived_from_workflow_id": current["id"]},
            headers=headers,
        ),
        client.put(
            f"{base}/workflows/{current['id']}", json={"row_version": 1, "derived_from_workflow_id": current["id"]},
            headers=headers,
        ),
        client.put(
            f"{base}/workflows/{current['id']}", json={"row_version": 1, "derived_from_workflow_id": same["id"]},
            headers=headers,
        ),
    ]
    assert [r.status_code for r in refused] == [400] * len(refused), [r.text for r in refused]

    # Someone who can open the child but not its parent sees a locked reference, and cannot derive from it.
    user_id, member = add_member(client, token, org["id"], child["id"], "wf.child@example.com")
    grant_project_role(client, token, child["id"], user_id, "workflow_author")
    listed = client.get(f"{from_child_base}/workflows", headers=auth_headers(member)).json()
    reference = next(w for w in listed if w["title"] == "Child proposal")["derived_from"]
    assert reference == {
        "id": current["id"], "locked": True, "unique_code": None, "title": None, "project_id": None,
        "organization_id": None,
    }
    denied = client.post(
        f"{from_child_base}/workflows", json={"title": "x", "derived_from_workflow_id": current["id"]},
        headers=auth_headers(member),
    )
    assert denied.status_code == 400


def test_the_owner_may_be_a_person_or_a_group_of_the_organisation(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Owner Co")
    other_org, other_project, other_token = setup(client, admin_token, "WF Owner Other Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    group = client.post(f"/api/v1/orgs/{org['id']}/groups", json={"name": "Operations"}, headers=headers).json()
    foreign = client.post(
        f"/api/v1/orgs/{other_org['id']}/groups", json={"name": "Foreign"}, headers=auth_headers(other_token),
    ).json()
    owned = create_workflow(client, token, base, owner={"type": "org_group", "id": group["id"]})
    assert owned["owner"]["label"] == "Operations"
    refused = client.post(
        f"{base}/workflows", json={"title": "x", "owner": {"type": "org_group", "id": foreign["id"]}}, headers=headers,
    )
    assert refused.status_code == 400
    # Deleting the group is offered a reassignment rather than leaving the record naming nothing.
    usage = client.get(f"/api/v1/orgs/{org['id']}/groups/{group['id']}/usage", headers=headers)
    assert usage.status_code == 200 and "workflow owners" in usage.text


def test_each_change_is_audited_with_identifiers_and_never_free_text(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Audit Co")
    base = project_base(project["id"])
    secret = "Jane Citizen rings the supplier"
    workflow = create_workflow(client, token, base, "Chase", description=secret)
    diagram = add_diagram(client, token, base, workflow["id"])
    step = add_step(client, token, base, workflow["id"], diagram["id"], "Ring", description=secret)
    client.put(f"{base}/steps/{step['id']}", json={"row_version": 1, "description": secret + " again"},
               headers=auth_headers(token))
    events = audit_events(workflow["id"]) + audit_events(step["id"])
    assert [e.action for e in events] == ["created", "diagram_added", "created", "updated"]
    assert all(str(e.project_id) == project["id"] for e in events)
    assert secret not in json.dumps([e.detail for e in events])

    shared = create_workflow(client, token, org_base(org["id"]), "Shared")
    assert [str(e.organization_id) for e in audit_events(shared["id"])] == [org["id"]]


def test_a_description_picture_must_be_an_attachment_of_the_workflow(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Files Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base)
    refused = client.put(
        f"{base}/workflows/{workflow['id']}",
        json={"row_version": 1, "description": "![x](attachment:00000000-0000-0000-0000-000000000000)"}, headers=headers,
    )
    assert refused.status_code in (400, 422), refused.text
    upload = client.post(
        f"{base}/workflows/{workflow['id']}/files", files={"file": ("board.txt", b"photo", "text/plain")}, headers=headers,
    )
    assert upload.status_code == 201, upload.text
    file_id = upload.json()["id"]
    assert [f["id"] for f in client.get(f"{base}/workflows/{workflow['id']}/files", headers=headers).json()] == [file_id]
    assert client.get(f"/api/v1/files/{file_id}", headers=headers).status_code == 200
    _, outsider_project, outsider = setup(client, admin_token, "WF Files Other Co")
    assert client.get(f"/api/v1/files/{file_id}", headers=auth_headers(outsider)).status_code == 403
    attached = next(e for e in audit_events(workflow["id"]) if e.action == "file_attached")
    assert attached.detail == {"file_id": file_id}
    assert client.delete(f"{base}/workflows/{workflow['id']}/files/{file_id}", headers=headers).status_code == 204
    assert client.get(f"{base}/workflows/{workflow['id']}/files", headers=headers).json() == []


def test_an_organisation_workflows_file_is_read_by_members_and_audited_against_the_organisation(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Files Co")
    shared = org_base(org["id"])
    workflow = create_workflow(client, token, shared, "Shared")
    upload = client.post(
        f"{shared}/workflows/{workflow['id']}/files", files={"file": ("a.txt", b"a", "text/plain")},
        headers=auth_headers(token),
    )
    assert upload.status_code == 201, upload.text
    _, member = add_member(client, token, org["id"], project["id"], "wf.orgfile@example.com")
    assert client.get(f"/api/v1/files/{upload.json()['id']}", headers=auth_headers(member)).status_code == 200
    attached = next(e for e in audit_events(workflow["id"]) if e.action == "file_attached")
    assert str(attached.organization_id) == org["id"]


def test_search_finds_workflows_and_only_live_steps(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Search Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, diagram, first, second = built_workflow(client, token, base, "Zebra intake")
    company = create_workflow(client, token, org_base(org["id"]), "Zebra standard")

    def found(text: str) -> set[str]:
        resp = client.post(
            "/api/v1/search",
            json={"q": text, "scope": "project", "project_id": project["id"], "include_organization_records": True},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        return {w for w in (workflow["id"], company["id"], first["id"], second["id"]) if w in resp.text}

    assert {workflow["id"], company["id"]} <= found("Zebra")
    assert first["id"] in found("Raise the order")
    assert client.delete(f"{base}/steps/{first['id']}", headers=headers).status_code == 204
    assert first["id"] not in found("Raise the order")


def test_a_comment_on_an_organisation_workflow_is_moderated_only_with_organisation_rights(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Moderation Co")
    base = project_base(project["id"])
    company = create_workflow(client, token, org_base(org["id"]), "Company standard")
    own = create_workflow(client, token, base, "Project way")
    user_id, member = add_member(client, token, org["id"], project["id"], "wf.moderator@example.com")
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    manager_id = create_org_user(client, token, org["id"], "wf.manager@example.com")
    assigned = client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": manager_id, "role": "project_manager"},
        headers=auth_headers(token),
    )
    assert assigned.status_code == 204, assigned.text
    manager = login(client, "wf.manager@example.com", "Password123!")

    def commented(workflow_id: str) -> str:
        made = client.post(
            f"{base}/workflows/{workflow_id}/comments", json={"body": "From the administrator"}, headers=auth_headers(token),
        )
        assert made.status_code == 201, made.text
        return made.json()["comments"][-1]["id"]

    def delete(workflow_id: str, comment_id: str, who: str) -> int:
        url = f"/api/v1/projects/{project['id']}/artefacts/workflow/{workflow_id}/comments/{comment_id}"
        return client.delete(url, headers=auth_headers(who)).status_code

    shared = commented(company["id"])
    # Rights held in the project the organisation workflow is opened from do not moderate its shared thread.
    assert delete(company["id"], shared, member) == 403
    assert delete(company["id"], shared, manager) == 403
    thread = client.get(f"{base}/workflows/{company['id']}/comments", headers=auth_headers(member)).json()
    assert thread["can_manage"] is False and thread["comments"][0]["can_delete"] is False
    # On the project's own workflow the same rights do.
    assert delete(own["id"], commented(own["id"]), member) == 200

    grant_org_role(client, token, org["id"], user_id, "org_workflow_author")
    assert delete(company["id"], shared, member) == 200
    assert delete(company["id"], commented(company["id"]), token) == 200


def test_steps_and_lanes_are_reordered_and_numbered_without_gaps(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Reorder Co")
    base = project_base(project["id"])
    workflow, diagram, first, second = built_workflow(client, token, base)
    headers = auth_headers(token)
    third = add_step(client, token, base, workflow["id"], diagram["id"], "Third", position=1)

    def order() -> list[str]:
        outline = client.get(f"{base}/workflows/{workflow['id']}", headers=headers).json()["diagrams"][0]
        assert [s["position"] for s in outline["steps"]] == list(range(len(outline["steps"])))
        return [s["id"] for s in outline["steps"]]

    assert order() == [first["id"], third["id"], second["id"]]
    current = client.get(f"{base}/steps/{second['id']}", headers=headers).json()
    moved = client.put(
        f"{base}/steps/{second['id']}", json={"row_version": current["row_version"], "position": 0}, headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert order() == [second["id"], first["id"], third["id"]]

    lanes = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/lanes"
    names = [client.post(lanes, json={"name": name}, headers=headers).json() for name in ("Buyer", "Supplier")]
    assert client.put(f"{lanes}/{names[1]['id']}", json={"position": 0}, headers=headers).status_code == 200
    outline = client.get(f"{base}/workflows/{workflow['id']}", headers=headers).json()["diagrams"][0]
    assert [lane["name"] for lane in outline["lanes"]] == ["Supplier", "Buyer"]


def test_the_ends_of_a_flow_are_changed_only_to_steps_of_its_diagram(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Flow Ends Co")
    base = project_base(project["id"])
    workflow, diagram, first, second = built_workflow(client, token, base)
    headers = auth_headers(token)
    third = add_step(client, token, base, workflow["id"], diagram["id"], "Third")
    other = add_diagram(client, token, base, workflow["id"], "Other")
    elsewhere = add_step(client, token, base, workflow["id"], other["id"], "Elsewhere")
    flows = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/flows"
    made = client.post(flows, json={"source_step_id": first["id"], "target_step_id": second["id"]}, headers=headers)
    assert made.status_code == 201, made.text
    flow = f"{flows}/{made.json()['id']}"

    changed = client.put(flow, json={"target_step_id": third["id"]}, headers=headers)
    assert changed.status_code == 200, changed.text
    assert (changed.json()["source_step_id"], changed.json()["target_step_id"]) == (first["id"], third["id"])
    for end in ("source_step_id", "target_step_id"):
        refused = client.put(flow, json={end: elsewhere["id"]}, headers=headers)
        assert refused.status_code == 400, refused.text
