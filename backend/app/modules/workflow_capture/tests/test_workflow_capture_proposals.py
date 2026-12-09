"""
Module: modules.workflow_capture.tests.test_workflow_capture_proposals

Deriving a proposal from a workflow and adopting it: what is copied and what is not, which sources may be used, how a
current workflow lists its proposals, and what adoption changes, refuses and archives. Each test has its own organisation.
"""

from __future__ import annotations

import uuid

from app.database import SessionLocal
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    enable_pain_points,
    grant_project_role,
    make_valid,
    occurs_at,
    org_base,
    pain_point,
    project_base,
    setup,
)
from app.services.lookups import get_or_404
from app.services.relationships import get_all_links
from tests.conftest import auth_headers, create_project


def _move(client, token, base: str, workflow_id: str, to: str, comment: str = ""):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version, "comment": comment},
        headers=auth_headers(token),
    )


def _activate(client, token, base: str, workflow_id: str) -> dict:
    make_valid(client, token, base, workflow_id)
    resp = _move(client, token, base, workflow_id, "active")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _derive(client, token, base: str, source_id: str, **fields):
    return client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": source_id, **fields}, headers=auth_headers(token),
    )


def _derived(client, token, base: str, source_id: str, **fields) -> dict:
    resp = _derive(client, token, base, source_id, **fields)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _adopt(client, token, base: str, workflow_id: str, *, archive: bool = False, row_version: int | None = None):
    if row_version is None:
        row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/adopt", json={"row_version": row_version, "archive_previous": archive},
        headers=auth_headers(token),
    )


def _person(client, token, org, project, email: str, *roles: str) -> str:
    user_id, member = add_member(client, token, org["id"], project["id"], email)
    for role in roles:
        grant_project_role(client, token, project["id"], user_id, role)
    return member


def _versions(client, token, base: str, workflow_id: str) -> list[dict]:
    resp = client.get(f"{base}/workflows/{workflow_id}/versions", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _links_of(artefact_type: str, record_id: str) -> int:
    with SessionLocal() as db:
        return len(get_all_links(db, artefact_type, uuid.UUID(record_id), include_cross_project=True))


# --- Deriving ----------------------------------------------------------------


def test_deriving_copies_the_content_with_records_of_its_own_and_none_of_the_links(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Derive Co")
    enable_pain_points(client, token, org["id"])
    base, headers = project_base(project["id"]), auth_headers(token)
    current, diagram, first, second = built_workflow(client, token, base, "Order goods")
    lane = client.post(
        f"{base}/workflows/{current['id']}/diagrams/{diagram['id']}/lanes", json={"name": "Buyer"}, headers=headers,
    ).json()
    moved = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "lane_id": lane["id"]}, headers=headers,
    )
    assert moved.status_code == 200, moved.text
    shown = detail(client, token, base, current["id"])
    handled = client.put(
        f"{base}/workflows/{current['id']}",
        json={"row_version": shown["row_version"], "default_failure_step_id": second["id"]}, headers=headers,
    )
    assert handled.status_code == 200, handled.text
    occurs_at(client, token, org, project, pain_point(client, token, project["id"], "Slow"), first)
    assert client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{first['id']}/tags", json={"tags": ["Hot"]},
        headers=headers,
    ).status_code == 200
    _activate(client, token, base, current["id"])
    before = detail(client, token, base, current["id"])

    proposal = _derived(client, token, base, current["id"])

    assert (proposal["perspective"], proposal["status"]) == ("proposed", "draft")
    assert proposal["title"] == "Order goods (proposed)"
    assert proposal["derived_from"]["id"] == current["id"]
    assert proposal["unique_code"] != current["unique_code"]
    copy = proposal["diagrams"][0]
    assert copy["id"] != diagram["id"] and copy["name"] == diagram["name"]
    assert [s["name"] for s in copy["steps"]] == [s["name"] for s in before["diagrams"][0]["steps"]]
    assert not {s["id"] for s in copy["steps"]} & {s["id"] for s in before["diagrams"][0]["steps"]}
    assert not {s["unique_code"] for s in copy["steps"]} & {s["unique_code"] for s in before["diagrams"][0]["steps"]}
    assert [lane_out["name"] for lane_out in copy["lanes"]] == ["Buyer"]
    assert {s["name"]: s["lane_name"] for s in copy["steps"]}["Raise the order"] == "Buyer"
    assert sorted((f["flow_kind"], f["label"]) for f in copy["flows"]) == sorted(
        (f["flow_kind"], f["label"]) for f in before["diagrams"][0]["flows"]
    )
    assert ("failure", "Submitted") in [(f["flow_kind"], f["label"]) for f in copy["flows"]]
    assert proposal["default_failure_description"] == before["default_failure_description"]
    handler = next(s for s in copy["steps"] if s["id"] == proposal["default_failure_step_id"])
    assert handler["name"] == "Approve the order"
    assert all(_links_of("workflow_step", s["id"]) == 0 for s in copy["steps"])
    assert _links_of("workflow", proposal["id"]) == 0
    tags = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{copy['steps'][0]['id']}/tags", headers=headers,
    )
    assert tags.status_code == 200 and tags.json()["tags"] == []

    after = detail(client, token, base, current["id"])
    assert (after["row_version"], after["status"], after["perspective"]) == (before["row_version"], "active", "current")
    assert _links_of("workflow_step", first["id"]) == 1
    kept = _versions(client, token, base, proposal["id"])
    assert [v["event"] for v in kept] == ["derived"] and kept[0]["source"]["id"] == current["id"]
    event = next(e for e in audit_events(proposal["id"]) if e.action == "derived")
    assert event.detail is not None
    assert event.detail["source_workflow_id"] == current["id"] and event.detail["steps"] == len(copy["steps"])
    assert "Order goods" not in str(event.detail)


