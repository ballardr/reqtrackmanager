"""
Module: modules.workflow_capture.tests.test_workflow_capture_related

The records linked to a workflow and its steps: what the linked-records read lists and leaves out, and that an
organisation workflow has none. Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    built_workflow,
    create_workflow,
    enable_pain_points,
    link,
    occurs_at,
    org_base,
    pain_point,
    project_base,
    requirement,
    setup,
)
from tests.conftest import auth_headers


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
