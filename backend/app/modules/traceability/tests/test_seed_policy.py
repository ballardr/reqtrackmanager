"""Tests of the product traceability policy the seeds import: the file is complete where its records exist, it is written
exactly as the product exports it, a second import finds nothing to change, and half a policy is never imported."""

from __future__ import annotations

import pytest

from app.modules.traceability import seed_policy
from tests.conftest import auth_headers, create_org_admin_in
from tests.seed_routing import route_seed_httpx

MODULES = ("traceability", "context_strategy", "decisions", "stakeholders", "product_feedback", "architecture")


@pytest.fixture
def world(client, admin_token, monkeypatch):
    """An organisation with the modules the policy governs, a project, and a function that adds what the rules name."""
    route_seed_httpx(client, monkeypatch)
    org, token = create_org_admin_in(client, admin_token, "Policy Seed Org")
    headers = auth_headers(token)

    def post(path: str, body: dict) -> dict:
        made = client.post(f"/api/v1/{path}", json=body, headers=headers)
        assert made.status_code in (200, 201), made.text
        return made.json()

    for key in MODULES:
        assert client.put(f"/api/v1/orgs/{org['id']}/modules/{key}", json={"enabled": True}, headers=headers).status_code == 200
    project = post("projects", {"organization_id": org["id"], "name": "Governed project", "summary": ""})

    def add_named_records() -> None:
        base = f"orgs/{org['id']}/modules/stakeholders"
        post(f"{base}/personas", {"name": "Field Inspector"})
        post(f"{base}/stakeholder-groups", {"name": "Regulators"})
        post(f"orgs/{org['id']}/link-types", {"forward_name": "Resolves", "reverse_name": "Is resolved by"})

    return {"client": client, "headers": headers, "org": org, "project": project, "add_named_records": add_named_records}


def _profile_base(world) -> str:
    return f"/api/v1/orgs/{world['org']['id']}/modules/traceability"


def test_the_policy_imports_whole_and_a_second_import_changes_nothing(world):
    world["add_named_records"]()
    client, headers, codes = world["client"], world["headers"], [world["project"]["code"]]

    created = seed_policy.import_product_policy(headers, world["org"]["id"], codes)
    assert [(p["target_name"], p["state"]) for p in created["profiles"]] == [("Product traceability", "create")]

    exported = client.get(f"{_profile_base(world)}/policy-files/export", headers=headers).json()
    assert exported["profiles"] == seed_policy.product_policy_file(codes)["profiles"]

    again = seed_policy.import_product_policy(headers, world["org"]["id"], codes)
    assert again["can_apply"] is False
    assert {row["state"] for profile in again["profiles"] for row in profile["rows"]} == {"unchanged"}


def test_every_rule_of_the_policy_is_in_force_and_its_types_are_added(world):
    world["add_named_records"]()
    client, headers, project = world["client"], world["headers"], world["project"]
    seed_policy.import_product_policy(headers, world["org"]["id"], [project["code"]])
    base = f"/api/v1/projects/{project['id']}"

    rules = client.get(f"{base}/modules/traceability/rules", headers=headers).json()["rules"]
    assert len(rules) == 11
    assert [r["name"] for r in rules if r["problems"] or not r["enabled"]] == []
    assert sorted(r["name"] for r in rules if r["refuse_move"]) == [
        "Architecture decisions follow an engagement", "Completed questions are resolved by a decision",
    ]
    types = {
        path: {t["name"] for t in client.get(f"{base}/{path}", headers=headers).json()}
        for path in ("requirement-types", "modules/decisions/decision-types", "modules/context_strategy/strategy-types")
    }
    assert {"Product Requirement", "Business Requirement"} <= types["requirement-types"]
    assert {"Product", "Architecture"} <= types["modules/decisions/decision-types"]
    assert "Product" in types["modules/context_strategy/strategy-types"]


def test_a_policy_that_names_a_missing_record_stops_the_seed(world):
    with pytest.raises(RuntimeError, match="Field Inspector"):
        seed_policy.import_product_policy(world["headers"], world["org"]["id"], [world["project"]["code"]])
    profiles = world["client"].get(f"{_profile_base(world)}/profiles", headers=world["headers"]).json()
    assert profiles == []
