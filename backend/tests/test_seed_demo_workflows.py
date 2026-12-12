"""Tests that the demonstration seed's workflows show the module at work.

The seed function runs against the real API: the current workflow has its written outline with a described step and a
labelled failure connection, a pool of two lanes, three stages and a step with child steps; the
proposed one names it as its source and calls an organisation workflow, and the current one has an organisation copy; the
linked step shows both of its links; the project guards changes made during a review; and the flow check passes for the
active workflow and not for the proposal; the Current vs proposed report shows the Pain Point's score and which proposal
records addressing it.
"""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers, create_org_admin_in, create_org_user, login
from tests.seed_routing import route_seed_httpx

# `tests.seed_routing` puts `scripts/` on the import path, so it is imported first.
import seed_demo_data  # isort: skip


@pytest.fixture
def seeded(client, admin_token, monkeypatch):
    """A project seeded with the demonstration's workflows, with the Pain Point and requirement they link to."""
    route_seed_httpx(client, monkeypatch, seed_demo_data)
    org, token = create_org_admin_in(client, admin_token, "Workflow Seed Org")
    headers = auth_headers(token)
    seed_demo_data.enable_module(headers, org["id"], "context_strategy")
    project = seed_demo_data.create_project(headers, org["id"], "Inspection drone", "")
    component = seed_demo_data.create_component(headers, project["id"], "Airframe", "AF")
    category = seed_demo_data.create_category(headers, project["id"], component["id"], "Function", "FN")
    requirement = seed_demo_data.create_requirement(
        headers, project["id"], name="Transfer pictures in flight", reasoning="A late report delays a repair.",
        component_id=component["id"], category_id=category["id"],
    )
    context = f"/api/v1/projects/{project['id']}/modules/context_strategy"
    types = client.get(f"{context}/pain-point-types", headers=headers)
    assert types.status_code == 200, types.text
    pain_point = client.post(
        f"{context}/pain-points", json={"title": "Reports arrive late", "pain_point_type_id": types.json()[0]["id"]},
        headers=headers,
    )
    assert pain_point.status_code == 201, pain_point.text
    # The demonstration scores this Pain Point before it seeds the workflows, so the report's matrix has a Score column.
    scheme = client.get(f"/api/v1/projects/{project['id']}/scoring-schemes/pain_point", headers=headers)
    assert scheme.status_code == 200, scheme.text
    levels = {a["key"]: a["levels"][-1]["id"] for a in scheme.json()["axes"] if a["key"] in {"severity", "frequency", "confidence"}}
    scored = client.put(
        f"{context}/pain-points/{pain_point.json()['id']}/scores",
        json={"scores": [{"target_id": None, "levels": levels}]}, headers=headers,
    )
    assert scored.status_code == 200, scored.text
    # The records the lanes name: the demonstration creates them before its workflows.
    for module in ("stakeholders", "architecture"):
        seed_demo_data.enable_module(headers, org["id"], module)

    def post(url: str, body: dict) -> dict:
        response = client.post(url, json=body, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    own = f"/api/v1/projects/{project['id']}/modules"
    post(f"/api/v1/orgs/{org['id']}/modules/stakeholders/personas", {"name": "Safety manager"})
    post(f"{own}/stakeholders/personas", {"name": "Drone operator"})
    post(f"{own}/stakeholders/stakeholder-groups", {"name": "Analysts"})
    element_types = client.get(f"{own}/architecture/element-types", headers=headers)
    assert element_types.status_code == 200, element_types.text
    post(f"{own}/architecture/elements", {"name": "Picture store", "element_type_id": element_types.json()[0]["id"]})
    # The colleague who writes and approves beside the project manager: a member of the project, as the demonstration's engineer.
    colleague_id = create_org_user(client, token, org["id"], "colleague@example.com")
    seed_demo_data.assign_project_role(headers, project["id"], colleague_id, "stakeholder")
    colleague_headers = auth_headers(login(client, "colleague@example.com", "Password123!"))
    counts = seed_demo_data.seed_workflows(
        headers, org["id"], project["id"], pain_point.json()["id"], requirement["id"],
        colleague_headers=colleague_headers, colleague_user_id=colleague_id,
    )
    base = f"/api/v1/projects/{project['id']}/modules/workflow_capture"
    return {
        "client": client, "headers": headers, "base": base, "counts": counts, "project_id": project["id"],
        "colleague_id": colleague_id,
    }


def _get(seeded, path: str):
    response = seeded["client"].get(path, headers=seeded["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_current_workflow_has_one_step_set_with_a_pool_stages_and_child_steps(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")
    proposed = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine with automatic upload']['id']}")

    content = current["content"]
    assert [(lane["kind"], lane["name"]) for lane in content["lanes"]] == [
        ("pool", "Inspection team"), ("lane", "Pilot"), ("lane", "Analyst"),
    ]
    assert [stage["name"] for stage in content["stages"]] == ["Book", "Inspect", "Report"]
    areas = {area["id"]: area["name"] for area in content["areas"]}
    assert list(areas.values()) == [
        "Physical evidence", "Customer actions", "Frontstage actions", "Backstage actions", "Support processes",
    ]
    assert {lane["name"]: areas[lane["area_id"]] for lane in content["lanes"] if lane["area_id"]} == {
        "Pilot": "Customer actions", "Analyst": "Backstage actions",
    }
    by_name = {step["name"]: step for step in content["steps"]}
    assert [step["name"] for step in content["steps"] if step["description"]] == ["Transfer the pictures from the memory card"]
    # A step with no lane of its own continues the previous step's.
    planning = by_name["Plan the flight and check the weather"]
    assert (planning["lane_id"], planning["lane_name"]) == (None, "Pilot")
    assert by_name["Report sent"]["lane_name"] == "Analyst"
    review = by_name["Review the pictures"]
    assert review["has_children"] is True
    assert {s["name"] for s in content["steps"] if s["parent_step_id"] == review["id"]} == {
        "Check each blade", "Mark the damage",
    }
    assert [(f["flow_kind"], f["label"]) for f in content["flows"] if f["label"]] == [("failure", "Pictures unusable")]
    assert proposed["derived_from"]["id"] == current["id"]
    assert seeded["counts"] == {"workflows": 4, "organization_workflows": 2, "steps": 18 + current["step_count"]}


def test_a_second_proposal_made_with_derive_has_one_link_to_the_pain_point_it_addresses(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = workflows["Inspect a wind turbine"]
    derived = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine with a second aircraft']['id']}")

    assert (derived["perspective"], derived["status"], derived["derived_from"]["id"]) == ("proposed", "draft", current["id"])
    assert derived["step_count"] == current["step_count"]
    linked = _get(seeded, f"{seeded['base']}/workflows/{derived['id']}/linked-records?record_type=pain_point")
    assert [(r["type"], r["title"], r["link_label"]) for r in linked["records"]] == [
        ("pain_point", "Reports arrive late", "Is addressed by"),
    ]
    source = _get(seeded, f"{seeded['base']}/workflows/{current['id']}")
    assert {p["id"] for p in source["proposals"]} >= {derived["id"]}


def test_the_proposal_calls_an_organisation_workflow_and_the_current_workflow_is_published(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    proposed = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine with automatic upload']['id']}")
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")

    calls = [step["call"] for step in proposed["content"]["steps"] if step["call"]]
    assert len(calls) == 1 and calls[0]["organization_id"] is not None and calls[0]["locked"] is False
    assert [copy["locked"] for copy in current["published_copies"]] == [False]


def test_a_child_step_is_marked_by_a_tag_and_the_pain_point_is_linked_to_a_step(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")
    by_name = {step["name"]: step for step in current["content"]["steps"]}
    project_id = seeded["base"].split("/")[4]
    tags = _get(
        seeded, f"/api/v1/projects/{project_id}/artefacts/workflow_step/{by_name['Mark the damage']['id']}/tags",
    )
    assert [t["name"] for t in tags["tags"]] == ["Moment of truth"]
    linked = _get(seeded, f"{seeded['base']}/workflows/{current['id']}/linked-records?record_type=pain_point")
    assert [r["title"] for r in linked["records"]] == ["Reports arrive late"]


def test_the_lanes_name_their_actors(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")

    assert current["lane_label"] == "name_and_actor"
    named = {lane["name"]: lane["actor"]["type"] for lane in current["content"]["lanes"] if lane["actor"]}
    assert named == {"Pilot": "persona", "Analyst": "stakeholder_group"}


def test_the_project_guards_changes_made_during_a_review(seeded):
    settings = _get(seeded, f"{seeded['base']}/review-settings")
    assert (settings["review_guard"], settings["source"]) == (True, "project")


def test_the_flow_check_passes_for_the_active_workflow_and_not_for_the_proposal(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}

    def errors(title: str) -> set[str]:
        found = _get(seeded, f"{seeded['base']}/workflows/{workflows[title]['id']}/check")
        return {p["code"] for p in found["problems"] if p["severity"] == "error"}

    assert errors("Inspect a wind turbine") == set()
    assert errors("Inspect a wind turbine with automatic upload") == {"no_failure_path"}


def test_the_current_vs_proposed_report_shows_the_score_and_where_a_proposal_addresses_the_pain_point(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = workflows["Inspect a wind turbine"]
    report = seeded["client"].get(
        f"{seeded['base']}/reports/current-vs-proposed-workflow",
        params={"format": "json", "workflow": current["unique_code"]}, headers=seeded["headers"],
    )
    assert report.status_code == 200, report.text
    matrix = next(s for s in report.json()["sections"] if s["key"] == "pain_points")
    assert matrix["columns"][:4] == ["Pain point", "Title", "Score", "Linked to the current workflow at"]
    row = next(r for r in matrix["rows"] if r[1] == "Reports arrive late")
    assert "(" in row[2]
    # The second proposal, made with Derive, records addressing the Pain Point; the other states nothing.
    cells = row[4:]
    assert sum(cell != "No addressing link recorded" for cell in cells) == 1


def _versions(seeded, workflow_id: str) -> list[dict]:
    return _get(seeded, f"{seeded['base']}/workflows/{workflow_id}/versions")


def test_the_project_requires_a_separate_approver_for_workflows(seeded):
    settings = _get(seeded, f"{seeded['base']}/approval-settings")
    assert (settings["approval_required"], settings["source"]) == (True, "project")
    separation = _get(seeded, f"/api/v1/projects/{seeded['project_id']}/approval-separation")
    workflow = next(row for row in separation["types"] if row["artefact_type"] == "workflow")
    assert (workflow["own"], workflow["separate"]) == (True, True)


def test_the_current_workflow_was_approved_by_a_colleague_and_has_a_revision_pending(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")

    assert (current["status"], current["has_pending_revision"]) == ("draft", True)
    events = {v["event"]: v for v in _versions(seeded, current["id"])}
    # The version in use is the one the colleague's approval made; the submission before it is an earlier version.
    assert current["revision"]["active_version_no"] == events["approved"]["version_no"]
    assert events["approved"]["created_by"]["id"] == seeded["colleague_id"]
    assert events["submitted"]["created_by"]["id"] != seeded["colleague_id"]
    assert events["submitted"]["version_no"] < events["approved"]["version_no"]


def test_a_second_workflow_stands_approved_with_no_revision_and_was_not_approved_by_its_creator(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    approved = _get(seeded, f"{seeded['base']}/workflows/{workflows['Respond to a lost control link']['id']}")

    assert (approved["status"], approved["has_pending_revision"], approved["revision"]) == ("active", False, None)
    assert [step["name"] for step in approved["content"]["steps"]] == [
        "Control link lost", "Hold position", "Fly the stored return route", "Aircraft landed",
    ]
    events = [v for v in _versions(seeded, approved["id"]) if v["event"] in ("submitted", "approved")]
    by_event = {v["event"]: v["created_by"]["id"] for v in events}
    assert by_event["submitted"] == seeded["colleague_id"]
    assert by_event["approved"] != by_event["submitted"]
    status = _get(
        seeded, f"/api/v1/projects/{seeded['project_id']}/approval-separation/status/workflow/{approved['id']}",
    )
    assert status["self_approved"] is False
    assert _get(seeded, f"{seeded['base']}/workflows/{approved['id']}/check")["problems"] == []


def test_the_demonstration_workflows_keep_the_states_the_other_phases_show(seeded):
    states = {w["title"]: w["status"] for w in _get(seeded, f"{seeded['base']}/workflows")}
    assert states == {
        "Inspect a wind turbine": "draft",
        "Inspect a wind turbine with automatic upload": "draft",
        "Inspect a wind turbine with a second aircraft": "draft",
        "Respond to a lost control link": "active",
    }
