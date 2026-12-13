"""
Module: modules.workflow_capture.tests.test_workflow_capture_tables

The workflow and step record tables: each list exports as the CSV it imports, for a project and for the organisation; an
import goes through the same rules as the API; a file never changes a workflow's status or moves a step; and the right
to import follows the authoring role. Each test builds its own organisation.
"""

from __future__ import annotations

import csv
import io

from app.modules.workflow_capture.tests._helpers import (
    add_member,
    add_step,
    approve,
    built_workflow,
    create_workflow,
    detail,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_project


def _tier(scope: str, scope_id: str, record_type: str) -> str:
    return f"/api/v1/{scope}/{scope_id}/records/{record_type}"


def _rows(client, token, tier: str, **params) -> list[dict]:
    resp = client.get(f"{tier}/export", params=params, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


def _import(client, token, tier: str, rows: list[dict], *, apply: bool = True):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return client.post(
        f"{tier}/import", params={"dry_run": "false" if apply else "true"},
        files={"file": ("records.csv", out.getvalue().encode("utf-8"), "text/csv")}, headers=auth_headers(token),
    )


def test_workflows_export_and_a_file_creates_and_updates_but_never_changes_status(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Table Co")
    base = project_base(project["id"])
    current = create_workflow(client, token, base, "Today", purpose="Buy things")
    company = create_workflow(client, token, org_base(org["id"]), "Company standard")
    proposal = create_workflow(
        client, token, base, "Tomorrow", perspective="proposed", derived_from_workflow_id=company["id"],
    )
    tier = _tier("projects", project["id"], "workflow")
    rows = {r["code"]: r for r in _rows(client, token, tier)}
    assert rows[current["unique_code"]]["status"] == "Draft"
    assert rows[proposal["unique_code"]]["perspective"] == "Proposed"
    # A source owned by the organisation is written qualified by the organisation's code.
    source = rows[proposal["unique_code"]]["derived_from"]
    assert source.endswith(company["unique_code"]) and source != company["unique_code"]
    assert [r["code"] for r in _rows(client, token, tier, perspective="proposed")] == [proposal["unique_code"]]

    edited = [
        {**rows[current["unique_code"]], "purpose": "Buy goods", "status": "Active"},
        rows[proposal["unique_code"]],
        {**rows[current["unique_code"]], "code": "", "title": "Imported", "derived_from": current["unique_code"]},
    ]
    resp = _import(client, token, tier, edited)
    assert resp.status_code == 200, resp.text
    shown = detail(client, token, base, current["id"])
    assert shown["purpose"] == "Buy goods" and shown["status"] == "draft"
    created = next(w for w in client.get(f"{base}/workflows", headers=auth_headers(token)).json() if w["title"] == "Imported")
    assert created["derived_from"]["id"] == current["id"] and created["status"] == "draft"


def test_steps_are_created_in_the_named_workflow_and_cannot_change_workflow(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Step Table Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    bare = create_workflow(client, token, base, "No steps yet")
    tier = _tier("projects", project["id"], "workflow_step")
    rows = _rows(client, token, tier)
    assert [(r["code"], r["workflow"], r["parent"], r["position"]) for r in rows] == [
        ("STP-001", "WFL-001", "", "1"), ("STP-002", "WFL-001", "", "2"),
    ]
    template = rows[0]
    resp = _import(client, token, tier, [
        {**template, "name": "Raise the purchase order"},
        {**template, "code": "", "name": "Receive goods", "position": "", "step_type": "Manual task"},
        {**template, "code": "", "name": "Start here", "workflow": bare["unique_code"], "position": ""},
    ])
    assert resp.status_code == 200, resp.text
    outline = detail(client, token, base, workflow["id"])["content"]
    assert [s["name"] for s in outline["steps"]] == ["Raise the purchase order", "Approve the order", "Receive goods"]
    assert outline["steps"][2]["step_type"] == "manual_task"
    made = detail(client, token, base, bare["id"])["content"]
    assert [s["name"] for s in made["steps"]] == ["Start here"]

    # A parent step named by its code nests the step.
    nested = _import(client, token, tier, [
        {**template, "code": "", "name": "Sub step", "position": "", "parent": first["unique_code"]},
    ])
    assert nested.status_code == 200, nested.text
    shown = {s["name"]: s for s in detail(client, token, base, workflow["id"])["content"]["steps"]}
    assert shown["Sub step"]["parent_step_id"] == first["id"]

    moved = _import(client, token, tier, [{**rows[0], "workflow": bare["unique_code"]}])
    assert "cannot be moved" in moved.text
    assert detail(client, token, base, workflow["id"])["step_count"] == 4


def test_a_step_file_carries_the_outline_number_and_an_import_ignores_it(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Step Number Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    child = add_step(client, token, base, workflow["id"], "Sub step", parent_step_id=first["id"])
    tier = _tier("projects", project["id"], "workflow_step")
    rows = _rows(client, token, tier)
    assert list(rows[0])[:2] == ["code", "step_number"]
    assert {r["code"]: r["step_number"] for r in rows} == {
        first["unique_code"]: "1", child["unique_code"]: "1.1", second["unique_code"]: "2",
    }
    lying = [{**r, "step_number": "9.9"} for r in rows]
    resp = _import(client, token, tier, lying)
    assert resp.status_code == 200, resp.text
    assert {r["code"]: r["step_number"] for r in _rows(client, token, tier)} == {r["code"]: r["step_number"] for r in rows}


def test_the_organisations_own_workflows_and_steps_export_and_import(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Table Co")
    shared = org_base(org["id"])
    workflow, first, _ = built_workflow(client, token, shared, "Company onboarding")
    for record_type, column, code in (("workflow", "title", workflow), ("workflow_step", "name", first)):
        tier = _tier("orgs", org["id"], record_type)
        rows = _rows(client, token, tier)
        row = next(r for r in rows if r["code"].endswith(code["unique_code"]))
        resp = _import(client, token, tier, [{**row, column: f"Renamed {record_type}"}])
        assert resp.status_code == 200, resp.text
        assert any(r[column] == f"Renamed {record_type}" for r in _rows(client, token, tier))


def test_importing_needs_the_authoring_role(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Table Rights Co")
    create_workflow(client, token, project_base(project["id"]))
    _, member = add_member(client, token, org["id"], project["id"], "wf.table@example.com")
    tier = _tier("projects", project["id"], "workflow")
    rows = _rows(client, member, tier)
    resp = _import(client, member, tier, [{**rows[0], "title": "No"}])
    assert resp.status_code == 403, resp.text


def test_a_source_that_does_not_exist_and_one_that_may_not_be_used_give_the_same_row_error(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Table Oracle Co")
    other = create_project(client, token, org["id"], "WF Table Oracle Other")
    create_workflow(client, token, project_base(other["id"]), "Theirs")
    create_workflow(client, token, project_base(project["id"]), "Mine")
    tier = _tier("projects", project["id"], "workflow")
    row = _rows(client, token, tier)[0]
    messages = []
    for code in (f"{other['code']}-WFL-001", f"{other['code']}-WFL-999"):
        resp = _import(client, token, tier, [{**row, "derived_from": code}], apply=False)
        assert resp.status_code == 200, resp.text
        messages.append(next(r["message"] for r in resp.json()["rows"] if r["action"] == "error"))
    assert messages[0] == messages[1]


def test_a_step_file_carries_calls_and_never_names_another_projects_workflow(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Call Table Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    relative = create_project(client, token, org["id"], "WF Call Table Child", parent_project_id=project["id"])
    child_base = project_base(relative["id"])
    in_child = approve(client, token, child_base, built_workflow(client, token, child_base, "In the child")[0]["id"])
    callee = approve(client, token, base, built_workflow(client, token, base, "Local check")[0]["id"])
    caller = create_workflow(client, token, base, "Caller")
    local = add_step(client, token, base, caller["id"], "Local", called_workflow_id=callee["id"])
    far = add_step(client, token, base, caller["id"], "Far", called_workflow_id=in_child["id"])
    tier = _tier("projects", project["id"], "workflow_step")
    rows = {r["code"]: r for r in _rows(client, token, tier)}
    assert rows[local["unique_code"]]["calls"] == callee["unique_code"]
    assert rows[far["unique_code"]]["calls"] == "A workflow in another project"

    edited = [
        {**rows[local["unique_code"]], "calls": ""},
        {**rows[far["unique_code"]], "name": "Still far"},
        {**rows[local["unique_code"]], "code": "", "name": "Added", "calls": rows[local["unique_code"]]["calls"]},
    ]
    resp = _import(client, token, tier, edited)
    assert resp.status_code == 200, resp.text
    steps = {s["name"]: s for s in client.get(f"{base}/steps", headers=headers).json()}
    full = {name: client.get(f"{base}/steps/{s['id']}", headers=headers).json() for name, s in steps.items()}
    assert full["Local"]["call"] is None
    assert full["Still far"]["call"]["workflow_id"] == in_child["id"]
    assert full["Added"]["call"]["workflow_id"] == callee["id"]

    refused = _import(client, token, tier, [{**rows[local["unique_code"]], "calls": "WFL-999"}])
    assert refused.status_code == 200, refused.text
    assert "cannot be called" in refused.text
