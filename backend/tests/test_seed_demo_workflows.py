"""Tests that the demonstration seed's workflows show the module at work.

The seed function runs against the real API: the current workflow has its written outline with a described step and a
labelled failure connection, a BPMN diagram with every step drawn and a service blueprint with marked steps; the
proposed one names it as its source and calls an organisation diagram, and the current one has an organisation copy; the
linked step shows both of its links; the project guards changes made during a review; and the flow check passes for the
active workflow and not for the proposal; the Current vs proposed report shows the Pain Point's score and which proposal
records addressing it.
"""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers, create_org_admin_in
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
    counts = seed_demo_data.seed_workflows(headers, org["id"], project["id"], pain_point.json()["id"], requirement["id"])
    base = f"/api/v1/projects/{project['id']}/modules/workflow_capture"
    return {"client": client, "headers": headers, "base": base, "counts": counts}


def _get(seeded, path: str):
    response = seeded["client"].get(path, headers=seeded["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_current_workflow_has_a_bpmn_diagram_with_every_step_drawn(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current_url = f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}"
    diagram = next(d for d in _get(seeded, current_url)["diagrams"] if d["kind"] == "bpmn")

    drawing = _get(seeded, f"{current_url}/diagrams/{diagram['id']}/bpmn")

    assert len(diagram["steps"]) == 7
    assert all(f'id="{step["diagram_element_id"]}"' in drawing["xml"] for step in diagram["steps"])
    assert sorted(f["label"] for f in diagram["flows"] if f["label"]) == ["No", "Yes"]
    names = {step["id"]: step["name"] for step in diagram["steps"]}
    assert [
        (names[f["source_step_id"]], names[f["target_step_id"]]) for f in diagram["flows"] if f["flow_kind"] == "failure"
    ] == [("Fly the blade again", "Blade flown again")]
    assert [(lane["kind"], lane["name"]) for lane in diagram["lanes"]] == [
        ("pool", "Inspection team"), ("lane", "Analyst"), ("lane", "Pilot"),
    ]
    in_lane = {step["name"]: step["lane_name"] for step in diagram["steps"]}
    assert (in_lane["Check the pictures"], in_lane["Fly the blade again"], in_lane["Picture set"]) == (
        "Analyst", "Pilot", "Analyst",
    )


def test_the_current_workflow_shows_a_described_step_and_a_failure_connection(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")
    proposed = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine with automatic upload']['id']}")

    diagram = current["diagrams"][0]
    assert [lane["name"] for lane in diagram["lanes"]] == ["Pilot", "Analyst"]
    assert [step["name"] for step in diagram["steps"] if step["description"]] == ["Transfer the pictures from the memory card"]
    assert [(f["flow_kind"], f["label"]) for f in diagram["flows"] if f["label"]] == [("failure", "Pictures unusable")]
    assert proposed["derived_from"]["id"] == current["id"]
    assert seeded["counts"] == {"workflows": 3, "organization_workflows": 2, "steps": 29 + current["step_count"]}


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


def test_the_proposal_calls_an_organisation_diagram_and_the_current_workflow_is_published(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    proposed = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine with automatic upload']['id']}")
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")

    calls = [step["call"] for d in proposed["diagrams"] for step in d["steps"] if step["call"]]
    assert len(calls) == 1 and calls[0]["organization_id"] is not None and calls[0]["locked"] is False
    assert [copy["locked"] for copy in current["published_copies"]] == [False]


def test_the_current_workflow_has_a_service_blueprint_with_marked_steps(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current_url = f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}"
    diagram = next(d for d in _get(seeded, current_url)["diagrams"] if d["kind"] == "service_blueprint")

    shown = _get(seeded, f"{current_url}/diagrams/{diagram['id']}/blueprint")

    assert [stage["name"] for stage in shown["diagram"]["stages"]] == ["Book", "Inspect", "Report"]
    steps = {step["id"]: step for step in shown["diagram"]["steps"]}
    assert all(step["lane_id"] and step["stage_id"] for step in steps.values())
    assert {lane["area"] for lane in shown["diagram"]["lanes"]} == {
        "physical_evidence", "customer_actions", "frontstage_actions", "backstage_actions", "support_processes",
    }
    marked = {steps[m["step_id"]]["name"]: (len(m["pain_points"]), m["tags"]) for m in shown["markers"]}
    assert marked == {"Wait for the report": (1, []), "Read the report": (0, ["Moment of truth"])}


def test_the_lanes_name_their_actors(seeded):
    workflows = {w["title"]: w for w in _get(seeded, f"{seeded['base']}/workflows")}
    current = _get(seeded, f"{seeded['base']}/workflows/{workflows['Inspect a wind turbine']['id']}")

    assert current["lane_label"] == "name_and_actor"
    named = {
        (diagram["name"], lane["name"]): lane["actor"]["type"]
        for diagram in current["diagrams"] for lane in diagram["lanes"] if lane["actor"]
    }
    assert named == {
        ("Outline", "Pilot"): "persona", ("Outline", "Analyst"): "stakeholder_group",
        ("The owner's view", "Customer actions"): "persona",
        ("The owner's view", "Support processes"): "architecture_element",
    }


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
