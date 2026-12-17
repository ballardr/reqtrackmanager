"""
Module: modules.workflow_capture.tests.test_workflow_capture_related

The records linked to a workflow and its steps: what the linked-records read lists and leaves out, that an organisation
workflow has none, and the related-records panel of a workflow that replaces another (its default source, a chosen source,
what it marks and the links made from it only on request). Each test has its own organisation.
"""

from __future__ import annotations

import uuid

from app.modules.workflow_capture.tests._helpers import (
    add_member,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    enable_pain_points,
    grant_project_role,
    link,
    occurs_at,
    org_base,
    pain_point,
    project_base,
    requirement,
    setup,
)
from tests.conftest import auth_headers, create_project


def _linked(client, token, base: str, workflow_id: str, **query) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}/linked-records", params=query, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _fixture(client, admin_token, name: str):
    """A project with a workflow whose first step has a Pain Point, whose whole has another and whose second step is
    implemented by a requirement: `(org, project, token, base, workflow, steps, pain points, requirement id)`."""
    org, project, token = setup(client, admin_token, name)
    enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base, "Order goods")
    slow = pain_point(client, token, project["id"], "Slow approvals")
    lost = pain_point(client, token, project["id"], "Lost orders")
    occurs_at(client, token, org, project, slow, first)
    made = link(client, token, project["id"], "pain_point", lost["id"], "workflow", workflow["id"], "Occurs at", org["id"])
    assert made.status_code == 201, made.text
    need = requirement(client, token, project["id"])
    implemented = link(client, token, project["id"], "requirement", need, "workflow_step", second["id"], "Implements", org["id"])
    assert implemented.status_code == 201, implemented.text
    return org, project, token, base, workflow, (first, second), (slow, lost), need


def test_the_read_lists_what_the_workflow_and_its_steps_are_linked_to(client, admin_token):
    _, _, token, base, workflow, (first, second), (slow, lost), need = _fixture(client, admin_token, "WF Related Co")

    shown = _linked(client, token, base, workflow["id"])

    assert [(t["type"], t["count"]) for t in shown["types"]] == [("pain_point", 2), ("requirement", 1)]
    rows = {r["id"]: r for r in shown["records"]}
    assert rows[slow["id"]]["on_step"]["unique_code"] == first["unique_code"]
    assert rows[slow["id"]]["link_label"] == "Occurs at"
    assert rows[lost["id"]]["on_step"] is None
    assert rows[need]["on_step"]["unique_code"] == second["unique_code"] and rows[need]["link_label"] == "Implements"
    assert [r["id"] for r in _linked(client, token, base, workflow["id"], record_type="pain_point")["records"]] == sorted(
        [slow["id"], lost["id"]], key=lambda i: rows[i]["code"],
    )


def test_a_record_the_reader_may_not_open_is_left_out_without_a_count(client, admin_token):
    org, _, token, base, workflow, _, _, need = _fixture(client, admin_token, "WF Related Hidden Co")
    off = client.put(f"/api/v1/orgs/{org['id']}/modules/context_strategy", json={"enabled": False}, headers=auth_headers(token))
    assert off.status_code == 200, off.text

    shown = _linked(client, token, base, workflow["id"])

    assert [r["id"] for r in shown["records"]] == [need]
    assert [t["type"] for t in shown["types"]] == ["requirement"]


def test_an_organisation_workflow_has_no_linked_records(client, admin_token):
    org, _, token = setup(client, admin_token, "WF Related Org Co")
    shared = create_workflow(client, token, org_base(org["id"]), "Shared")
    assert client.get(
        f"{org_base(org['id'])}/workflows/{shared['id']}/linked-records", headers=auth_headers(token),
    ).status_code == 404


# --- The related-records panel -------------------------------------------------


def _related(client, token, base: str, workflow_id: str, **query) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}/related-records", params=query, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _address(client, token, base: str, workflow_id: str, record_type: str, record_id: str, step_id: str | None = None):
    return client.post(
        f"{base}/workflows/{workflow_id}/addresses",
        json={"record_type": record_type, "record_id": record_id, "step_id": step_id}, headers=auth_headers(token),
    )


