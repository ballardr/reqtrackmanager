"""
Module: modules.workflow_capture.tests.test_workflow_capture_reports

The module's four reports: what each lists, the wording of what it states (only what was recorded),
and what it leaves out. Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    add_step,
    built_workflow,
    create_workflow,
    enable_pain_points,
    link,
    occurs_at,
    pain_point,
    project_base,
    requirement,
    setup,
)
from tests.conftest import auth_headers


def _report(client, token, base: str, slug: str, expect: int = 200, **params):
    resp = client.get(f"{base}/reports/{slug}", params={"format": "json", **params}, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json()


def _section(report: dict, key: str) -> dict:
    return next(s for s in report["sections"] if s["key"] == key)


def _fixture(client, admin_token, name: str):
    """A workflow whose first step has a Pain Point, whose whole has another and whose second step has a requirement:
    `(org, project, token, base, workflow, (first, second), (slow, lost), requirement id)`."""
    org, project, token = setup(client, admin_token, name)
    enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    current, first, second = built_workflow(client, token, base, "Order goods")
    slow = pain_point(client, token, project["id"], "Slow approvals")
    lost = pain_point(client, token, project["id"], "Lost orders")
    occurs_at(client, token, org, project, slow, first)
    made = link(client, token, project["id"], "pain_point", lost["id"], "workflow", current["id"], "Occurs at", org["id"])
    assert made.status_code == 201, made.text
    need = requirement(client, token, project["id"])
    done = link(client, token, project["id"], "requirement", need, "workflow_step", second["id"], "Implements", org["id"])
    assert done.status_code == 201, done.text
    return org, project, token, base, current, (first, second), (slow, lost), need


def test_steps_with_no_requirement_names_the_requirement_and_lists_the_gap(client, admin_token):
    _, _, token, base, _, (first, second), _, need = _fixture(client, admin_token, "Wf Report Requirements")
    report = _report(client, token, base, "steps-without-requirement", workflow="WFL-001")
    steps = {row[1].split(" ", 1)[0]: row for row in _section(report, "steps")["rows"]}
    assert steps[second["unique_code"]][3] == "1" and steps[second["unique_code"]][4].endswith("-001")
    assert steps[first["unique_code"]][3] == "0"
    gap = _section(report, "no_requirement")
    assert gap["gap"] is True
    assert [row[1].split(" ", 1)[0] for row in gap["rows"]] == [first["unique_code"]]
    assert {m["label"]: m for m in report["metrics"]}["Steps with no requirement linked"]["gap"] is True
    assert need


def test_steps_with_no_requirement_skips_events_and_other_workflows_when_asked(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Report Events")
    add_step(client, token, base, current["id"], "Begin", step_type="event")
    other = create_workflow(client, token, base, "Other work")
    only = _report(client, token, base, "steps-without-requirement", workflow=other["unique_code"])
    assert only["data"] == {"steps": 0, "without_requirement": 0}
    add_step(client, token, base, other["id"], "Elsewhere")
    every = _report(client, token, base, "steps-without-requirement")
    assert every["data"]["steps"] == 3
    assert all("Begin" not in row[1] for row in _section(every, "steps")["rows"])


def test_pain_points_by_step_lists_each_link_with_where_it_is(client, admin_token):
    _, _, token, base, current, (first, _), _, _ = _fixture(client, admin_token, "Wf Report Pain")
    report = _report(client, token, base, "pain-points-by-step", workflow=current["unique_code"])
    rows = _section(report, "pain_points")["rows"]
    assert len(rows) == 2
    by_title = {row[1]: row for row in rows}
    assert by_title["Lost orders"][3] == "Whole workflow"
    assert by_title["Slow approvals"][3].startswith(first["unique_code"])
    assert report["data"] == {"links": 2, "pain_points": 2, "steps": 1}
    assert rows[0][0] < rows[1][0]


def test_unlinked_steps_counts_a_step_with_any_link_as_linked(client, admin_token):
    _, _, token, base, current, (first, second), _, _ = _fixture(client, admin_token, "Wf Report Unlinked")
    third = add_step(client, token, base, current["id"], "Archive the order")
    report = _report(client, token, base, "workflows-with-unlinked-steps", workflow=current["unique_code"])
    gap = _section(report, "unlinked_steps")
    assert [row[1].split(" ", 1)[0] for row in gap["rows"]] == [third["unique_code"]]
    assert gap["gap"] is True
    row = _section(report, "workflows")["rows"][0]
    assert row[2:] == ["3", "1"]
    assert first["unique_code"] not in str(gap["rows"]) and second["unique_code"] not in str(gap["rows"])


def test_default_failure_lists_the_activities_that_rely_on_it(client, admin_token):
    _, _, token, base, current, (first, second), _, _ = _fixture(client, admin_token, "Wf Report Failure")
    report = _report(client, token, base, "workflows-relying-on-default-failure", workflow=current["unique_code"])
    relying = _section(report, "relying")["rows"]
    assert [row[1].split(" ", 1)[0] for row in relying] == [second["unique_code"]]
    row = _section(report, "workflows")["rows"][0]
    assert row[2] == "Tell the requester." and row[4:] == ["1", "1", "0"]
    assert report["data"]["neither"] == 0


def test_a_workflow_with_no_default_and_no_failure_path_is_counted_apart(client, admin_token):
    _, project, token, _, _, _, _, _ = _fixture(client, admin_token, "Wf Report Neither")
    base = project_base(project["id"])
    bare = create_workflow(client, token, base, "Bare")
    add_step(client, token, base, bare["id"], "Do it")
    report = _report(client, token, base, "workflows-relying-on-default-failure", workflow=bare["unique_code"])
    assert report["data"] == {"workflows": 1, "relying": 0, "neither": 1}
    assert {m["label"]: m for m in report["metrics"]}["Activities with no failure handling"]["gap"] is True


def test_archived_workflows_are_left_out_unless_asked_for(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Report Archived")
    bare = create_workflow(client, token, base, "Retired work")
    resp = client.post(
        f"{base}/workflows/{bare['id']}/transition", json={"to": "archived", "row_version": bare["row_version"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    before = _report(client, token, base, "workflows-with-unlinked-steps")
    assert all("Retired work" not in row[0] for row in _section(before, "workflows")["rows"])
    after = _report(client, token, base, "workflows-with-unlinked-steps", include_archived="true")
    assert any("Retired work" in row[0] for row in _section(after, "workflows")["rows"])
    assert current["title"]


def test_a_report_of_a_project_with_the_module_off_is_not_offered(client, admin_token):
    org, project, token = setup(client, admin_token, "Wf Report Off")
    base = project_base(project["id"])
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/modules/workflow_capture", json={"enabled": False}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    off = client.get(f"{base}/reports/steps-without-requirement", params={"format": "json"}, headers=auth_headers(token))
    assert off.status_code == 404