def test_a_title_is_taken_and_the_draft_revision_is_copied_only_when_asked(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Derive Choice Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    current, diagram, first, _ = built_workflow(client, token, base, "Order goods")
    _activate(client, token, base, current["id"])
    renamed = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "name": "Raise the request"},
        headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert detail(client, token, base, current["id"])["revision"] is not None

    approved = _derived(client, token, base, current["id"], title="Order goods, faster")
    assert approved["title"] == "Order goods, faster"
    assert "Raise the order" in [s["name"] for s in approved["diagrams"][0]["steps"]]
    draft = _derived(client, token, base, current["id"], source="draft")
    assert "Raise the request" in [s["name"] for s in draft["diagrams"][0]["steps"]]
    assert _derive(client, token, base, current["id"], title="x" * 201).status_code == 422


def test_a_proposal_keeps_a_call_to_another_workflow_and_follows_calls_inside_itself(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Derive Call Co")
    base = project_base(project["id"])
    callee, called, _, _ = built_workflow(client, token, base, "Check credit")
    _activate(client, token, base, callee["id"])
    caller = create_workflow(client, token, base, "Take an order")
    main = add_diagram(client, token, base, caller["id"], "Main")
    sub = add_diagram(client, token, base, caller["id"], "Details")
    for target in (called, sub):
        made = client.post(
            f"{base}/workflows/{caller['id']}/diagrams/{main['id']}/steps",
            json={"name": f"Calls {target['name']}", "step_type": "call_activity", "called_diagram_id": target["id"]},
            headers=auth_headers(token),
        )
        assert made.status_code == 201, made.text

    proposal = _derived(client, token, base, caller["id"])

    steps = {s["name"]: s for d in proposal["diagrams"] for s in d["steps"]}
    own = {d["name"]: d["id"] for d in proposal["diagrams"]}
    assert steps[f"Calls {called['name']}"]["call"]["diagram_id"] == called["id"]
    assert steps["Calls Details"]["call"]["diagram_id"] == own["Details"] != sub["id"]


def test_a_proposal_is_derived_from_the_nested_projects_and_the_organisation_only(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Derive Scope Co")
    child = create_project(client, token, org["id"], "Derive Child", parent_project_id=parent["id"])
    other = create_project(client, token, org["id"], "Derive Other")
    above, _, _, _ = built_workflow(client, token, project_base(parent["id"]), "Above")
    below, _, _, _ = built_workflow(client, token, project_base(child["id"]), "Below")
    elsewhere, _, _, _ = built_workflow(client, token, project_base(other["id"]), "Elsewhere")
    shared, _, _, _ = built_workflow(client, token, org_base(org["id"]), "Shared")

    from_above = _derived(client, token, project_base(child["id"]), above["id"])
    assert from_above["project_id"] == child["id"] and from_above["derived_from"]["project_id"] == parent["id"]
    from_below = _derived(client, token, project_base(parent["id"]), below["id"])
    assert from_below["project_id"] == parent["id"]
    from_org = _derived(client, token, project_base(child["id"]), shared["id"])
    assert from_org["derived_from"]["organization_id"] == org["id"]
    assert _derive(client, token, project_base(child["id"]), elsewhere["id"]).status_code == 400
    assert _derive(client, token, project_base(child["id"]), str(uuid.uuid4())).status_code == 400

    owned = _derived(client, token, org_base(org["id"]), shared["id"])
    assert owned["organization_id"] == org["id"] and owned["project_id"] is None
    assert _derive(client, token, org_base(org["id"]), above["id"]).status_code == 400


def test_a_person_who_cannot_open_the_source_project_cannot_derive_from_it(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Derive Hidden Co")
    child = create_project(client, token, org["id"], "Derive Hidden Child", parent_project_id=parent["id"])
    above, _, _, _ = built_workflow(client, token, project_base(parent["id"]), "Above")
    author = _person(client, token, org, child, "wf.derive.author@example.com", "workflow_author")

    refused = _derive(client, author, project_base(child["id"]), above["id"])
    missing = _derive(client, author, project_base(child["id"]), str(uuid.uuid4()))
    assert refused.status_code == 400 and refused.json() == missing.json()

    reader = _person(client, token, org, child, "wf.derive.reader@example.com")
    assert _derive(client, reader, project_base(child["id"]), above["id"]).status_code == 403


def test_a_workflow_lists_the_proposals_the_viewer_may_open_in_code_order(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Proposals Co")
    child = create_project(client, token, org["id"], "Proposals Child", parent_project_id=parent["id"])
    base = project_base(parent["id"])
    current, _, _, _ = built_workflow(client, token, base, "Order goods")
    first = _derived(client, token, base, current["id"], title="Proposal A")
    second = _derived(client, token, base, current["id"], title="Proposal B")
    deeper = _derived(client, token, project_base(child["id"]), current["id"], title="Proposal C")

    listed = detail(client, token, base, current["id"])["proposals"]
    assert len(listed) == 3
    assert [p["unique_code"] for p in listed] == sorted(p["unique_code"] for p in listed)
    assert {p["id"] for p in listed} == {first["id"], second["id"], deeper["id"]}
    assert {p["title"] for p in listed} == {"Proposal A", "Proposal B", "Proposal C"}
    assert all(p["perspective"] == "proposed" and p["status"] == "draft" for p in listed)

    member = _person(client, token, org, parent, "wf.proposals.member@example.com")
    assert {p["title"] for p in detail(client, member, base, current["id"])["proposals"]} == {"Proposal A", "Proposal B"}


# --- Adopting ----------------------------------------------------------------


def test_adopting_makes_an_active_proposal_current_and_leaves_the_previous_workflow_alone(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Adopt Co")
    base = project_base(project["id"])
    current, _, _, _ = built_workflow(client, token, base, "Order goods")
    _activate(client, token, base, current["id"])
    proposal = _derived(client, token, base, current["id"])
    sibling = _derived(client, token, base, current["id"], title="Another proposal")

    assert _adopt(client, token, base, proposal["id"]).status_code == 409  # a draft
    activated = _activate(client, token, base, proposal["id"])
    assert activated["can_adopt"] is True
    assert detail(client, token, base, current["id"])["can_adopt"] is False
    stale = _adopt(client, token, base, proposal["id"], row_version=activated["row_version"] - 1)
    assert stale.status_code == 409

    adopted = _adopt(client, token, base, proposal["id"])
    assert adopted.status_code == 200, adopted.text
    shown = adopted.json()
    assert (shown["perspective"], shown["status"], shown["can_adopt"]) == ("current", "active", False)
    assert shown["adopted_at"] is not None
    assert shown["derived_from"]["id"] == current["id"]
    assert shown["unique_code"] == proposal["unique_code"]
    previous = detail(client, token, base, current["id"])
    assert (previous["status"], previous["perspective"], previous["adopted_at"]) == ("active", "current", None)
    assert detail(client, token, base, sibling["id"])["perspective"] == "proposed"
    assert _versions(client, token, base, proposal["id"])[0]["event"] == "adopted"
    event = next(e for e in audit_events(proposal["id"]) if e.action == "adopted")
    assert event.detail is not None
    assert event.detail["archived_previous"] is False

    assert _adopt(client, token, base, proposal["id"]).status_code == 409  # no longer a proposal
    assert _adopt(client, token, base, current["id"]).status_code == 409


def test_adoption_can_archive_the_previous_workflow_in_the_same_change(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Adopt Archive Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    current, _, _, _ = built_workflow(client, token, base, "Order goods")
    _activate(client, token, base, current["id"])
    proposal = _derived(client, token, base, current["id"])
    _activate(client, token, base, proposal["id"])

    preview = client.get(f"{base}/workflows/{proposal['id']}/adopt", headers=headers).json()
    assert preview["previous"]["id"] == current["id"] and preview["can_archive_previous"] is True
    assert preview["archive_blocked_by"] is None and preview["proposed_calls"] == []

    assert _adopt(client, token, base, proposal["id"], archive=True).status_code == 200
    assert detail(client, token, base, current["id"])["status"] == "archived"
    assert "archived" in [e.action for e in audit_events(current["id"])]
    assert detail(client, token, base, proposal["id"])["perspective"] == "current"


def test_an_archive_that_is_refused_stops_the_whole_adoption(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Adopt Blocked Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    current, diagram, _, _ = built_workflow(client, token, base, "Order goods")
    _activate(client, token, base, current["id"])
    proposal = _derived(client, token, base, current["id"])
    _activate(client, token, base, proposal["id"])
    caller = create_workflow(client, token, base, "Uses it")
    main = add_diagram(client, token, base, caller["id"], "Main")
    made = client.post(
        f"{base}/workflows/{caller['id']}/diagrams/{main['id']}/steps",
        json={"name": "Call it", "step_type": "call_activity", "called_diagram_id": diagram["id"]}, headers=headers,
    )
    assert made.status_code == 201, made.text

    preview = client.get(f"{base}/workflows/{proposal['id']}/adopt", headers=headers).json()
    assert preview["can_archive_previous"] is True and len(preview["archive_blocked_by"]["callers"]) == 1
    refused = _adopt(client, token, base, proposal["id"], archive=True)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "diagram_called"
    assert detail(client, token, base, proposal["id"])["perspective"] == "proposed"
    assert detail(client, token, base, current["id"])["status"] == "active"
    assert _adopt(client, token, base, proposal["id"]).status_code == 200


def test_the_previous_workflow_of_another_owner_is_not_archived_by_an_adoption(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Adopt Other Co")
    child = create_project(client, token, org["id"], "Adopt Child", parent_project_id=parent["id"])
    above, _, _, _ = built_workflow(client, token, project_base(parent["id"]), "Above")
    _activate(client, token, project_base(parent["id"]), above["id"])
    base = project_base(child["id"])
    proposal = _derived(client, token, base, above["id"])
    _activate(client, token, base, proposal["id"])

    preview = client.get(f"{base}/workflows/{proposal['id']}/adopt", headers=auth_headers(token)).json()
    assert preview["can_archive_previous"] is False and preview["previous"]["id"] == above["id"]
    assert _adopt(client, token, base, proposal["id"], archive=True).status_code == 409
    assert _adopt(client, token, base, proposal["id"]).status_code == 200
    with SessionLocal() as db:
        assert get_or_404(db, Workflow, uuid.UUID(above["id"]), "Workflow").status == "active"


def test_a_proposal_that_calls_another_proposal_waits_until_the_call_goes(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Adopt Calls Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    current, _, _, _ = built_workflow(client, token, base, "Order goods")
    _activate(client, token, base, current["id"])
    callee = _derived(client, token, base, current["id"], title="Credit check, proposed")
    _activate(client, token, base, callee["id"])
    proposal = _derived(client, token, base, current["id"])
    main = proposal["diagrams"][0]
    made = client.post(
        f"{base}/workflows/{proposal['id']}/diagrams/{main['id']}/steps",
        json={"name": "Check credit", "step_type": "call_activity", "called_diagram_id": callee["diagrams"][0]["id"]},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    by_type = {s["step_type"]: s["id"] for s in main["steps"]}
    for source, target in ((by_type["start_event"], made.json()["id"]), (made.json()["id"], by_type["end_event"])):
        flow = client.post(
            f"{base}/workflows/{proposal['id']}/diagrams/{main['id']}/flows",
            json={"source_step_id": source, "target_step_id": target}, headers=headers,
        )
        assert flow.status_code == 201, flow.text
    _activate(client, token, base, proposal["id"])

    preview = client.get(f"{base}/workflows/{proposal['id']}/adopt", headers=headers).json()
    assert [w["id"] for w in preview["proposed_calls"]] == [callee["id"]]
    refused = _adopt(client, token, base, proposal["id"])
    assert refused.status_code == 409 and callee["unique_code"] in refused.json()["detail"]

    assert _adopt(client, token, base, callee["id"]).status_code == 200
    assert _adopt(client, token, base, proposal["id"]).status_code == 200


def test_with_approval_required_only_an_approver_adopts_and_separation_applies(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Adopt Approval Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    assert client.put(
        f"{base}/approval-settings", json={"approval_required": True}, headers=headers,
    ).status_code == 200
    author = _person(client, token, org, project, "wf.adopt.author@example.com", "workflow_author")
    approver = _person(client, token, org, project, "wf.adopt.approver@example.com", "workflow_approver")
    both = _person(client, token, org, project, "wf.adopt.both@example.com", "workflow_author", "workflow_approver")
    current, _, _, _ = built_workflow(client, author, base, "Order goods")
    make_valid(client, author, base, current["id"])
    for who, to in ((author, "in_review"), (approver, "active")):
        assert _move(client, who, base, current["id"], to).status_code == 200
    proposal = _derived(client, both, base, current["id"])
    assert _move(client, both, base, proposal["id"], "in_review").status_code == 200
    assert _move(client, approver, base, proposal["id"], "active").status_code == 200

    assert detail(client, author, base, proposal["id"])["can_adopt"] is False
    assert _adopt(client, author, base, proposal["id"]).status_code == 403
    assert detail(client, approver, base, proposal["id"])["can_adopt"] is True
    assert client.put(
        f"/api/v1/projects/{project['id']}/approval-separation/workflow", json={"separate_approver": True},
        headers=headers,
    ).status_code == 200
    assert _adopt(client, both, base, proposal["id"]).status_code == 403  # the creator
    assert _adopt(client, approver, base, proposal["id"]).status_code == 200


def test_an_organisation_proposal_is_adopted_like_a_project_one(client, admin_token):
    org, _, token = setup(client, admin_token, "WF Adopt Org Co")
    base = org_base(org["id"])
    current, _, _, _ = built_workflow(client, token, base, "Shared order")
    _activate(client, token, base, current["id"])
    proposal = _derived(client, token, base, current["id"])
    _activate(client, token, base, proposal["id"])

    assert _adopt(client, token, base, proposal["id"], archive=True).status_code == 200
    assert detail(client, token, base, current["id"])["status"] == "archived"
    assert detail(client, token, base, proposal["id"])["perspective"] == "current"


def test_a_workflow_with_no_diagram_derives_an_empty_proposal(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Derive Empty Co")
    base = project_base(project["id"])
    empty = create_workflow(client, token, base, "Nothing yet")
    proposal = _derived(client, token, base, empty["id"])
    assert proposal["diagrams"] == [] and proposal["derived_from"]["id"] == empty["id"]
    diagram = add_diagram(client, token, base, proposal["id"])
    assert add_step(client, token, base, proposal["id"], diagram["id"], "A step")["unique_code"]
