"""
Module: modules.workflow_capture.tests.test_workflow_capture_copy

Copy workflow and Supersedes: what a copy takes and leaves, which sources may be used, the link that says one workflow
replaces another, and the archive of the replaced workflow when its replacement is approved (and the cases where it is
left as it was, with the reason). Each test has its own organisation.
"""

from __future__ import annotations

import uuid

from app.database import SessionLocal
from app.modules.registry import get_all_link_type_seeds
from app.modules.workflow_capture.tests._helpers import (
    add_member,
    add_step,
    approve,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    grant_project_role,
    link,
    make_valid,
    org_base,
    project_base,
    setup,
    start_revision,
)
from app.services.relationships import get_all_links
from tests.conftest import auth_headers, create_project


def _copy(client, token, base: str, source_id: str, **fields):
    return client.post(f"{base}/workflows/copy", json={"source_workflow_id": source_id, **fields}, headers=auth_headers(token))


def _copied(client, token, base: str, source_id: str, **fields) -> dict:
    resp = _copy(client, token, base, source_id, **fields)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _supersede(client, token, base: str, workflow_id: str, replaced_id: str):
    return client.post(
        f"{base}/workflows/{workflow_id}/supersede", json={"replaced_workflow_id": replaced_id}, headers=auth_headers(token),
    )


def _approved(client, token, base: str, title: str) -> dict:
    """A workflow that passes the flow check and is approved."""
    workflow = built_workflow(client, token, base, title)[0]
    make_valid(client, token, base, workflow["id"])
    return approve(client, token, base, workflow["id"])


def _ready(client, token, base: str, workflow_id: str) -> None:
    make_valid(client, token, base, workflow_id)


def _links_of(artefact_type: str, record_id: str) -> int:
    with SessionLocal() as db:
        return len(get_all_links(db, artefact_type, uuid.UUID(record_id), include_cross_project=True))


# --- Copy workflow -------------------------------------------------------------


def test_a_copy_has_records_of_its_own_and_none_of_the_links(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Copy Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    source, first, second = built_workflow(client, token, base, "Order goods")
    lane = client.post(f"{base}/workflows/{source['id']}/lanes", json={"name": "Buyer"}, headers=headers).json()
    moved = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "lane_id": lane["id"]}, headers=headers,
    )
    assert moved.status_code == 200, moved.text
    make_valid(client, token, base, source["id"])
    approve(client, token, base, source["id"])
    before = detail(client, token, base, source["id"])

    copy = _copied(client, token, base, source["id"])

    assert copy["status"] == "draft" and copy["title"] == "Order goods (copy)"
    assert copy["unique_code"] != source["unique_code"] and copy["replaces"] == []
    steps = copy["content"]["steps"]
    assert [s["name"] for s in steps] == [s["name"] for s in before["content"]["steps"]]
    assert not {s["id"] for s in steps} & {s["id"] for s in before["content"]["steps"]}
    assert not {s["unique_code"] for s in steps} & {s["unique_code"] for s in before["content"]["steps"]}
    assert [lane_out["name"] for lane_out in copy["content"]["lanes"]] == ["Buyer"]
    assert copy["default_failure_description"] == before["default_failure_description"]
    assert _links_of("workflow", copy["id"]) == 0
    assert all(_links_of("workflow_step", s["id"]) == 0 for s in steps)
    assert [e.action for e in audit_events(copy["id"])][-1] == "copied"
    events = client.get(f"{base}/workflows/{copy['id']}/versions", headers=headers).json()
    assert [v["event"] for v in events] == ["copied"]


