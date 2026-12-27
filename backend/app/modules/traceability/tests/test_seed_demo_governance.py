"""Tests that the demonstration seed's governance data shows the baseline checks at work.

The seed functions run against the real API: a profile's policy and the project's own both reach the project, a stage
baseline taken under them passes, and one requirement then fails a check that governance health shows without a refresh.
"""

from __future__ import annotations

import importlib

import pytest

from app.modules.traceability import seed_demo
from tests.conftest import auth_headers, create_org_admin_in
from tests.seed_routing import route_seed_httpx

# `tests.seed_routing` puts `scripts/` on the import path, so the seed script is imported after it.
seed_demo_data = importlib.import_module("seed_demo_data")


@pytest.fixture
def seeded(client, admin_token, monkeypatch):
    """A project seeded with the demonstration's governance steps, in the order the seed script runs them."""
    route_seed_httpx(client, monkeypatch)
    org, token = create_org_admin_in(client, admin_token, "Governance Seed Org")
    headers = auth_headers(token)
    me = client.get("/api/v1/auth/me", headers=headers).json()["id"]
    project = seed_demo_data.create_project(headers, org["id"], "Checked project", "")
    exempt = seed_demo_data.create_project(headers, org["id"], "Exempt project", "")
    component = seed_demo_data.create_component(headers, project["id"], "Airframe", "AF")
    category = seed_demo_data.create_category(headers, project["id"], component["id"], "Function", "FN")
    stage = seed_demo_data.create_stage(headers, project["id"], "Preliminary Design")
    ready = seed_demo_data.create_requirement(
        headers, project["id"], name="Hold position in wind", reasoning="Inspection needs a steady aircraft.",
        description="The aircraft shall hold its position within 1 m.", component_id=component["id"],
        category_id=category["id"],
    )

    seed_demo.seed_governance_profiles(
        headers, org["id"], exempt_project_id=exempt["id"], offered_project_id=project["id"], checks_runner_id=me,
        restricted_project_id=exempt["id"],
    )
    seed_demo.seed_project_baseline_policy(headers, project["id"])
    seed_demo_data.transition_stage(headers, project["id"], stage["id"], "review")
    seed_demo_data.transition_stage(headers, project["id"], stage["id"], "approved")
    failing = seed_demo.seed_requirement_failing_checks(headers, project["id"], component["id"], category["id"])
    base = f"/api/v1/projects/{project['id']}/modules/traceability"
    return {"client": client, "headers": headers, "project": project, "stage": stage, "base": base,
            "ready": ready, "failing": failing, "org": org, "restricted": exempt}


def _get(seeded, path: str, **params):
    response = seeded["client"].get(path, params=params, headers=seeded["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_baseline_policy_names_both_the_profile_and_the_project(seeded):
    policy = _get(seeded, f"{seeded['base']}/baseline-policy")

    checks = {c["key"]: c["sources"] for c in policy["checks"]}
    assert checks["traceability:required_fields"] == ["Regulated programmes", "project"]
    assert checks["traceability:required_approvals"] == ["Regulated programmes"]
    fields = {f["field_key"]: f["sources"] for f in policy["required_fields"]}
    assert fields == {"description": ["Regulated programmes"], "owner": ["project"]}


def test_the_stage_baseline_was_taken_with_the_checks_passing(seeded):
    baselines = _get(seeded, f"/api/v1/projects/{seeded['project']['id']}/baselines")

    assert [b["label"] for b in baselines] == ["Preliminary Design baseline"]


def test_the_preview_names_the_requirement_with_no_description_and_no_other_record(seeded):
    preview = _get(seeded, f"{seeded['base']}/baseline-checks", kind="stage", stage_id=seeded["stage"]["id"])

    assert [(f["code"], f["check_key"]) for f in preview["failures"]] == [
        (seeded["failing"]["unique_code"], "traceability:required_fields"),
    ]


def test_one_project_is_not_allowed_to_define_its_own_traceability_rules(seeded):
    control = _get(seeded, f"/api/v1/orgs/{seeded['org']['id']}/modules/traceability/definition-control")

    assert [(e["project_id"], e["allows"], e["kinds"]) for e in control["exemptions"]] == [
        (seeded["restricted"]["id"], False, ["traceability_rule"]),
    ]
    status = _get(seeded, f"/api/v1/projects/{seeded['restricted']['id']}/definition-control")
    assert [k["kind"] for k in status["kinds"] if not k["allowed"]] == ["traceability_rule"]


def test_health_shows_a_passing_and_a_failing_check_without_a_refresh(seeded):
    health = _get(seeded, f"{seeded['base']}/health")

    assert health["checks"]["status"] == "current"
    failing = {
        check["key"]: next(t["failing"] for t in check["types"] if t["artefact_type"] == "requirement")
        for check in health["checks"]["checks"]
    }
    assert failing == {"traceability:required_fields": 1, "traceability:required_approvals": 0}


def test_a_group_may_also_approve_requirements_of_one_type(seeded):
    approval = _get(seeded, f"/api/v1/projects/{seeded['project']['id']}/modules/traceability/approval-policies")

    requirement = next(t for t in approval["types"] if t["artefact_type"] == "requirement")
    assert [s["subtype"] for s in requirement["subtypes"]] == ["Business Requirement"]
    assert requirement["subtypes"][0]["effective"][0]["group"]["name"] == "Safety Assurance"


def test_the_safety_case_refuses_to_complete_a_question_and_adds_a_requirement_type(seeded):
    base = f"/api/v1/orgs/{seeded['org']['id']}/modules/traceability/profiles"
    safety = next(p for p in _get(seeded, base) if p["name"] == "Safety case")
    rules = _get(seeded, f"{base}/{safety['id']}/rules")
    refusing = [(r["source_type"], r["refuse_move_states"]) for r in rules if r["refuse_move"]]
    assert refusing == [("open_question", ["completed"]), ("decision", ["approved"])]
    review = next(r for r in rules if r["source_type"] == "decision")
    named = review["requires"]["targets"][0]["conditions"][0]["references"]
    assert [n["label"] for n in named] == ["Safety Assurance"] and review["problems"] == []
    rows = _get(seeded, f"{base}/{safety['id']}/configuration")["rows"]
    assert [(r["kind"], r["key"], r["sub_component"], r["enforcement"]) for r in rows] == [
        ("type", "requirement", "Safety Requirement", "apply"),
    ]
