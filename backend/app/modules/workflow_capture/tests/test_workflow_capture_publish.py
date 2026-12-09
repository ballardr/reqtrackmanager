"""
Module: modules.workflow_capture.tests.test_workflow_capture_publish

Publishing a project workflow to the organisation: what the copy holds and what it leaves behind, the choices for calls
that cannot cross, publishing again, who may do it, provenance and the audit trail. Each test has its own organisation.
"""

from __future__ import annotations

import base64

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
    make_valid,
    org_base,
    project_base,
    requirement,
    setup,
)
from tests.conftest import auth_headers, create_project

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _preview(client, token, base: str, workflow_id: str, **params):
    return client.get(f"{base}/workflows/{workflow_id}/publish", params=params, headers=auth_headers(token))


def _publish(client, token, base: str, workflow_id: str, **body):
    """Publishes what the preview offers, with `body` replacing any part of the request."""
    shown = _preview(client, token, base, workflow_id, **({"source": body["source"]} if "source" in body else {}))
    assert shown.status_code == 200, shown.text
    preview = shown.json()
    request = {
        "source": preview["source"], "row_version": preview["row_version"],
        "mode": "update" if preview["target"] else "new",
        "target_row_version": preview["target"]["row_version"] if preview["target"] else None, **body,
    }
    return client.post(f"{base}/workflows/{workflow_id}/publish", json=request, headers=auth_headers(token))


def _published(client, token, base: str, workflow_id: str, **body) -> dict:
    resp = _publish(client, token, base, workflow_id, **body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _steps(shown: dict) -> dict[str, dict]:
    return {s["name"]: s for d in shown["diagrams"] for s in d["steps"]}


def _move(client, token, base: str, workflow_id: str, to: str):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version},
        headers=auth_headers(token),
    )


