"""
Module: modules.workflow_capture.tests.test_workflow_capture_reports

The module's five reports: what each lists, the wording of what it states (only what was recorded),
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


# --- Workflow comparison -------------------------------------------------------


def _address(client, token, base: str, workflow_id: str, pain_point_id: str, step_id: str | None = None) -> None:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/addresses",
        json={"record_type": "pain_point", "record_id": pain_point_id, "step_id": step_id}, headers=auth_headers(token),
    )
    assert resp.status_code == 204, resp.text


def _replacement(client, token, base: str, source_id: str, **fields) -> dict:
    resp = client.post(
        f"{base}/workflows/copy", json={"source_workflow_id": source_id, "replaces": True, **fields}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _comparison(client, token, base: str, *names: str, expect: int = 200, **params):
    return _report(client, token, base, "workflow-comparison", expect, workflows=", ".join(names), **params)


def test_the_comparison_states_only_what_was_recorded(client, admin_token):
    _, _, token, base, current, (first, _), (slow, lost), _ = _fixture(client, admin_token, "Wf Compare Matrix")
    replacement = _replacement(client, token, base, current["id"])
    step = next(s for s in replacement["content"]["steps"] if s["name"] == first["name"])

    plain = _section(_comparison(client, token, base, current["unique_code"], replacement["unique_code"]), "pain_points")
    assert plain["columns"] == ["Pain point", "Title", current["unique_code"], replacement["unique_code"]]
    assert {row[1]: row[2:] for row in plain["rows"]} == {
        "Slow approvals": ["No addressing link recorded"] * 2, "Lost orders": ["No addressing link recorded"] * 2,
    }

    _address(client, token, base, replacement["id"], slow["id"], step["id"])
    _address(client, token, base, replacement["id"], lost["id"])
    report = _comparison(client, token, base, current["unique_code"], replacement["unique_code"])
    cells = {row[1]: row[2:] for row in _section(report, "pain_points")["rows"]}
    assert cells == {
        "Slow approvals": ["No addressing link recorded", step["unique_code"]],
        "Lost orders": ["No addressing link recorded", "Whole workflow"],
    }
    assert report["data"]["workflows"] == 2 and report["data"]["pain_points"] == 2
    assert any("does not say whether the pain point is solved" in note for note in report["notes"])


def test_the_comparison_lists_each_workflow_with_its_steps_and_failure_paths(client, admin_token):
    _, _, token, base, current, (first, second), _, _ = _fixture(client, admin_token, "Wf Compare Tables")
    replacement = _replacement(client, token, base, current["id"])
    report = _comparison(client, token, base, current["title"], replacement["unique_code"])

    names = [row[0] for row in _section(report, "workflows")["rows"]]
    assert names == [f"{current['unique_code']} Order goods", f"{replacement['unique_code']} Order goods (copy)"]
    steps = _section(report, "steps")["rows"]
    assert {row[0] for row in steps} == set(names) and len(steps) == 4
    failures = _section(report, "failure_paths")["rows"]
    assert len([row for row in failures if row[1].startswith(first["unique_code"])]) == 1
    assert {row[0] for row in failures} == set(names)


def test_a_version_is_read_from_its_kept_copy_and_a_missing_one_is_named(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Compare Versions")
    saved = client.post(f"{base}/workflows/{current['id']}/versions", json={"comment": "Before"}, headers=auth_headers(token))
    assert saved.status_code == 201, saved.text
    add_step(client, token, base, current["id"], "Added later")
    code = current["unique_code"]

    report = _comparison(client, token, base, f"{code}@1", code)
    rows = _section(report, "workflows")["rows"]
    assert [row[1] for row in rows] == ["Version 1", "Served"] and rows[0][0].endswith("(version 1)")
    assert [row[0] for row in _section(report, "steps")["rows"]].count(rows[0][0]) == 2
    assert _section(report, "pain_points")["columns"][-2:] == [f"{code}@1", code]

    missing = _comparison(client, token, base, f"{code}@9", code)
    assert any("has no version 9" in note for note in missing["notes"]) and missing["data"]["workflows"] == 0


def test_the_comparison_asks_for_two_workflows_and_limits_itself_to_four(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Compare Limits")
    code = current["unique_code"]
    nothing = _report(client, token, base, "workflow-comparison")
    assert nothing["data"] == {"workflows": 0, "pain_points": 0, "drawings": 0}
    assert any("Set the workflows parameter" in note for note in nothing["notes"])
    assert {s["key"] for s in nothing["sections"]} >= {"workflows", "lanes", "steps", "failure_paths", "pain_points"}

    one = _comparison(client, token, base, code)
    assert any("at least two" in note for note in one["notes"]) and one["data"]["workflows"] == 0
    twice = _comparison(client, token, base, code, code, "Nothing here")
    assert any("more than once" in note for note in twice["notes"]) and any("Nothing here" in note for note in twice["notes"])

    copies = [_replacement(client, token, base, current["id"], title=f"Copy {n}")["unique_code"] for n in range(4)]
    many = _comparison(client, token, base, code, *copies)
    assert many["data"]["workflows"] == 4 and any("At most 4" in note for note in many["notes"])


def test_the_comparison_draws_each_visible_view_and_honours_the_pictures_switch(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Compare Pictures")
    replacement = _replacement(client, token, base, current["id"])
    names = (current["unique_code"], replacement["unique_code"])

    report = _comparison(client, token, base, *names)
    drawings = [s for s in report["sections"] if s["key"].startswith("drawing_")]
    assert report["data"]["drawings"] == len(drawings) == 4 and all(not s["rows"] and not s["screen"] for s in drawings)
    assert _comparison(client, token, base, *names, drawings="false")["data"]["drawings"] == 0
    words = _comparison(client, token, base, *names, lane_labels="actor")
    assert words["data"]["workflows"] == 2
    _comparison(client, token, base, *names, expect=400, lane_labels="nonsense")


def test_the_comparison_renders_to_pdf(client, admin_token):
    _, _, token, base, current, _, _, _ = _fixture(client, admin_token, "Wf Compare Pdf")
    replacement = _replacement(client, token, base, current["id"])
    resp = client.get(
        f"{base}/reports/workflow-comparison",
        params={"format": "pdf", "workflows": f"{current['unique_code']}, {replacement['unique_code']}"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200 and resp.content.startswith(b"%PDF")
