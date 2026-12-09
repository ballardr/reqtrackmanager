"""
Module: modules.workflow_capture.tests.test_workflow_capture_related

The records related to a proposal's source and what a proposal addresses: what the related-records panel lists and leaves
out, the links made from it only on request, and the rule that a current workflow does not call a proposed one. Each test
has its own organisation.
"""

from __future__ import annotations

import uuid

from app.database import SessionLocal
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    enable_pain_points,
    grant_project_role,
    link,
    make_valid,
    occurs_at,
    org_base,
    pain_point,
    project_base,
    requirement,
    setup,
)
from app.services.lookups import get_or_404
from tests.conftest import auth_headers, create_project


def _derived(client, token, base: str, source_id: str, **fields) -> dict:
    resp = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": source_id, **fields}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _related(client, token, base: str, workflow_id: str, route: str = "related-records", **query) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}/{route}", params=query, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _address(client, token, base: str, workflow_id: str, record_type: str, record_id: str, step_id: str | None = None):
    return client.post(
        f"{base}/workflows/{workflow_id}/addresses",
        json={"record_type": record_type, "record_id": record_id, "step_id": step_id}, headers=auth_headers(token),
    )


def _fixture(client, admin_token, name: str):
    """A project with a current workflow whose first step has a Pain Point, whose whole has another and whose second step is
    implemented by a requirement, and a proposal derived from it: `(org, project, token, base, current, steps, proposal,
    pain points, requirement id)`."""
    org, project, token = setup(client, admin_token, name)
    enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    current, _, first, second = built_workflow(client, token, base, "Order goods")
    slow = pain_point(client, token, project["id"], "Slow approvals")
    lost = pain_point(client, token, project["id"], "Lost orders")
    occurs_at(client, token, org, project, slow, first)
    made = link(client, token, project["id"], "pain_point", lost["id"], "workflow", current["id"], "Occurs at", org["id"])
    assert made.status_code == 201, made.text
    need = requirement(client, token, project["id"])
    implemented = link(client, token, project["id"], "requirement", need, "workflow_step", second["id"], "Implements", org["id"])
    assert implemented.status_code == 201, implemented.text
    proposal = _derived(client, token, base, current["id"])
    return org, project, token, base, current, (first, second), proposal, (slow, lost), need


# --- The related-records panel ----------------------------------------------


def test_the_panel_lists_what_the_source_and_its_steps_are_linked_to_and_marks_nothing_itself(client, admin_token):
    _, _, token, base, current, (first, second), proposal, (slow, lost), need = _fixture(client, admin_token, "WF Related Co")

    shown = _related(client, token, base, proposal["id"])

    assert shown["source"]["id"] == current["id"]
    assert [(t["type"], t["count"]) for t in shown["types"]] == [("pain_point", 2), ("requirement", 1)]
    rows = {r["id"]: r for r in shown["records"]}
    assert rows[slow["id"]]["on_step"]["unique_code"] == first["unique_code"]
    assert rows[slow["id"]]["link_label"] == "Occurs at"
    assert rows[lost["id"]]["on_step"] is None
    assert rows[need]["on_step"]["unique_code"] == second["unique_code"] and rows[need]["link_label"] == "Implements"
    assert all(r["addressed_by"] == [] for r in shown["records"])
    assert [r["id"] for r in _related(client, token, base, proposal["id"], record_type="pain_point")["records"]] == sorted(
        [slow["id"], lost["id"]], key=lambda i: rows[i]["code"],
    )
    assert [e.action for e in audit_events(proposal["id"])] == ["derived"]


