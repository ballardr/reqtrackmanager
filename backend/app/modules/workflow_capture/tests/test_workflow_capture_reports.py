"""
Module: modules.workflow_capture.tests.test_workflow_capture_reports

The module's five reports: what each lists, the wording of what it states (only what was recorded), the pain-point matrix
of a current workflow against its proposals, the drawings it carries, and what it leaves out. Each test has its own
organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_step,
    built_workflow,
    create_workflow,
    detail,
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


def _derive(client, token, base: str, source_id: str) -> dict:
    resp = client.post(f"{base}/workflows/derive", json={"source_workflow_id": source_id}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _address(client, token, base: str, workflow_id: str, pain_point_id: str, step_id: str | None = None) -> None:
    resp = client.post(
        f"{base}/workflows/{workflow_id}/addresses",
        json={"record_type": "pain_point", "record_id": pain_point_id, "step_id": step_id}, headers=auth_headers(token),
    )
    assert resp.status_code == 204, resp.text


def _fixture(client, admin_token, name: str):
    """A current workflow whose first step has a Pain Point, whose whole has another and whose second step has a
    requirement, with one proposal derived from it: `(org, project, token, base, current, (first, second), proposal,
    (slow, lost), requirement id)`."""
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
    done = link(client, token, project["id"], "requirement", need, "workflow_step", second["id"], "Implements", org["id"])
    assert done.status_code == 201, done.text
    proposal = _derive(client, token, base, current["id"])
    return org, project, token, base, current, (first, second), proposal, (slow, lost), need


def test_the_matrix_shows_a_score_only_for_a_scored_pain_point(client, admin_token):
    _, project, token, base, current, _, _, (slow, lost), _ = _fixture(client, admin_token, "Wf Report Score")
    plain = _section(_report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"]), "pain_points")
    assert "Score" not in plain["columns"]

    scheme = client.get(f"/api/v1/projects/{project['id']}/scoring-schemes/pain_point", headers=auth_headers(token)).json()
    levels = {a["key"]: a["levels"][-1]["id"] for a in scheme["axes"] if a["key"] in {"severity", "frequency", "confidence"}}
    put = client.put(
        f"/api/v1/projects/{project['id']}/modules/context_strategy/pain-points/{slow['id']}/scores",
        json={"scores": [{"target_id": None, "levels": levels}]}, headers=auth_headers(token),
    )
    assert put.status_code == 200, put.text

    matrix = _section(_report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"]), "pain_points")
    assert matrix["columns"][2] == "Score"
    by_title = {row[1]: row for row in matrix["rows"]}
    assert "(" in by_title["Slow approvals"][2]
    assert by_title["Lost orders"][2] == ""


def test_current_vs_proposed_states_only_what_was_recorded(client, admin_token):
    _, _, token, base, current, (first, _), proposal, (slow, lost), _ = _fixture(client, admin_token, "Wf Report Matrix")
    report = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"])
    matrix = _section(report, "pain_points")
    assert matrix["columns"][:3] == ["Pain point", "Title", "Linked to the current workflow at"]
    assert matrix["columns"][3] == proposal["unique_code"]
    by_title = {row[1]: row for row in matrix["rows"]}
    assert by_title["Slow approvals"][2].startswith(first["unique_code"])
    assert by_title["Lost orders"][2] == "Whole workflow"
    assert {row[3] for row in matrix["rows"]} == {"No addressing link recorded"}

    step = detail(client, token, base, proposal["id"])["diagrams"][0]["steps"][0]
    _address(client, token, base, proposal["id"], slow["id"], step["id"])
    _address(client, token, base, proposal["id"], lost["id"])
    matrix = _section(_report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"]), "pain_points")
    by_title = {row[1]: row for row in matrix["rows"]}
    assert by_title["Slow approvals"][3] == step["unique_code"]
    assert by_title["Lost orders"][3] == "Whole workflow"
    text = " ".join(" ".join(row) for row in matrix["rows"]).lower()
    assert "solved" not in text and "unaddressed" not in text


def test_current_vs_proposed_lists_both_workflows_with_their_steps_and_failure_paths(client, admin_token):
    _, _, token, base, current, (first, second), proposal, _, _ = _fixture(client, admin_token, "Wf Report Tables")
    report = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["title"])
    workflows = _section(report, "workflows")["rows"]
    assert [row[1] for row in workflows] == ["Current", "Proposed"]
    assert workflows[0][0].startswith(current["unique_code"])
    steps = _section(report, "steps")["rows"]
    assert {row[2].split(" ", 1)[0] for row in steps} >= {first["unique_code"], second["unique_code"]}
    assert len([row for row in steps if row[0].startswith(proposal["unique_code"])]) == 2
    failures = _section(report, "failure_paths")["rows"]
    assert any(row[2].startswith(first["unique_code"]) and row[3].startswith(second["unique_code"]) for row in failures)
    assert any(row[2] == "Any failure not handled otherwise" for row in failures)
    assert report["data"] == {"proposals": 1, "pain_points": 2, "drawings": 0}


def test_current_vs_proposed_narrows_the_proposals_and_asks_for_a_workflow(client, admin_token):
    _, _, token, base, current, _, proposal, _, _ = _fixture(client, admin_token, "Wf Report Narrow")
    second = _derive(client, token, base, current["id"])
    both = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"])
    assert both["data"]["proposals"] == 2
    one = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"], proposals=second["unique_code"])
    assert one["data"]["proposals"] == 1
    assert _section(one, "pain_points")["columns"][3:] == [second["unique_code"]]
    none = _report(client, token, base, "current-vs-proposed-workflow")
    assert all(not sec["rows"] for sec in none["sections"]) and any("Set the workflow parameter" in n for n in none["notes"])
    missing = _report(client, token, base, "current-vs-proposed-workflow", workflow="No such workflow")
    assert all(not sec["rows"] for sec in missing["sections"]) and any("was found" in n for n in missing["notes"])


def test_current_vs_proposed_draws_a_bpmn_diagram_and_a_blueprint_and_can_leave_the_pictures_out(client, admin_token):
    _, _, token, base, current, _, _, _, _ = _fixture(client, admin_token, "Wf Report Drawings")
    bpmn = add_diagram(client, token, base, current["id"], "Drawn", kind="bpmn")
    add_step(client, token, base, current["id"], bpmn["id"], "Begin", step_type="start_event")
    blueprint = add_diagram(client, token, base, current["id"], "Journey", kind="service_blueprint")
    assert blueprint["kind"] == "service_blueprint"
    report = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"])
    pictures = [s for s in report["sections"] if s["key"].startswith("drawing_")]
    assert len(pictures) == 2 and report["data"]["drawings"] == 2
    assert all(current["unique_code"] in s["title"] for s in pictures)
    off = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"], drawings="false")
    assert off["data"]["drawings"] == 0


def test_current_vs_proposed_renders_to_pdf_with_its_pictures(client, admin_token):
    _, _, token, base, current, _, _, _, _ = _fixture(client, admin_token, "Wf Report Pdf")
    bpmn = add_diagram(client, token, base, current["id"], "Drawn", kind="bpmn")
    add_step(client, token, base, current["id"], bpmn["id"], "Begin", step_type="start_event")
    resp = client.get(
        f"{base}/reports/current-vs-proposed-workflow", params={"format": "pdf", "workflow": current["unique_code"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"%PDF")


def test_a_lane_label_override_is_checked_and_applied(client, admin_token):
    _, _, token, base, current, _, _, _, _ = _fixture(client, admin_token, "Wf Report Lanes")
    outline = current["id"]
    diagram = detail(client, token, base, outline)["diagrams"][0]
    resp = client.post(
        f"{base}/workflows/{outline}/diagrams/{diagram['id']}/lanes", json={"name": "Clerk"}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    report = _report(client, token, base, "current-vs-proposed-workflow", workflow=current["unique_code"], lane_labels="actor")
    assert any(row[3] == "Clerk" for row in _section(report, "lanes")["rows"])
    _report(client, token, base, "current-vs-proposed-workflow", expect=400, workflow=current["unique_code"], lane_labels="nonsense")


def test_steps_with_no_requirement_names_the_requirement_and_lists_the_gap(client, admin_token):
    _, _, token, base, _, (first, second), _, _, need = _fixture(client, admin_token, "Wf Report Requirements")
    report = _report(client, token, base, "steps-without-requirement", workflow="WFL-001")
    steps = {row[1].split(" ", 1)[0]: row for row in _section(report, "steps")["rows"]}
    assert steps[second["unique_code"]][4] == "1" and steps[second["unique_code"]][5].endswith("-001")
    assert steps[first["unique_code"]][4] == "0"
    gap = _section(report, "no_requirement")
    assert gap["gap"] is True
    assert [row[1].split(" ", 1)[0] for row in gap["rows"]] == [first["unique_code"]]
    assert {m["label"]: m for m in report["metrics"]}["Steps with no requirement linked"]["gap"] is True
    assert need


def test_steps_with_no_requirement_skips_events_and_other_workflows_when_asked(client, admin_token):
    _, _, token, base, current, _, _, _, _ = _fixture(client, admin_token, "Wf Report Events")
    diagram = detail(client, token, base, current["id"])["diagrams"][0]
    add_step(client, token, base, current["id"], diagram["id"], "Begin", step_type="start_event")
    other = create_workflow(client, token, base, "Other work")
    only = _report(client, token, base, "steps-without-requirement", workflow=other["unique_code"])
    assert only["data"] == {"steps": 0, "without_requirement": 0}
    every = _report(client, token, base, "steps-without-requirement")
    assert every["data"]["steps"] == 4
    assert all("Begin" not in row[1] for row in _section(every, "steps")["rows"])


def test_pain_points_by_step_lists_each_link_with_where_it_is(client, admin_token):
    _, _, token, base, current, (first, _), _, _, _ = _fixture(client, admin_token, "Wf Report Pain")
    report = _report(client, token, base, "pain-points-by-step", workflow=current["unique_code"])
    rows = _section(report, "pain_points")["rows"]
    assert len(rows) == 2
    by_title = {row[1]: row for row in rows}
    assert by_title["Lost orders"][3] == "Whole workflow" and by_title["Lost orders"][4] == ""
    assert by_title["Slow approvals"][3].startswith(first["unique_code"]) and by_title["Slow approvals"][4] == "Outline"
    assert report["data"] == {"links": 2, "pain_points": 2, "steps": 1}
    assert rows[0][0] < rows[1][0]


def test_unlinked_steps_counts_a_step_with_any_link_as_linked(client, admin_token):
    _, _, token, base, current, (first, second), _, _, _ = _fixture(client, admin_token, "Wf Report Unlinked")
    diagram = detail(client, token, base, current["id"])["diagrams"][0]
    third = add_step(client, token, base, current["id"], diagram["id"], "Archive the order")
    report = _report(client, token, base, "workflows-with-unlinked-steps", workflow=current["unique_code"])
    gap = _section(report, "unlinked_steps")
    assert [row[1].split(" ", 1)[0] for row in gap["rows"]] == [third["unique_code"]]
    assert gap["gap"] is True
    row = _section(report, "workflows")["rows"][0]
    assert row[2:] == ["3", "1"]
    assert first["unique_code"] not in str(gap["rows"]) and second["unique_code"] not in str(gap["rows"])


def test_default_failure_lists_the_activities_that_rely_on_it(client, admin_token):
    _, _, token, base, current, (first, second), _, _, _ = _fixture(client, admin_token, "Wf Report Failure")
    report = _report(client, token, base, "workflows-relying-on-default-failure", workflow=current["unique_code"])
    relying = _section(report, "relying")["rows"]
    assert [row[1].split(" ", 1)[0] for row in relying] == [second["unique_code"]]
    row = _section(report, "workflows")["rows"][0]
    assert row[2] == "Tell the requester." and row[4:] == ["1", "1", "0"]
    assert report["data"]["neither"] == 0


def test_a_workflow_with_no_default_and_no_failure_path_is_counted_apart(client, admin_token):
    _, project, token, _, _, _, _, _, _ = _fixture(client, admin_token, "Wf Report Neither")
    base = project_base(project["id"])
    bare = create_workflow(client, token, base, "Bare")
    diagram = add_diagram(client, token, base, bare["id"])
    add_step(client, token, base, bare["id"], diagram["id"], "Do it")
    report = _report(client, token, base, "workflows-relying-on-default-failure", workflow=bare["unique_code"])
    assert report["data"] == {"workflows": 1, "relying": 0, "neither": 1}
    assert {m["label"]: m for m in report["metrics"]}["Activities with no failure handling"]["gap"] is True


def test_archived_workflows_are_left_out_unless_asked_for(client, admin_token):
    _, _, token, base, current, _, _, _, _ = _fixture(client, admin_token, "Wf Report Archived")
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