def _rename(client, token, base: str, step: dict, name: str) -> None:
    current = client.get(f"{base}/steps/{step['id']}", headers=auth_headers(token)).json()
    resp = client.put(
        f"{base}/steps/{step['id']}", json={"row_version": current["row_version"], "name": name},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _attach(client, token, base: str, workflow_id: str, name: str, data: bytes, content_type: str) -> str:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/files", files={"file": (name, data, content_type)}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _linked_from(client, token, project_id: str, step_id: str, other_id: str) -> bool:
    """Whether the step's link graph, read from the project, reaches the record."""
    graph = client.get(
        f"/api/v1/projects/{project_id}/artefacts/workflow_step/{step_id}/link-graph", headers=auth_headers(token),
    )
    assert graph.status_code == 200, graph.text
    return other_id in graph.text


def test_a_publish_copies_the_content_and_leaves_the_rest_in_the_project(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Publish Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    workflow, diagram, first, second = built_workflow(client, token, base)
    picture = _attach(client, token, base, workflow["id"], "plan.png", _PNG, "image/png")
    _attach(client, token, base, workflow["id"], "private.txt", b"project only", "text/plain")
    current = detail(client, token, base, workflow["id"])
    resp = client.put(
        f"{base}/workflows/{workflow['id']}",
        json={"row_version": current["row_version"], "purpose": f"See ![the plan](attachment:{picture})."},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    recorded = requirement(client, token, project["id"], "Orders are recorded")
    assert link(
        client, token, project["id"], "requirement", recorded, "workflow_step", first["id"], "Implements", org["id"],
    ).status_code == 201
    assert client.post(f"{base}/steps/{first['id']}/comments", json={"body": "Why?"}, headers=headers).status_code == 201
    tags = f"/api/v1/projects/{project['id']}/artefacts/workflow_step"
    assert client.post(f"{tags}/{first['id']}/tags", json={"name": "Internal"}, headers=headers).status_code == 201

    shown = _preview(client, token, base, workflow["id"]).json()
    assert (shown["sources"], shown["diagrams"], shown["steps"], shown["flows"]) == (["draft"], 1, 2, 1)
    assert (shown["pictures"], shown["calls"], shown["target"]) == (["plan.png"], [], None)
    made = _published(client, token, base, workflow["id"])

    copy = detail(client, token, shared, made["id"])
    assert (copy["status"], copy["organization_id"], copy["title"]) == ("draft", org["id"], workflow["title"])
    assert copy["id"] != workflow["id"] and copy["derived_from"] is None
    assert copy["owner"]["id"] is not None
    assert [d["name"] for d in copy["diagrams"]] == [diagram["name"]]
    assert set(_steps(copy)) == {"Raise the order", "Approve the order"}
    assert not {s["id"] for s in _steps(copy).values()} & {first["id"], second["id"]}
    assert [(f["label"], f["flow_kind"]) for f in copy["diagrams"][0]["flows"]] == [("Submitted", "failure")]
    files = client.get(f"{shared}/workflows/{made['id']}/files", headers=headers).json()
    assert [f["filename"] for f in files] == ["plan.png"] and files[0]["id"] != picture
    assert files[0]["id"] in copy["purpose"] and picture not in copy["purpose"]
    # No link, comment or tag came with it.
    copied = _steps(copy)["Raise the order"]["id"]
    assert not _linked_from(client, token, project["id"], copied, recorded)
    thread = client.get(f"{base}/steps/{copied}/comments", headers=headers)
    assert thread.status_code == 200, thread.text
    assert thread.json()["comments"] == []
    assert client.get(f"{tags}/{copied}/tags", headers=headers).json()["tags"] == []

    assert copy["published_from"]["id"] == workflow["id"] and copy["published_from"]["locked"] is False
    source = detail(client, token, base, workflow["id"])
    assert [c["id"] for c in source["published_copies"]] == [made["id"]]
    assert source["row_version"] == shown["row_version"]
    kept = client.get(f"{base}/workflows/{workflow['id']}/versions", headers=headers).json()
    assert (kept[0]["event"], kept[0]["comment"]) == ("published", "Published to organisation")
    arrived = client.get(f"{shared}/workflows/{made['id']}/versions", headers=headers).json()
    assert (arrived[0]["event"], arrived[0]["source_version_no"]) == ("published_from_project", kept[0]["version_no"])
    assert arrived[0]["source"]["id"] == workflow["id"]

    events = [e for e in audit_events(made["id"]) if e.action == "published"]
    assert len(events) == 1
    assert (str(events[0].project_id), str(events[0].organization_id)) == (project["id"], org["id"])
    assert events[0].organization_control is True
    recorded_detail = events[0].detail
    assert recorded_detail is not None
    assert set(recorded_detail) == {
        "source_workflow_id", "source_version_no", "version_no", "steps", "calls_replaced", "calls_dropped", "pictures",
        "actors_cleared",
    }
    assert (recorded_detail["steps"], recorded_detail["pictures"]) == (2, 1)


def test_the_approved_version_is_published_unless_the_draft_is_chosen(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Publish Version Co")
    base = project_base(project["id"])
    workflow, _, first, _ = built_workflow(client, token, base)
    make_valid(client, token, base, workflow["id"])
    assert _move(client, token, base, workflow["id"], "active").status_code == 200
    _rename(client, token, base, first, "Raise the order online")

    shown = _preview(client, token, base, workflow["id"]).json()
    assert (shown["source"], shown["sources"]) == ("approved", ["approved", "draft"])
    approved = _published(client, token, base, workflow["id"])
    assert "Raise the order" in _steps(detail(client, token, org_base(org["id"]), approved["id"]))
    draft = _published(client, token, base, workflow["id"], source="draft", mode="new", target_row_version=None)
    assert "Raise the order online" in _steps(detail(client, token, org_base(org["id"]), draft["id"]))


def test_a_call_to_a_project_workflow_becomes_the_choice_made(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Publish Call Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    callee, called, _, _ = built_workflow(client, token, base, "Check credit")
    organisation, organisation_diagram, _, _ = built_workflow(client, token, shared, "Record the sale")
    caller = create_workflow(client, token, base, "Take an order")
    drawing = add_diagram(client, token, base, caller["id"], "Main", kind="bpmn")
    add_step(
        client, token, base, caller["id"], drawing["id"], "Credit", step_type="call_activity",
        called_diagram_id=called["id"],
    )
    add_step(
        client, token, base, caller["id"], drawing["id"], "Sale", step_type="call_activity",
        called_diagram_id=organisation_diagram["id"],
    )

    shown = _preview(client, token, base, caller["id"]).json()
    assert [(c["step_name"], c["call"]["unique_code"], c["organization_copy"]) for c in shown["calls"]] == [
        ("Credit", callee["unique_code"], None),
    ]
    credit = shown["calls"][0]["step_id"]
    assert _publish(client, token, base, caller["id"]).status_code == 400
    assert _publish(client, token, base, caller["id"], calls={credit: "organization"}).status_code == 400
    plain = _published(client, token, base, caller["id"], calls={credit: "task"})
    steps = _steps(detail(client, token, shared, plain["id"]))
    assert (steps["Credit"]["step_type"], steps["Credit"]["call"]) == ("task", None)
    assert steps["Sale"]["call"]["diagram_id"] == organisation_diagram["id"]
    xml = client.get(
        f"{shared}/workflows/{plain['id']}/diagrams/{detail(client, token, shared, plain['id'])['diagrams'][0]['id']}/bpmn",
        headers=auth_headers(token),
    ).json()["xml"]
    # One call activity is left on the drawing; the dropped call is drawn as a task.
    assert (xml.count("<bpmn:callActivity "), xml.count("<bpmn:task ")) == (1, 1)

    published_callee = _published(client, token, base, callee["id"])
    offered = _preview(client, token, base, caller["id"]).json()["calls"][0]
    assert offered["organization_copy"]["id"] == published_callee["id"]
    replaced = _published(
        client, token, base, caller["id"], calls={credit: "organization"}, mode="new", target_row_version=None,
    )
    call = _steps(detail(client, token, shared, replaced["id"]))["Credit"]["call"]
    assert (call["workflow_id"], call["diagram_name"]) == (published_callee["id"], called["name"])


def test_publishing_again_keeps_matched_steps_and_asks_about_linked_ones_that_go(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Republish Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    workflow, diagram, first, second = built_workflow(client, token, base)
    made = _published(client, token, base, workflow["id"])
    before = _steps(detail(client, token, shared, made["id"]))
    # The organisation's own work on its copy: a link on a step that the source then loses.
    wanted = requirement(client, token, project["id"])
    linked = link(
        client, token, project["id"], "requirement", wanted, "workflow_step",
        before["Approve the order"]["id"], "Implements", org["id"],
    )
    assert linked.status_code == 201, linked.text
    # And one on a step the source keeps.
    assert link(
        client, token, project["id"], "requirement", wanted, "workflow_step", before["Raise the order"]["id"],
        "Implements", org["id"],
    ).status_code == 201

    _rename(client, token, base, first, "Raise the order online")
    assert client.delete(f"{base}/steps/{second['id']}", headers=headers).status_code == 204
    add_step(client, token, base, workflow["id"], diagram["id"], "File the order")

    shown = _preview(client, token, base, workflow["id"]).json()
    target = shown["target"]
    assert (target["id"], target["changed_since_publish"], target["versions_since_publish"]) == (made["id"], False, 0)
    assert target["removed_linked_steps"] == [before["Approve the order"]["unique_code"]]
    refused = _publish(client, token, base, workflow["id"])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "steps_in_use"
    assert _publish(client, token, base, workflow["id"], target_row_version=target["row_version"] + 1).status_code == 409
    assert _publish(client, token, base, workflow["id"], row_version=shown["row_version"] + 1).status_code == 409

    again = _published(client, token, base, workflow["id"], removed_steps="delete")
    assert again["id"] == made["id"]
    after = _steps(detail(client, token, shared, made["id"]))
    assert set(after) == {"Raise the order online", "File the order"}
    assert after["Raise the order online"]["id"] == before["Raise the order"]["id"]
    assert after["Raise the order online"]["unique_code"] == before["Raise the order"]["unique_code"]
    assert after["File the order"]["unique_code"] not in {s["unique_code"] for s in before.values()}
    assert _linked_from(client, token, project["id"], after["Raise the order online"]["id"], wanted)
    events = [v["event"] for v in client.get(f"{shared}/workflows/{made['id']}/versions", headers=headers).json()]
    assert events[:2] == ["published_from_project", "before_republish"]

    # The copy as it stood can be restored.
    kept = next(
        v for v in client.get(f"{shared}/workflows/{made['id']}/versions", headers=headers).json()
        if v["event"] == "before_republish"
    )
    restored = client.post(
        f"{shared}/workflows/{made['id']}/versions/{kept['id']}/restore",
        json={"row_version": detail(client, token, shared, made["id"])["row_version"], "linked_steps": "delete"},
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert set(_steps(restored.json())) == {"Raise the order", "Approve the order"}


def test_a_linked_step_may_be_kept_and_an_active_copy_returns_to_draft(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Republish Keep Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    workflow, _, _, second = built_workflow(client, token, base)
    make_valid(client, token, base, workflow["id"])
    made = _published(client, token, base, workflow["id"])
    held = _steps(detail(client, token, shared, made["id"]))["Approve the order"]
    wanted = requirement(client, token, project["id"])
    assert link(
        client, token, project["id"], "requirement", wanted, "workflow_step", held["id"], "Implements", org["id"],
    ).status_code == 201
    assert _move(client, token, shared, made["id"], "active").status_code == 200

    assert client.delete(f"{base}/steps/{second['id']}", headers=auth_headers(token)).status_code == 204
    _published(client, token, base, workflow["id"], removed_steps="keep")

    copy = detail(client, token, shared, made["id"])
    assert copy["status"] == "draft"
    assert _steps(copy)["Approve the order"]["id"] == held["id"]
    assert _linked_from(client, token, project["id"], held["id"], wanted)


def test_a_separate_copy_does_not_take_later_publishes(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Separate Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    workflow, *_ = built_workflow(client, token, base)
    assert _publish(client, token, base, workflow["id"], mode="update").status_code == 409
    first = _published(client, token, base, workflow["id"])
    separate = _published(client, token, base, workflow["id"], mode="new", target_row_version=None)
    assert separate["id"] != first["id"] and separate["unique_code"] != first["unique_code"]
    assert _preview(client, token, base, workflow["id"]).json()["target"]["id"] == first["id"]
    assert len(detail(client, token, base, workflow["id"])["published_copies"]) == 2

    assert _move(client, token, shared, first["id"], "archived").status_code == 200
    refused = _publish(client, token, base, workflow["id"])
    assert refused.status_code == 409 and "archived" in refused.json()["detail"]


def test_deleting_the_source_leaves_the_copy_and_clears_where_it_came_from(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Source Gone Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    made = _published(client, token, base, workflow["id"])
    assert client.delete(f"{base}/workflows/{workflow['id']}", headers=auth_headers(token)).status_code == 204
    copy = detail(client, token, org_base(org["id"]), made["id"])
    assert copy["published_from"] is None and len(_steps(copy)) == 2


def test_publishing_needs_the_organisation_rights_and_a_hidden_source_stays_hidden(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Publish Rights Co")
    other = create_project(client, token, org["id"], "WF Publish Rights Other")
    base, shared = project_base(project["id"]), org_base(org["id"])
    workflow, *_ = built_workflow(client, token, base, "Payroll run")
    user_id, member = add_member(client, token, org["id"], project["id"], "wf.publish@example.com")
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    capabilities = client.get(f"{base}/capabilities", headers=auth_headers(member)).json()
    assert capabilities["publish_workflows"] is False
    assert _preview(client, member, base, workflow["id"]).status_code == 403
    assert client.post(
        f"{base}/workflows/{workflow['id']}/publish", json={"source": "draft", "mode": "new", "row_version": 1},
        headers=auth_headers(member),
    ).status_code == 403

    grant_org_role(client, token, org["id"], user_id, "org_workflow_author")
    assert client.get(f"{base}/capabilities", headers=auth_headers(member)).json()["publish_workflows"] is True
    made = _published(client, member, base, workflow["id"])

    outsider_id, outsider = add_member(client, token, org["id"], other["id"], "wf.publish.other@example.com")
    seen = client.get(
        f"{project_base(other['id'])}/workflows/{made['id']}", headers=auth_headers(outsider),
    )
    assert seen.status_code == 200, seen.text
    provenance = seen.json()["published_from"]
    assert provenance["locked"] is True and provenance["title"] is None and provenance["unique_code"] is None
    # The organisation rights without a view of the source are not enough.
    grant_org_role(client, token, org["id"], outsider_id, "org_workflow_author")
    assert _preview(client, outsider, base, workflow["id"]).status_code == 404
    assert client.post(
        f"{base}/workflows/{workflow['id']}/publish", json={"source": "draft", "mode": "new", "row_version": 1},
        headers=auth_headers(outsider),
    ).status_code == 404
    # A project reading an organisation workflow cannot publish it, and the organisation has no publish of its own.
    assert _preview(client, token, project_base(other["id"]), made["id"]).status_code == 404
    assert _preview(client, token, shared, made["id"]).status_code == 404

    switched = client.put(
        f"/api/v1/orgs/{org['id']}/modules/workflow_capture/subcomponents/organization_workflows",
        json={"enabled": False}, headers=auth_headers(token),
    )
    assert switched.status_code == 200, switched.text
    assert _preview(client, token, base, workflow["id"]).status_code == 409
    assert detail(client, token, base, workflow["id"])["published_copies"] == []


def test_the_publisher_cannot_approve_what_they_published(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Publish Approval Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    workflow, *_ = built_workflow(client, token, base)
    make_valid(client, token, base, workflow["id"])
    made = _published(client, token, base, workflow["id"])
    assert client.put(f"{shared}/approval-settings", json={"approval_required": True}, headers=headers).status_code == 200
    user_id, colleague = add_member(client, token, org["id"], project["id"], "wf.publish.approver@example.com")
    grant_org_role(client, token, org["id"], user_id, "org_workflow_author")
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    # A colleague publishes a new version: neither the creator of the copy nor the new publisher may approve it.
    _published(client, colleague, base, workflow["id"])
    assert _move(client, token, shared, made["id"], "in_review").status_code == 200
    refused = _move(client, colleague, shared, made["id"], "active")
    assert refused.status_code == 403, refused.text