def test_a_link_is_made_only_by_a_request_and_then_shows_on_the_row(client, admin_token):
    _, project, token, base, current, (first, _), proposal, (slow, lost), need = _fixture(
        client, admin_token, "WF Address Co",
    )
    step = next(s for s in proposal["diagrams"][0]["steps"] if s["name"] == first["name"])

    assert _address(client, token, base, proposal["id"], "pain_point", slow["id"], step["id"]).status_code == 204
    assert _address(client, token, base, proposal["id"], "pain_point", lost["id"]).status_code == 204
    rows = {r["id"]: r for r in _related(client, token, base, proposal["id"])["records"]}
    assert [(a["kind"], a["unique_code"]) for a in rows[slow["id"]]["addressed_by"]] == [("step", step["unique_code"])]
    assert [(a["kind"], a["unique_code"]) for a in rows[lost["id"]]["addressed_by"]] == [("workflow", proposal["unique_code"])]
    assert rows[need]["addressed_by"] == []
    # The source is untouched and its own list never claims to be addressed.
    assert all(r["addressed_by"] == [] for r in _related(client, token, base, current["id"], "linked-records")["records"])

    assert _address(client, token, base, proposal["id"], "pain_point", slow["id"], step["id"]).status_code == 409
    assert _address(client, token, base, proposal["id"], "requirement", need).status_code == 400
    assert _address(client, token, base, proposal["id"], "pain_point", slow["id"], first["id"]).status_code == 400
    assert _address(client, token, base, proposal["id"], "pain_point", str(uuid.uuid4())).status_code == 404


def test_a_deleted_step_no_longer_addresses_anything(client, admin_token):
    _, _, token, base, _, (first, _), proposal, (slow, _), _ = _fixture(client, admin_token, "WF Address Gone Co")
    step = next(s for s in proposal["diagrams"][0]["steps"] if s["name"] == first["name"])
    assert _address(client, token, base, proposal["id"], "pain_point", slow["id"], step["id"]).status_code == 204
    removed = client.delete(f"{base}/steps/{step['id']}?delete_links=true", headers=auth_headers(token))
    assert removed.status_code == 204, removed.text

    rows = {r["id"]: r for r in _related(client, token, base, proposal["id"])["records"]}
    assert rows[slow["id"]]["addressed_by"] == []


def test_a_record_the_reader_may_not_open_is_left_out_without_a_count(client, admin_token):
    org, _, token, base, _, _, proposal, (slow, lost), need = _fixture(client, admin_token, "WF Related Hidden Co")
    off = client.put(f"/api/v1/orgs/{org['id']}/modules/context_strategy", json={"enabled": False}, headers=auth_headers(token))
    assert off.status_code == 200, off.text

    shown = _related(client, token, base, proposal["id"])
    assert [r["id"] for r in shown["records"]] == [need]
    assert [t["type"] for t in shown["types"]] == ["requirement"]
    assert _address(client, token, base, proposal["id"], "pain_point", slow["id"]).status_code == 404


