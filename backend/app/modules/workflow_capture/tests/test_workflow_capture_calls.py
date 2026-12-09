"""
Module: modules.workflow_capture.tests.test_workflow_capture_calls

Calling a diagram from another workflow: which diagrams may be called and by which steps, cycles, what a person who
cannot open the called workflow is told, the used-by list, and what a call blocks. Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    built_workflow,
    create_workflow,
    detail,
    grant_project_role,
    make_valid,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_project


def _callee(client, token, base: str, title: str = "Check credit") -> tuple[dict, dict]:
    """`(workflow, diagram)` of a workflow to be called."""
    workflow, diagram, _, _ = built_workflow(client, token, base, title)
    return workflow, diagram


def _caller(client, token, base: str, title: str = "Take an order", diagram_name: str = "Main") -> tuple[dict, dict]:
    workflow = create_workflow(client, token, base, title)
    return workflow, add_diagram(client, token, base, workflow["id"], diagram_name)


def _call(client, token, base: str, workflow: dict, diagram: dict, target: dict, name: str = "Do the check"):
    return client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/steps",
        json={"name": name, "step_type": "call_activity", "called_diagram_id": target["id"]}, headers=auth_headers(token),
    )


def _targets(client, token, base: str, workflow: dict, diagram: dict) -> list[str]:
    resp = client.get(
        f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/call-targets", headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return [d["id"] for target in resp.json() for d in target["diagrams"]]


def _check(client, token, base: str, workflow_id: str) -> dict[str, str]:
    resp = client.get(f"{base}/workflows/{workflow_id}/check", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {problem["code"]: problem["severity"] for problem in resp.json()["problems"]}


def _move(client, token, base: str, workflow_id: str, to: str):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version},
        headers=auth_headers(token),
    )


def test_a_call_names_the_called_diagram_and_the_called_diagram_names_its_callers(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Co")
    base = project_base(project["id"])
    callee, called = _callee(client, token, base)
    caller, calling = _caller(client, token, base)
    assert called["id"] in _targets(client, token, base, caller, calling)

    made = _call(client, token, base, caller, calling, called)
    assert made.status_code == 201, made.text
    step = made.json()
    assert step["call"]["locked"] is False
    assert (step["call"]["unique_code"], step["call"]["diagram_name"]) == (callee["unique_code"], called["name"])

    shown = detail(client, token, base, callee["id"])["diagrams"][0]["used_by"]
    assert shown["hidden"] == 0
    assert [(c["unique_code"], c["step_code"]) for c in shown["callers"]] == [(caller["unique_code"], step["unique_code"])]
    # Both references carry the owning project's code, which tells equal codes of two projects apart.
    assert step["call"]["from_project_code"] == project["code"]
    assert shown["callers"][0]["from_project_code"] == project["code"]


def test_only_a_call_activity_or_a_blueprint_step_calls_and_a_call_goes_with_the_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Type Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    _, called = _callee(client, token, base)
    caller, calling = _caller(client, token, base)
    refused = client.post(
        f"{base}/workflows/{caller['id']}/diagrams/{calling['id']}/steps",
        json={"name": "A task", "called_diagram_id": called["id"]}, headers=headers,
    )
    assert refused.status_code == 400, refused.text

    step = _call(client, token, base, caller, calling, called).json()
    changed = client.put(
        f"{base}/steps/{step['id']}", json={"row_version": step["row_version"], "step_type": "task"}, headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["call"] is None

    blueprint = add_diagram(client, token, base, caller["id"], "Service", kind="service_blueprint")
    lanes = detail(client, token, base, caller["id"])["diagrams"]
    shown = next(d for d in lanes if d["id"] == blueprint["id"])
    cell = add_step(
        client, token, base, caller["id"], blueprint["id"], "Look up the account", step_type="blueprint_step",
        lane_id=shown["lanes"][0]["id"], stage_id=shown["stages"][0]["id"], called_diagram_id=called["id"],
    )
    assert cell["call"]["diagram_id"] == called["id"]


def test_a_call_that_would_make_a_diagram_call_itself_is_refused_and_not_offered(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Cycle Co")
    base = project_base(project["id"])
    first, one = _caller(client, token, base, "First")
    second, two = _caller(client, token, base, "Second")
    third, three = _caller(client, token, base, "Third")
    assert _call(client, token, base, first, one, two).status_code == 201
    assert _call(client, token, base, second, two, three).status_code == 201

    assert _call(client, token, base, third, three, three).status_code == 400
    closing = _call(client, token, base, third, three, one)
    assert closing.status_code == 400, closing.text
    assert "call itself" in closing.json()["detail"]
    offered = _targets(client, token, base, third, three)
    assert one["id"] not in offered and two["id"] not in offered


def test_organisation_diagrams_and_the_project_tree_may_be_called_and_nothing_else(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Reach Co")
    child = create_project(client, token, org["id"], "WF Reach Child", parent_project_id=parent["id"], can_be_parent=True)
    sibling = create_project(client, token, org["id"], "WF Reach Sibling", parent_project_id=parent["id"])
    other = create_project(client, token, org["id"], "WF Reach Other Tree")
    _, organisation = _callee(client, token, org_base(org["id"]), "Organisation check")
    _, in_parent = _callee(client, token, project_base(parent["id"]), "Parent check")
    _, in_sibling = _callee(client, token, project_base(sibling["id"]), "Sibling check")
    _, elsewhere = _callee(client, token, project_base(other["id"]), "Other check")
    base = project_base(child["id"])
    caller, calling = _caller(client, token, base)

    offered = _targets(client, token, base, caller, calling)
    assert {organisation["id"], in_parent["id"], in_sibling["id"]} <= set(offered)
    assert elsewhere["id"] not in offered
    listed = client.get(
        f"{base}/workflows/{caller['id']}/diagrams/{calling['id']}/call-targets", headers=auth_headers(token),
    ).json()
    codes = {diagram["id"]: target["from_project_code"] for target in listed for diagram in target["diagrams"]}
    assert (codes[organisation["id"]], codes[in_parent["id"]], codes[in_sibling["id"]]) == (
        None, parent["code"], sibling["code"],
    )
    for target in (organisation, in_parent, in_sibling):
        assert _call(client, token, base, caller, calling, target, f"Call {target['id']}").status_code == 201
    assert _call(client, token, base, caller, calling, elsewhere).status_code == 400

    # An organisation workflow calls organisation diagrams only.
    shared, step_holder = _caller(client, token, org_base(org["id"]), "Shared steps")
    assert _call(client, token, org_base(org["id"]), shared, step_holder, organisation).status_code == 201
    assert _call(client, token, org_base(org["id"]), shared, step_holder, in_parent).status_code == 400


def test_a_person_who_cannot_open_the_called_workflow_learns_nothing_about_it(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Hidden Co")
    child = create_project(client, token, org["id"], "WF Hidden Child", parent_project_id=parent["id"])
    secret, called = _callee(client, token, project_base(parent["id"]), "Confidential escalation")
    base = project_base(child["id"])
    caller, calling = _caller(client, token, base)
    step = _call(client, token, base, caller, calling, called, "Escalate").json()
    user_id, member = add_member(client, token, org["id"], child["id"], "wf.hidden@example.com")
    grant_project_role(client, token, child["id"], user_id, "workflow_author")

    seen = detail(client, member, base, caller["id"])
    reference = seen["diagrams"][0]["steps"][0]["call"]
    assert reference["locked"] is True
    assert {value for key, value in reference.items() if key != "locked"} == {None}
    assert "Confidential escalation" not in str(seen) and secret["id"] not in str(seen)
    # The refusal reads as it does for a diagram that does not exist.
    again = _call(client, member, base, caller, calling, called, "Escalate again")
    assert again.status_code == 400
    assert again.json()["detail"] == _call(client, member, base, caller, calling, {"id": step["id"]}).json()["detail"]
    assert called["id"] not in _targets(client, member, base, caller, calling)

    # Seen from the called side, a caller out of the person's sight is only counted.
    other_id, parent_member = add_member(client, token, org["id"], parent["id"], "wf.hidden.parent@example.com")
    used = detail(client, parent_member, project_base(parent["id"]), secret["id"])["diagrams"][0]["used_by"]
    assert (used["callers"], used["hidden"]) == ([], 1)


def test_an_access_token_for_one_project_does_not_see_into_a_related_project(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Token Co")
    child = create_project(client, token, org["id"], "WF Token Child", parent_project_id=parent["id"])
    _, called = _callee(client, token, project_base(parent["id"]), "Parent only")
    base = project_base(child["id"])
    caller, calling = _caller(client, token, base)
    assert _call(client, token, base, caller, calling, called).status_code == 201
    minted = client.post(
        "/api/v1/me/pats",
        json={"name": "child", "allowed_organization_ids": [org["id"]], "allowed_project_ids": [child["id"]]},
        headers=auth_headers(token),
    )
    assert minted.status_code == 201, minted.text
    limited = minted.json()["token"]

    assert detail(client, limited, base, caller["id"])["diagrams"][0]["steps"][0]["call"]["locked"] is True
    assert called["id"] not in _targets(client, limited, base, caller, calling)
    assert _call(client, limited, base, caller, calling, called, "Again").status_code == 400


def test_a_called_diagram_is_not_deleted_or_archived_until_the_calls_go(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Block Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    callee, called = _callee(client, token, base)
    caller, calling = _caller(client, token, base)
    step = _call(client, token, base, caller, calling, called).json()

    for refused in (
        client.delete(f"{base}/workflows/{callee['id']}", headers=headers),
        client.delete(f"{base}/workflows/{callee['id']}/diagrams/{called['id']}", headers=headers),
        _move(client, token, base, callee["id"], "archived"),
    ):
        assert refused.status_code == 409, refused.text
        problem = refused.json()["detail"]
        assert problem["code"] == "diagram_called"
        assert [c["step_code"] for c in problem["callers"]] == [step["unique_code"]]

    assert client.delete(f"{base}/steps/{step['id']}", headers=headers).status_code == 204
    assert _move(client, token, base, callee["id"], "archived").status_code == 200


def test_a_workflow_that_calls_its_own_diagrams_can_be_archived_and_deleted(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Own Call Co")
    base = project_base(project["id"])
    workflow, main = _caller(client, token, base)
    sub = add_diagram(client, token, base, workflow["id"], "Details")
    assert _call(client, token, base, workflow, main, sub).status_code == 201
    assert client.delete(f"{base}/workflows/{workflow['id']}", headers=auth_headers(token)).status_code == 204


def test_the_flow_check_reports_an_unusable_call_and_only_warns_about_none(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Check Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    callee, called = _callee(client, token, base)
    caller, calling = _caller(client, token, base)
    add_step(client, token, base, caller["id"], calling["id"], "Not chosen yet", step_type="call_activity")
    make_valid(client, token, base, caller["id"])
    assert _check(client, token, base, caller["id"])["call_unset"] == "warning"
    assert _move(client, token, base, caller["id"], "active").status_code == 200

    # With approval required, a call to a workflow never approved is an error.
    step = _call(client, token, base, caller, calling, called).json()
    resp = client.put(f"{base}/approval-settings", json={"approval_required": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert _check(client, token, base, caller["id"])["call_not_active"] == "error"
    submitted = _move(client, token, base, caller["id"], "in_review")
    assert submitted.status_code == 409
    assert submitted.json()["detail"]["code"] == "workflow_invalid"

    second, calling_two = _caller(client, token, base, "Another caller")
    refused = _call(client, token, base, second, calling_two, called)
    assert refused.status_code == 400 and "approved" in refused.json()["detail"]
    assert step["call"]["diagram_id"] == called["id"]


def test_a_diagram_that_is_only_called_need_not_have_a_start_event(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Called Start Co")
    base = project_base(project["id"])
    workflow, main = _caller(client, token, base)
    sub = add_diagram(client, token, base, workflow["id"], "Details", kind="bpmn")
    add_step(client, token, base, workflow["id"], sub["id"], "Only a task")
    assert _check(client, token, base, workflow["id"]).get("missing_start") == "error"
    assert _call(client, token, base, workflow, main, sub).status_code == 201
    shown = client.get(f"{base}/workflows/{workflow['id']}/check", headers=auth_headers(token)).json()["problems"]
    assert [p["severity"] for p in shown if p["code"] == "missing_start" and p["diagram_id"] == sub["id"]] == ["warning"]


def test_a_version_keeps_its_calls_and_a_restore_makes_them_again(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Restore Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    _, called = _callee(client, token, base)
    caller, calling = _caller(client, token, base)
    step = _call(client, token, base, caller, calling, called).json()
    saved = client.post(f"{base}/workflows/{caller['id']}/versions", json={}, headers=headers)
    assert saved.status_code == 201, saved.text
    cleared = client.put(
        f"{base}/steps/{step['id']}", json={"row_version": step["row_version"], "called_diagram_id": None}, headers=headers,
    )
    assert cleared.status_code == 200 and cleared.json()["call"] is None

    kept = client.get(f"{base}/workflows/{caller['id']}/versions/{saved.json()['id']}", headers=headers).json()
    assert kept["diagrams"][0]["steps"][0]["call"]["diagram_id"] == called["id"]
    restored = client.post(
        f"{base}/workflows/{caller['id']}/versions/{saved.json()['id']}/restore",
        json={"row_version": detail(client, token, base, caller["id"])["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["diagrams"][0]["steps"][0]["call"]["diagram_id"] == called["id"]
