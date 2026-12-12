"""
Module: modules.workflow_capture.tests.test_workflow_capture_step_connections

A step added together with its connections: the request is atomic with one audit event, an insert keeps the sequence the
order implies around it, a branch leaves a gateway, and a placement after an end event needs a way into the step.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    add_step,
    audit_events,
    create_workflow,
    detail,
    project_base,
    setup,
)
from tests.conftest import auth_headers


def _steps(client, token, base, workflow_id) -> list[str]:
    return [s["name"] for s in detail(client, token, base, workflow_id)["content"]["steps"]]


def _post(client, token, base, workflow_id, **payload):
    return client.post(f"{base}/workflows/{workflow_id}/steps", json=payload, headers=auth_headers(token))


def _implied(content: dict) -> set[tuple[str, str]]:
    names = {s["id"]: s["name"] for s in content["steps"]}
    return {(names[f["source_step_id"]], names[f["target_step_id"]]) for f in content["implied_flows"]}


def test_an_insert_keeps_the_sequence_the_order_implies_around_it(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Insert Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Insert")
    first = add_step(client, token, base, workflow["id"], "Raise")
    add_step(client, token, base, workflow["id"], "Approve")
    add_step(client, token, base, workflow["id"], "Insert", after_step_id=first["id"])
    content = detail(client, token, base, workflow["id"])["content"]
    assert [s["name"] for s in content["steps"]] == ["Raise", "Insert", "Approve"]
    assert content["flows"] == []
    assert _implied(content) == {("Raise", "Insert"), ("Insert", "Approve")}


def test_a_step_and_its_connections_are_stored_in_one_request_with_one_audit_event(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Atomic Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Atomic")
    first = add_step(client, token, base, workflow["id"], "Raise", step_type="user_task")
    last = add_step(client, token, base, workflow["id"], "Close")
    made = _post(
        client, token, base, workflow["id"], name="Escalate", after_step_id=first["id"],
        connections=[
            {"step_id": first["id"], "direction": "from", "flow_kind": "failure", "label": "Rejected"},
            {"step_id": last["id"], "direction": "to"},
        ],
    )
    assert made.status_code == 201, made.text
    content = detail(client, token, base, workflow["id"])["content"]
    new = made.json()["id"]
    assert {(f["source_step_id"], f["target_step_id"], f["flow_kind"], f["label"]) for f in content["flows"]} == {
        (first["id"], new, "failure", "Rejected"), (new, last["id"], "sequence", ""),
    }
    created = [e for e in audit_events(new) if e.action == "created"]
    assert len(created) == 1 and len((created[0].detail or {})["flow_ids"]) == 2
    assert not [e for e in audit_events(workflow["id"]) if e.action == "flow_added"]


def test_a_refused_connection_stores_neither_the_step_nor_the_other_connections(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Refused Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Refused")
    first = add_step(client, token, base, workflow["id"], "Raise")
    end = add_step(client, token, base, workflow["id"], "Done", step_type="event")
    for connections in (
        [{"step_id": first["id"], "direction": "to"}, {"step_id": first["id"], "direction": "to"}],
        [{"step_id": end["id"], "direction": "to"}, {"step_id": first["id"], "direction": "to", "flow_kind": "message"}],
    ):
        refused = _post(client, token, base, workflow["id"], name="Extra", connections=connections)
        assert refused.status_code == 400, (connections, refused.text)
        assert _steps(client, token, base, workflow["id"]) == ["Raise", "Done"]
        assert detail(client, token, base, workflow["id"])["content"]["flows"] == []
    elsewhere = _post(
        client, token, base, workflow["id"], name="Extra",
        connections=[{"step_id": "00000000-0000-0000-0000-000000000000", "direction": "to"}],
    )
    assert elsewhere.status_code == 400, elsewhere.text
    assert _steps(client, token, base, workflow["id"]) == ["Raise", "Done"]


def test_a_branch_leaves_a_gateway_with_a_labelled_connection(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Branch Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Branch")
    gateway = add_step(client, token, base, workflow["id"], "In stock?", step_type="exclusive_gateway")
    yes = _post(
        client, token, base, workflow["id"], name="Ship", after_step_id=gateway["id"],
        connections=[{"step_id": gateway["id"], "direction": "from", "label": "Yes"}],
    )
    no = _post(
        client, token, base, workflow["id"], name="Backorder", after_step_id=yes.json()["id"],
        connections=[{"step_id": gateway["id"], "direction": "from", "label": "No"}],
    )
    assert yes.status_code == 201 and no.status_code == 201
    content = detail(client, token, base, workflow["id"])["content"]
    assert sorted((f["label"], f["flow_kind"]) for f in content["flows"]) == [("No", "sequence"), ("Yes", "sequence")]


def test_a_placement_after_an_event_that_ends_the_flow_needs_a_connection_into_the_step(client, admin_token):
    _, project, token = setup(client, admin_token, "WF After End Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "After end")
    gateway = add_step(client, token, base, workflow["id"], "In stock?", step_type="exclusive_gateway")
    end = add_step(client, token, base, workflow["id"], "Done", step_type="event", flow_role="end")
    refused = _post(client, token, base, workflow["id"], name="Orphan", after_step_id=end["id"])
    assert refused.status_code == 400 and "ends the flow" in refused.json()["detail"]
    assert _steps(client, token, base, workflow["id"]) == ["In stock?", "Done"]
    allowed = _post(
        client, token, base, workflow["id"], name="Backorder", after_step_id=end["id"],
        connections=[{"step_id": gateway["id"], "direction": "from", "label": "No"}],
    )
    assert allowed.status_code == 201, allowed.text
    assert _steps(client, token, base, workflow["id"]) == ["In stock?", "Done", "Backorder"]
    by_position = _post(client, token, base, workflow["id"], name="Later", position=2)
    assert by_position.status_code == 201, by_position.text


def test_a_placement_after_the_last_event_is_allowed_because_the_order_gives_it_an_exit(client, admin_token):
    _, project, token = setup(client, admin_token, "WF After Last Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "After last")
    add_step(client, token, base, workflow["id"], "Raise")
    last = add_step(client, token, base, workflow["id"], "Done", step_type="event")
    content = detail(client, token, base, workflow["id"])["content"]
    assert {s["name"]: s["event_look"] for s in content["steps"]} == {"Raise": None, "Done": "end"}
    added = _post(client, token, base, workflow["id"], name="Later", after_step_id=last["id"])
    assert added.status_code == 201, added.text
    content = detail(client, token, base, workflow["id"])["content"]
    assert {s["name"]: s["event_look"] for s in content["steps"]}["Done"] == "intermediate"