def test_a_copy_takes_the_approved_content_while_the_source_is_being_revised(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Copy Approved Co")
    base = project_base(project["id"])
    source = _approved(client, token, base, "Order goods")
    start_revision(client, token, base, source["id"])
    add_step(client, token, base, source["id"], "Only in the revision")

    copy = _copied(client, token, base, source["id"])
    assert "Only in the revision" not in [s["name"] for s in copy["content"]["steps"]]
    draft = _copied(client, token, base, source["id"], source="draft", title="From the draft")
    assert "Only in the revision" in [s["name"] for s in draft["content"]["steps"]]
    assert draft["title"] == "From the draft"


def test_a_source_that_is_missing_or_may_not_be_used_reads_the_same(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Copy Source Co")
    other = create_project(client, token, org["id"], "Unrelated Project")
    foreign = create_workflow(client, token, project_base(other["id"]), "Elsewhere")
    base = project_base(project["id"])

    missing = _copy(client, token, base, str(uuid.uuid4()))
    unrelated = _copy(client, token, base, foreign["id"])
    assert missing.status_code == unrelated.status_code == 400
    assert missing.json() == unrelated.json()


def test_a_copy_needs_the_authoring_roles(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Copy Rights Co")
    base = project_base(project["id"])
    source = create_workflow(client, token, base, "Order goods")
    _, member = add_member(client, token, org["id"], project["id"], "wf.copy.member@example.com")
    assert _copy(client, member, base, source["id"]).status_code == 403


def test_a_copy_that_replaces_records_the_link_and_a_cross_project_copy_cannot_replace(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Copy Replaces Co")
    child = create_project(client, token, org["id"], "Copy Child", parent_project_id=parent["id"])
    above = create_workflow(client, token, project_base(parent["id"]), "Above")
    base = project_base(parent["id"])
    source = create_workflow(client, token, base, "Order goods")

    plain = _copied(client, token, base, source["id"], replaces=True)
    assert [r["id"] for r in plain["replaces"]] == [source["id"]]
    assert [r["id"] for r in detail(client, token, base, source["id"])["replaced_by"]] == [plain["id"]]

    copied_down = _copied(client, token, project_base(child["id"]), above["id"])
    assert copied_down["replaces"] == []
    refused = _copy(client, token, project_base(child["id"]), above["id"], replaces=True)
    assert refused.status_code == 409 and "own project" in refused.json()["detail"]


def test_an_organisation_workflow_can_be_copied_without_replacing(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Copy Org Co")
    shared = create_workflow(client, token, org_base(org["id"]), "Shared")
    assert _copy(client, token, org_base(org["id"]), shared["id"]).status_code == 201
    refused = _copy(client, token, org_base(org["id"]), shared["id"], replaces=True)
    assert refused.status_code == 409


# --- Supersedes ----------------------------------------------------------------


def test_the_supersedes_seed_is_a_dedicated_workflow_link_merged_with_the_other_modules(client, admin_token):
    seed = get_all_link_type_seeds()["Supersedes"]
    assert seed.dedicated_endpoint is True
    assert "workflow" in (seed.allowed_source_types or ()) and "workflow" in (seed.allowed_target_types or ())
    assert {"strategy", "decision"} <= set(seed.allowed_source_types or ())
    assert (seed.forward_name, seed.reverse_name) == ("Supersedes", "Is superseded by")


def test_the_generic_link_actions_neither_make_nor_remove_the_supersedes_link(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Supersede Generic Co")
    base = project_base(project["id"])
    old, new = create_workflow(client, token, base, "Old"), create_workflow(client, token, base, "New")
    refused = link(client, token, project["id"], "workflow", new["id"], "workflow", old["id"], "Supersedes", org["id"])
    assert refused.status_code in (400, 409, 422), refused.text
    assert _supersede(client, token, base, new["id"], old["id"]).status_code == 200
    graph = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{new['id']}/link-graph", params={"depth": 1},
        headers=auth_headers(token),
    )
    assert graph.status_code == 200, graph.text
    [edge] = [e for e in graph.json()["edges"] if e["to_id"] == old["id"]]
    assert edge["dedicated"] is True
    gone = client.delete(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{new['id']}/links/{edge['id']}", headers=auth_headers(token),
    )
    assert gone.status_code == 400, gone.text


def test_a_workflow_cannot_replace_itself_twice_over_or_in_a_cycle(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Rules Co")
    base = project_base(project["id"])
    first, second, third = (create_workflow(client, token, base, t) for t in ("First", "Second", "Third"))

    assert _supersede(client, token, base, first["id"], first["id"]).status_code == 409
    assert _supersede(client, token, base, second["id"], first["id"]).status_code == 200
    assert _supersede(client, token, base, second["id"], first["id"]).status_code == 409
    assert _supersede(client, token, base, third["id"], second["id"]).status_code == 200
    closing = _supersede(client, token, base, first["id"], third["id"])
    assert closing.status_code == 409 and "replace each other" in closing.json()["detail"]
    assert _supersede(client, token, base, first["id"], str(uuid.uuid4())).status_code == 404


def test_an_organisation_workflow_and_another_projects_workflow_cannot_be_replaced(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Supersede Scope Co")
    other = create_project(client, token, org["id"], "Other Project")
    base = project_base(project["id"])
    mine = create_workflow(client, token, base, "Mine")
    foreign = create_workflow(client, token, project_base(other["id"]), "Foreign")
    shared = create_workflow(client, token, org_base(org["id"]), "Shared")

    assert _supersede(client, token, base, mine["id"], foreign["id"]).status_code == 404
    assert _supersede(client, token, base, mine["id"], shared["id"]).status_code == 409
    assert client.post(
        f"{org_base(org['id'])}/workflows/{shared['id']}/supersede", json={"replaced_workflow_id": mine["id"]},
        headers=auth_headers(token),
    ).status_code == 404


def test_the_link_can_be_removed_and_a_removal_of_a_missing_link_is_not_found(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Remove Co")
    base = project_base(project["id"])
    old, new = create_workflow(client, token, base, "Old"), create_workflow(client, token, base, "New")
    assert _supersede(client, token, base, new["id"], old["id"]).status_code == 200

    gone = client.delete(f"{base}/workflows/{new['id']}/supersede/{old['id']}", headers=auth_headers(token))
    assert gone.status_code == 200 and gone.json()["replaces"] == []
    assert detail(client, token, base, old["id"])["replaced_by"] == []
    again = client.delete(f"{base}/workflows/{new['id']}/supersede/{old['id']}", headers=auth_headers(token))
    assert again.status_code == 404
    assert [e.action for e in audit_events(new["id"])][-2:] == ["superseded", "supersession_removed"]


# --- Archive on approval -------------------------------------------------------


def test_approving_the_replacement_archives_the_replaced_workflow(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Archive Co")
    base = project_base(project["id"])
    old = _approved(client, token, base, "Order goods")
    new = _copied(client, token, base, old["id"], replaces=True)
    make_valid(client, token, base, new["id"])

    assert detail(client, token, base, old["id"])["status"] == "approved"
    approved = approve(client, token, base, new["id"])

    assert [(o["workflow"]["id"], o["archived"], o["reason"]) for o in approved["archive_outcomes"]] == [(old["id"], True, "")]
    shown = detail(client, token, base, old["id"])
    assert shown["status"] == "withdrawn" and shown["replaced_by"][0]["id"] == new["id"]
    end_state = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{old['id']}/end-state", headers=auth_headers(token),
    ).json()
    assert end_state["outcome"]["reason_kind"] == "superseded"
    assert (end_state["outcome"]["successor_type"], end_state["outcome"]["successor_id"]) == ("workflow", new["id"])
    assert detail(client, token, base, new["id"])["archive_outcomes"] == []
    assert "replaced_archived" in [e.action for e in audit_events(new["id"])]
    assert "withdrawn" in [e.action for e in audit_events(old["id"])]


def test_a_replaced_workflow_that_another_calls_stays_and_the_approval_stands(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Called Co")
    base = project_base(project["id"])
    old = _approved(client, token, base, "Check credit")
    caller = create_workflow(client, token, base, "Take an order")
    added = client.post(
        f"{base}/workflows/{caller['id']}/steps", json={"name": "Check", "called_workflow_id": old["id"]},
        headers=auth_headers(token),
    )
    assert added.status_code == 201, added.text
    new = _copied(client, token, base, old["id"], replaces=True)
    make_valid(client, token, base, new["id"])

    approved = approve(client, token, base, new["id"])

    assert approved["status"] == "approved"
    [outcome] = approved["archive_outcomes"]
    assert outcome["workflow"]["id"] == old["id"] and outcome["archived"] is False and outcome["reason"]
    assert detail(client, token, base, old["id"])["status"] == "approved"


def test_an_approver_who_may_not_archive_leaves_the_replaced_workflow_as_it_was(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Supersede Rights Co")
    base = project_base(project["id"])
    old = _approved(client, token, base, "Order goods")
    new = _copied(client, token, base, old["id"], replaces=True)
    make_valid(client, token, base, new["id"])
    submitted = client.post(
        f"{base}/workflows/{new['id']}/transition",
        json={"to": "under_review", "row_version": detail(client, token, base, new["id"])["row_version"]},
        headers=auth_headers(token),
    )
    assert submitted.status_code == 200, submitted.text
    user_id, approver = add_member(client, token, org["id"], project["id"], "wf.supersede.approver@example.com")
    grant_project_role(client, token, project["id"], user_id, "workflow_approver")

    moved = client.post(
        f"{base}/workflows/{new['id']}/transition",
        json={"to": "approved", "row_version": detail(client, token, base, new["id"])["row_version"]},
        headers=auth_headers(approver),
    )

    assert moved.status_code == 200, moved.text
    [outcome] = moved.json()["archive_outcomes"]
    assert outcome["archived"] is False and outcome["reason"]
    assert detail(client, token, base, old["id"])["status"] == "approved"


def test_replacing_from_an_approved_workflow_archives_at_once_and_an_archived_one_is_left_alone(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Now Co")
    base = project_base(project["id"])
    old = _approved(client, token, base, "Old way")
    new = _approved(client, token, base, "New way")

    done = _supersede(client, token, base, new["id"], old["id"])

    assert done.status_code == 200, done.text
    assert [(o["archived"], o["workflow"]["id"]) for o in done.json()["archive_outcomes"]] == [(True, old["id"])]
    assert detail(client, token, base, old["id"])["status"] == "withdrawn"
    # An approval later has nothing left to archive.
    start_revision(client, token, base, new["id"])
    again = approve(client, token, base, new["id"])
    assert again["archive_outcomes"] == []


def test_an_unapproved_replacement_archives_nothing_until_it_is_approved(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Supersede Draft Co")
    base = project_base(project["id"])
    old = _approved(client, token, base, "Old way")
    new = create_workflow(client, token, base, "New way")
    added = _supersede(client, token, base, new["id"], old["id"])
    assert added.status_code == 200 and added.json()["archive_outcomes"] == []
    assert detail(client, token, base, old["id"])["status"] == "approved"
    _ready(client, token, base, new["id"])
    approved = approve(client, token, base, new["id"])
    assert approved["archive_outcomes"][0]["archived"] is True
    assert detail(client, token, base, old["id"])["status"] == "withdrawn"


def test_a_copy_carries_the_tags_of_its_source_and_the_generic_copy_route_makes_the_same_copy(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Copy Generic Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    source = _approved(client, token, base, "Order goods")
    tagged = client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{source['id']}/tags", json={"tags": ["finance"]}, headers=headers,
    )
    assert tagged.status_code in (200, 201), tagged.text

    dedicated = _copied(client, token, base, source["id"])
    resp = client.post(
        f"/api/v1/projects/{project['id']}/records/workflow/rows/{source['unique_code']}/copy", json={}, headers=headers,
    )
    assert resp.status_code == 201, resp.text
    generic = resp.json()
    assert generic["tags"] == 1

    for copy_id in (dedicated["id"], generic["id"]):
        names = client.get(f"/api/v1/projects/{project['id']}/artefacts/workflow/{copy_id}/tags", headers=headers).json()["tags"]
        assert [t["name"] for t in names] == ["finance"]
    made = detail(client, token, base, generic["id"])
    assert made["status"] == "draft" and made["title"] == "Order goods (copy)"
    assert [s["name"] for s in made["content"]["steps"]] == [s["name"] for s in dedicated["content"]["steps"]]
    assert _links_of("workflow", generic["id"]) == 0
