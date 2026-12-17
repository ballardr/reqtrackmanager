"""
Module: modules.workflow_capture.tests.test_workflow_capture_calls

A step calling another workflow: which workflows may be called and by which steps, cycles, what a person who cannot
open the called workflow is told, the used-by list, and what a call blocks. Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    add_member,
    add_step,
    approve,
    built_workflow,
    create_workflow,
    detail,
    grant_project_role,
    make_valid,
    org_base,
    project_base,
    setup,
    start_revision,
)
from tests.conftest import auth_headers, create_project


def _callee(client, token, base: str, title: str = "Check credit") -> dict:
    """An Approved workflow, which is the only kind a step may call."""
    workflow = built_workflow(client, token, base, title)[0]
    return approve(client, token, base, workflow["id"])


def _revising(client, token, base: str, title: str) -> dict:
    """A workflow approved once and now a draft revision: callable, and open to edits such as a new call."""
    approved = _callee(client, token, base, title)
    return start_revision(client, token, base, approved["id"])


def _caller(client, token, base: str, title: str = "Take an order") -> dict:
    return create_workflow(client, token, base, title)


def _call(client, token, base: str, workflow: dict, target: dict, name: str = "Do the check", **fields):
    return client.post(
        f"{base}/workflows/{workflow['id']}/steps",
        json={"name": name, "called_workflow_id": target["id"], **fields}, headers=auth_headers(token),
    )


def _targets(client, token, base: str, workflow: dict) -> list[str]:
    resp = client.get(f"{base}/workflows/{workflow['id']}/call-targets", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return [target["workflow_id"] for target in resp.json()]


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


def test_a_call_names_the_called_workflow_and_the_called_workflow_names_its_callers(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Co")
    base = project_base(project["id"])
    callee = _callee(client, token, base)
    caller = _caller(client, token, base)
    assert callee["id"] in _targets(client, token, base, caller)

    made = _call(client, token, base, caller, callee)
    assert made.status_code == 201, made.text
    step = made.json()
    assert step["call"]["locked"] is False
    assert (step["call"]["unique_code"], step["call"]["title"]) == (callee["unique_code"], callee["title"])

    shown = detail(client, token, base, callee["id"])["content"]["used_by"]
    assert shown["hidden"] == 0
    assert [(c["unique_code"], c["step_code"]) for c in shown["callers"]] == [(caller["unique_code"], step["unique_code"])]
    # Both references carry the owning project's code, which tells equal codes of two projects apart.
    assert step["call"]["from_project_code"] == project["code"]
    assert shown["callers"][0]["from_project_code"] == project["code"]


def test_only_a_task_without_children_calls_and_a_call_goes_with_the_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Type Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    called = _callee(client, token, base)
    caller = _caller(client, token, base)
    for refused in (
        _call(client, token, base, caller, called, step_type="event"),
        _call(client, token, base, caller, called, step_type="exclusive_gateway"),
    ):
        assert refused.status_code == 400, refused.text

    step = _call(client, token, base, caller, called, step_type="user_task").json()
    assert step["call"]["workflow_id"] == called["id"]
    # A step with child steps takes no call.
    parent = add_step(client, token, base, caller["id"], "Container")
    add_step(client, token, base, caller["id"], "Inside", parent_step_id=parent["id"])
    refused = client.put(
        f"{base}/steps/{parent['id']}", json={"row_version": parent["row_version"], "called_workflow_id": called["id"]},
        headers=headers,
    )
    assert refused.status_code == 400, refused.text

    changed = client.put(
        f"{base}/steps/{step['id']}", json={"row_version": step["row_version"], "step_type": "event"}, headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["call"] is None


def test_a_call_that_would_make_a_workflow_call_itself_is_refused_and_not_offered(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Cycle Co")
    base = project_base(project["id"])
    first, second, third = (_revising(client, token, base, name) for name in ("First", "Second", "Third"))
    assert _call(client, token, base, first, second).status_code == 201
    assert _call(client, token, base, second, third).status_code == 201

    own = _call(client, token, base, third, third)
    assert own.status_code == 400 and "itself" in own.json()["detail"]
    closing = _call(client, token, base, third, first)
    assert closing.status_code == 400, closing.text
    assert "call itself" in closing.json()["detail"]
    offered = _targets(client, token, base, third)
    assert first["id"] not in offered and second["id"] not in offered and third["id"] not in offered


def test_organisation_workflows_and_the_project_tree_may_be_called_and_nothing_else(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Reach Co")
    child = create_project(client, token, org["id"], "WF Reach Child", parent_project_id=parent["id"], can_be_parent=True)
    sibling = create_project(client, token, org["id"], "WF Reach Sibling", parent_project_id=parent["id"])
    other = create_project(client, token, org["id"], "WF Reach Other Tree")
    organisation = _callee(client, token, org_base(org["id"]), "Organisation check")
    in_parent = _callee(client, token, project_base(parent["id"]), "Parent check")
    in_sibling = _callee(client, token, project_base(sibling["id"]), "Sibling check")
    elsewhere = _callee(client, token, project_base(other["id"]), "Other check")
    base = project_base(child["id"])
    caller = _caller(client, token, base)

    offered = _targets(client, token, base, caller)
    assert {organisation["id"], in_parent["id"], in_sibling["id"]} <= set(offered)
    assert elsewhere["id"] not in offered
    listed = client.get(f"{base}/workflows/{caller['id']}/call-targets", headers=auth_headers(token)).json()
    codes = {target["workflow_id"]: target["from_project_code"] for target in listed}
    assert (codes[organisation["id"]], codes[in_parent["id"]], codes[in_sibling["id"]]) == (
        None, parent["code"], sibling["code"],
    )
    for target in (organisation, in_parent, in_sibling):
        assert _call(client, token, base, caller, target, f"Call {target['id']}").status_code == 201
    assert _call(client, token, base, caller, elsewhere).status_code == 400

    # An organisation workflow calls organisation workflows only.
    shared = _caller(client, token, org_base(org["id"]), "Shared steps")
    assert _call(client, token, org_base(org["id"]), shared, organisation).status_code == 201
    assert _call(client, token, org_base(org["id"]), shared, in_parent).status_code == 400


def test_a_person_who_cannot_open_the_called_workflow_learns_nothing_about_it(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Hidden Co")
    child = create_project(client, token, org["id"], "WF Hidden Child", parent_project_id=parent["id"])
    secret = _callee(client, token, project_base(parent["id"]), "Confidential escalation")
    base = project_base(child["id"])
    caller = _caller(client, token, base)
    step = _call(client, token, base, caller, secret, "Escalate").json()
    user_id, member = add_member(client, token, org["id"], child["id"], "wf.hidden@example.com")
    grant_project_role(client, token, child["id"], user_id, "workflow_author")

    seen = detail(client, member, base, caller["id"])
    reference = seen["content"]["steps"][0]["call"]
    assert reference["locked"] is True
    assert {value for key, value in reference.items() if key != "locked"} == {None}
    assert "Confidential escalation" not in str(seen) and secret["id"] not in str(seen)
    # The refusal reads as it does for a workflow that does not exist.
    again = _call(client, member, base, caller, secret, "Escalate again")
    assert again.status_code == 400
    assert again.json()["detail"] == _call(client, member, base, caller, {"id": step["id"]}).json()["detail"]
    assert secret["id"] not in _targets(client, member, base, caller)

    # Seen from the called side, a caller out of the person's sight is only counted.
    other_id, parent_member = add_member(client, token, org["id"], parent["id"], "wf.hidden.parent@example.com")
    used = detail(client, parent_member, project_base(parent["id"]), secret["id"])["content"]["used_by"]
    assert (used["callers"], used["hidden"]) == ([], 1)


def test_an_access_token_for_one_project_does_not_see_into_a_related_project(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Token Co")
    child = create_project(client, token, org["id"], "WF Token Child", parent_project_id=parent["id"])
    called = _callee(client, token, project_base(parent["id"]), "Parent only")
    base = project_base(child["id"])
    caller = _caller(client, token, base)
    assert _call(client, token, base, caller, called).status_code == 201
    minted = client.post(
        "/api/v1/me/pats",
        json={"name": "child", "allowed_organization_ids": [org["id"]], "allowed_project_ids": [child["id"]]},
        headers=auth_headers(token),
    )
    assert minted.status_code == 201, minted.text
    limited = minted.json()["token"]

    assert detail(client, limited, base, caller["id"])["content"]["steps"][0]["call"]["locked"] is True
    assert called["id"] not in _targets(client, limited, base, caller)
    assert _call(client, limited, base, caller, called, "Again").status_code == 400


def test_a_called_workflow_is_not_deleted_or_archived_until_the_calls_go(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Block Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    callee = _callee(client, token, base)
    caller = _caller(client, token, base)
    step = _call(client, token, base, caller, callee).json()

    # An Approved workflow is archived, never deleted; the archive is refused while a step calls it.
    assert client.delete(f"{base}/workflows/{callee['id']}", headers=headers).status_code == 409
    refused = _move(client, token, base, callee["id"], "archived")
    assert refused.status_code == 409, refused.text
    problem = refused.json()["detail"]
    assert problem["code"] == "workflow_called"
    assert [c["step_code"] for c in problem["callers"]] == [step["unique_code"]]

    assert client.delete(f"{base}/steps/{step['id']}", headers=headers).status_code == 204
    assert _move(client, token, base, callee["id"], "archived").status_code == 200


def test_only_an_approved_workflow_is_called_and_the_flow_check_accepts_the_call(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Check Co")
    base = project_base(project["id"])
    callee = _callee(client, token, base)
    caller = _caller(client, token, base)
    make_valid(client, token, base, caller["id"])

    step = _call(client, token, base, caller, callee).json()
    assert "call_not_approved" not in _check(client, token, base, caller["id"])
    assert step["call"]["workflow_id"] == callee["id"]

    draft = built_workflow(client, token, base, "Still a draft")[0]
    refused = _call(client, token, base, caller, draft, "Call the draft")
    assert refused.status_code == 400 and "approved" in refused.json()["detail"]
    assert draft["id"] not in _targets(client, token, base, caller)

    # A revision of the called workflow keeps the approved version in use, so the call stands.
    start_revision(client, token, base, callee["id"])
    assert callee["id"] in _targets(client, token, base, _caller(client, token, base, "Another caller"))
    assert "call_not_approved" not in _check(client, token, base, caller["id"])


def test_a_version_keeps_its_calls_and_a_restore_makes_them_again(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Restore Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    called = _callee(client, token, base)
    caller = _caller(client, token, base)
    step = _call(client, token, base, caller, called).json()
    saved = client.post(f"{base}/workflows/{caller['id']}/versions", json={}, headers=headers)
    assert saved.status_code == 201, saved.text
    cleared = client.put(
        f"{base}/steps/{step['id']}", json={"row_version": step["row_version"], "called_workflow_id": None}, headers=headers,
    )
    assert cleared.status_code == 200 and cleared.json()["call"] is None

    kept = client.get(f"{base}/workflows/{caller['id']}/versions/{saved.json()['id']}", headers=headers).json()
    assert kept["content"]["steps"][0]["call"]["workflow_id"] == called["id"]
    restored = client.post(
        f"{base}/workflows/{caller['id']}/versions/{saved.json()['id']}/restore",
        json={"row_version": detail(client, token, base, caller["id"])["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["content"]["steps"][0]["call"]["workflow_id"] == called["id"]