def _replacement(client, token, base: str, source: dict) -> dict:
    resp = client.post(
        f"{base}/workflows/copy", json={"source_workflow_id": source["id"], "replaces": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_the_panel_defaults_to_the_replaced_workflow_and_marks_nothing_itself(client, admin_token):
    _, _, token, base, source, (first, second), (slow, lost), need = _fixture(client, admin_token, "WF Panel Co")
    replacement = _replacement(client, token, base, source)

    shown = _related(client, token, base, replacement["id"])

    assert shown["source"]["id"] == source["id"]
    assert [(t["type"], t["count"]) for t in shown["types"]] == [("pain_point", 2), ("requirement", 1)]
    rows = {r["id"]: r for r in shown["records"]}
    assert rows[slow["id"]]["on_step"]["unique_code"] == first["unique_code"] and rows[lost["id"]]["on_step"] is None
    assert rows[need]["on_step"]["unique_code"] == second["unique_code"] and rows[need]["link_label"] == "Implements"
    assert all(r["addressed_by"] == [] for r in shown["records"])
    only = _related(client, token, base, replacement["id"], record_type="pain_point")
    assert {r["id"] for r in only["records"]} == {slow["id"], lost["id"]} and len(only["types"]) == 2
    assert sorted(e.action for e in audit_events(replacement["id"])) == ["copied", "superseded"]


def test_the_panel_takes_any_workflow_the_person_can_open_as_its_source(client, admin_token):
    _, project, token, base, source, _, (slow, lost), _ = _fixture(client, admin_token, "WF Panel Source Co")
    plain = create_workflow(client, token, base, "Unrelated draft")
    assert _related(client, token, base, plain["id"]) == {"source": None, "types": [], "records": []}

    chosen = _related(client, token, base, plain["id"], source_workflow_id=source["id"])
    assert chosen["source"]["id"] == source["id"]
    assert {r["id"] for r in chosen["records"] if r["type"] == "pain_point"} == {slow["id"], lost["id"]}
    missing = _related(client, token, base, plain["id"], source_workflow_id=str(uuid.uuid4()))
    assert missing["source"]["locked"] is True and missing["records"] == []
    assert project


def test_a_link_is_made_only_by_a_request_and_then_shows_on_the_row(client, admin_token):
    _, _, token, base, source, (first, _), (slow, lost), need = _fixture(client, admin_token, "WF Address Co")
    replacement = _replacement(client, token, base, source)
    step = next(s for s in replacement["content"]["steps"] if s["name"] == first["name"])

    assert _address(client, token, base, replacement["id"], "pain_point", slow["id"], step["id"]).status_code == 204
    assert _address(client, token, base, replacement["id"], "pain_point", lost["id"]).status_code == 204
    rows = {r["id"]: r for r in _related(client, token, base, replacement["id"])["records"]}
    assert [(a["kind"], a["unique_code"]) for a in rows[slow["id"]]["addressed_by"]] == [("step", step["unique_code"])]
    assert [(a["kind"], a["unique_code"]) for a in rows[lost["id"]]["addressed_by"]] == [("workflow", replacement["unique_code"])]
    assert rows[need]["addressed_by"] == []
    # The source is untouched and its own list never claims to be addressed.
    assert all(r["addressed_by"] == [] for r in _linked(client, token, base, source["id"])["records"])

    assert _address(client, token, base, replacement["id"], "pain_point", slow["id"], step["id"]).status_code == 409
    assert _address(client, token, base, replacement["id"], "requirement", need).status_code == 400
    assert _address(client, token, base, replacement["id"], "pain_point", slow["id"], first["id"]).status_code == 400
    assert _address(client, token, base, replacement["id"], "pain_point", str(uuid.uuid4())).status_code == 404


def test_a_deleted_step_no_longer_addresses_anything(client, admin_token):
    _, _, token, base, source, (first, _), (slow, _), _ = _fixture(client, admin_token, "WF Address Gone Co")
    replacement = _replacement(client, token, base, source)
    step = next(s for s in replacement["content"]["steps"] if s["name"] == first["name"])
    assert _address(client, token, base, replacement["id"], "pain_point", slow["id"], step["id"]).status_code == 204
    removed = client.delete(f"{base}/steps/{step['id']}?delete_links=true", headers=auth_headers(token))
    assert removed.status_code == 204, removed.text

    rows = {r["id"]: r for r in _related(client, token, base, replacement["id"])["records"]}
    assert rows[slow["id"]]["addressed_by"] == []


def test_a_record_the_reader_may_not_open_is_left_out_of_the_panel_and_cannot_be_addressed(client, admin_token):
    org, _, token, base, source, _, (slow, _), need = _fixture(client, admin_token, "WF Panel Hidden Co")
    replacement = _replacement(client, token, base, source)
    off = client.put(f"/api/v1/orgs/{org['id']}/modules/context_strategy", json={"enabled": False}, headers=auth_headers(token))
    assert off.status_code == 200, off.text

    shown = _related(client, token, base, replacement["id"])
    assert [r["id"] for r in shown["records"]] == [need] and [t["type"] for t in shown["types"]] == ["requirement"]
    assert _address(client, token, base, replacement["id"], "pain_point", slow["id"]).status_code == 404


def test_a_source_in_another_project_is_listed_with_its_project_and_locked_for_those_who_cannot_open_it(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Panel Nested Co")
    enable_pain_points(client, token, org["id"])
    child = create_project(client, token, org["id"], "Panel Child", parent_project_id=parent["id"])
    above, first, _ = built_workflow(client, token, project_base(parent["id"]), "Above")
    point = pain_point(client, token, parent["id"], "Slow approvals")
    occurs_at(client, token, org, parent, point, first)
    below = create_workflow(client, token, project_base(child["id"]), "Below")

    shown = _related(client, token, project_base(child["id"]), below["id"], source_workflow_id=above["id"])
    assert [r["id"] for r in shown["records"]] == [point["id"]]
    assert shown["records"][0]["from_project_code"] == parent["code"]
    assert _address(client, token, project_base(child["id"]), below["id"], "pain_point", point["id"]).status_code == 204

    user_id, author = add_member(client, token, org["id"], child["id"], "wf.panel.child@example.com")
    grant_project_role(client, token, child["id"], user_id, "workflow_author")
    locked = _related(client, author, project_base(child["id"]), below["id"], source_workflow_id=above["id"])
    assert locked["source"]["locked"] is True and locked["records"] == [] and locked["types"] == []
    assert detail(client, token, project_base(child["id"]), below["id"])["id"] == below["id"]


def test_an_organisation_workflow_has_no_panel(client, admin_token):
    org, _, token = setup(client, admin_token, "WF Panel Org Co")
    shared = create_workflow(client, token, org_base(org["id"]), "Shared")
    assert client.get(
        f"{org_base(org['id'])}/workflows/{shared['id']}/related-records", headers=auth_headers(token),
    ).status_code == 404