def test_a_source_in_another_project_is_listed_with_its_project_and_hidden_from_those_who_cannot_open_it(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Related Nested Co")
    enable_pain_points(client, token, org["id"])
    child = create_project(client, token, org["id"], "Related Child", parent_project_id=parent["id"])
    above, _, first, _ = built_workflow(client, token, project_base(parent["id"]), "Above")
    point = pain_point(client, token, parent["id"], "Slow approvals")
    occurs_at(client, token, org, parent, point, first)
    proposal = _derived(client, token, project_base(child["id"]), above["id"])

    shown = _related(client, token, project_base(child["id"]), proposal["id"])
    assert [r["id"] for r in shown["records"]] == [point["id"]]
    assert shown["records"][0]["from_project_code"] == parent["code"]
    assert _address(client, token, project_base(child["id"]), proposal["id"], "pain_point", point["id"]).status_code == 204

    user_id, author = add_member(client, token, org["id"], child["id"], "wf.related.child@example.com")
    grant_project_role(client, token, child["id"], user_id, "workflow_author")
    locked = _related(client, author, project_base(child["id"]), proposal["id"])
    assert locked["source"]["locked"] is True and locked["records"] == [] and locked["types"] == []


def test_a_proposal_with_no_source_lists_nothing_and_an_organisation_has_no_panel(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Related None Co")
    base = project_base(project["id"])
    alone = create_workflow(client, token, base, "Alone", perspective="proposed")
    assert _related(client, token, base, alone["id"]) == {"source": None, "types": [], "records": []}
    shared = create_workflow(client, token, org_base(org["id"]), "Shared")
    assert client.get(
        f"{org_base(org['id'])}/workflows/{shared['id']}/related-records", headers=auth_headers(token),
    ).status_code == 404


# --- A current workflow does not call a proposed one ------------------------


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


def _perspective(client, token, base: str, workflow_id: str, perspective: str):
    return client.put(
        f"{base}/workflows/{workflow_id}",
        json={"row_version": detail(client, token, base, workflow_id)["row_version"], "perspective": perspective},
        headers=auth_headers(token),
    )


def test_a_current_workflow_cannot_call_a_proposed_one_but_a_proposal_can_call_either(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Reuse Rule Co")
    base = project_base(project["id"])
    current, called, _, _ = built_workflow(client, token, base, "Check credit")
    proposal = _derived(client, token, base, current["id"], title="Check credit, proposed")
    proposed_diagram = proposal["diagrams"][0]
    caller = create_workflow(client, token, base, "Take an order")
    main = add_diagram(client, token, base, caller["id"], "Main")

    refused = _call(client, token, base, caller, main, proposed_diagram)
    assert refused.status_code == 400 and "current workflow cannot call a proposed one" in refused.json()["detail"]
    assert called["id"] in _targets(client, token, base, caller, main)
    assert proposed_diagram["id"] not in _targets(client, token, base, caller, main)

    sketch = create_workflow(client, token, base, "Take an order, proposed", perspective="proposed")
    sketch_main = add_diagram(client, token, base, sketch["id"], "Main")
    assert {called["id"], proposed_diagram["id"]} <= set(_targets(client, token, base, sketch, sketch_main))
    assert _call(client, token, base, sketch, sketch_main, proposed_diagram).status_code == 201
    assert _call(client, token, base, sketch, sketch_main, called, "Also this").status_code == 201


def test_a_change_of_perspective_cannot_break_the_rule(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Reuse Perspective Co")
    base = project_base(project["id"])
    callee, called, _, _ = built_workflow(client, token, base, "Check credit")
    caller = create_workflow(client, token, base, "Take an order")
    main = add_diagram(client, token, base, caller["id"], "Main")
    assert _call(client, token, base, caller, main, called).status_code == 201

    refused = _perspective(client, token, base, callee["id"], "proposed")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "diagram_called"
    assert detail(client, token, base, callee["id"])["perspective"] == "current"

    sketch = create_workflow(client, token, base, "Take an order, proposed", perspective="proposed")
    sketch_main = add_diagram(client, token, base, sketch["id"], "Main")
    other, other_diagram, _, _ = built_workflow(client, token, base, "Pack goods")
    assert _perspective(client, token, base, other["id"], "proposed").status_code == 200
    assert _call(client, token, base, sketch, sketch_main, other_diagram).status_code == 201
    blocked = _perspective(client, token, base, sketch["id"], "current")
    assert blocked.status_code == 409 and "Pack" not in blocked.text and other["unique_code"] in blocked.json()["detail"]
    assert _perspective(client, token, base, other["id"], "current").status_code == 200
    assert _perspective(client, token, base, sketch["id"], "current").status_code == 200


def test_the_flow_check_reports_a_current_workflow_that_calls_a_proposed_one(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Reuse Check Co")
    base = project_base(project["id"])
    callee, called, _, _ = built_workflow(client, token, base, "Check credit")
    caller = create_workflow(client, token, base, "Take an order")
    main = add_diagram(client, token, base, caller["id"], "Main")
    assert _call(client, token, base, caller, main, called).status_code == 201
    make_valid(client, token, base, caller["id"])
    with SessionLocal() as db:
        get_or_404(db, Workflow, uuid.UUID(callee["id"]), "Workflow").perspective = "proposed"
        db.commit()

    problems = client.get(f"{base}/workflows/{caller['id']}/check", headers=auth_headers(token)).json()["problems"]
    assert [p["severity"] for p in problems if p["code"] == "call_proposed"] == ["error"]
    refused = client.post(
        f"{base}/workflows/{caller['id']}/transition",
        json={"to": "active", "row_version": detail(client, token, base, caller["id"])["row_version"]},
        headers=auth_headers(token),
    )
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "workflow_invalid"
