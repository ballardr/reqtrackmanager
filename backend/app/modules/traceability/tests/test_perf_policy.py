"""Tests of the policy a generated performance dataset is measured under: it is in force whole and only where it should reach,
every one of its rules finds records that meet it and records that do not, and it can be grown to any number of rules."""

from __future__ import annotations

import copy

import pytest

from app.database import SessionLocal
from app.modules.traceability import perf_policy
from app.services.perf_dataset.policies import OrgApi, PolicyError, PolicyRequest, apply_policy, policy_request, share_of
from app.services.perf_dataset.skeleton import sign_in, user_email
from app.services.perf_dataset.spec import ProfileError
from tests.perf_dataset_world import SMALL, generate_small

PASSWORD = "Password123!"
PROFILES = {"policies": {"none": {"rules": 0, "reach": 0}, "product": {"rules": 11, "reach": 1}}}


def _generate(client, *, requirements: int, projects: int) -> dict:
    """Generates a dataset of `projects` projects of `requirements` requirements; returns its manifest."""
    small = copy.deepcopy(SMALL)
    small["tiers"]["T0"], small["hub_max_share"] = requirements, 0.8
    small["ratios"]["records"].update(decision=1.5, engagement=0.6, open_question=0.6, strategy=0.5)
    small["breadth"]["single"]["projects_per_org"] = projects
    return generate_small(client, "single", profiles=small)


def _apply(client, request: PolicyRequest) -> dict:
    db = SessionLocal()
    try:
        return apply_policy(db, lambda org, position: OrgApi(client, sign_in(client, user_email(position, 0), PASSWORD), str(org.id)), request)
    finally:
        db.close()


@pytest.mark.slow
def test_every_rule_of_the_measured_policy_finds_records_that_meet_it_and_records_that_do_not(client):
    manifest = _generate(client, requirements=100, projects=1)
    project_id = manifest["projects"][0]["id"]
    assert _apply(client, PolicyRequest(rules=11, reach=1.0)) == {"rules": 11, "project_ids": [project_id]}

    headers = sign_in(client, manifest["organisations"][0]["admin_email"], PASSWORD)
    base = f"/api/v1/projects/{project_id}/modules/traceability"
    rules = [r for r in client.get(f"{base}/rules", headers=headers).json()["rules"] if r["source"] == "profile"]
    assert len(rules) == 11
    assert [r["name"] for r in rules if r["problems"]] == []
    found = {}
    for rule in rules:
        counts = client.get(f"{base}/rules/{rule['id']}/evaluation", headers=headers)
        assert counts.status_code == 200, counts.text
        found[rule["name"]] = (counts.json()["satisfied"], counts.json()["unsatisfied"])
    assert {name: counts for name, counts in found.items() if not all(counts)} == {}


@pytest.mark.slow
def test_a_policy_reaches_the_share_of_projects_asked_for(client):
    manifest = _generate(client, requirements=5, projects=4)
    result = _apply(client, PolicyRequest(rules=30, reach=0.5))
    assert result["rules"] == 30 and len(result["project_ids"]) == 2
    headers = sign_in(client, manifest["organisations"][0]["admin_email"], PASSWORD)
    in_force = {
        p["id"]: sum(
            r["source"] == "profile"
            for r in client.get(f"/api/v1/projects/{p['id']}/modules/traceability/rules", headers=headers).json()["rules"]
        )
        for p in manifest["projects"]
    }
    assert in_force == {p["id"]: 30 if p["id"] in result["project_ids"] else 0 for p in manifest["projects"]}


def test_generated_rules_are_different_and_refuse_nothing_new():
    rules = perf_policy.generated_rules(89, 11)
    assert len({r["name"] for r in rules}) == 89
    assert [r["sort_order"] for r in rules] == list(range(11, 100))
    ordinary = [r for r in rules if not r["refuse_move"]]
    pairs = {(r["source_type"], r["requires"]["targets"][0]["artefact_type"], r["requires"]["direction"]) for r in ordinary}
    assert len(pairs) == len(ordinary)
    assert not any(r["refuse_link"] for r in rules)
    assert {r["source_subtype"] for r in rules if r["refuse_move"]} == {"Architecture"}


def test_fewer_rules_than_the_policy_has_are_refused():
    with pytest.raises(PolicyError, match="11 rules"):
        perf_policy.measured_policy_file(5, [])


def test_a_share_is_evenly_spaced_and_never_empty():
    assert share_of(range(10), 0.3) == [3, 6, 9]
    assert share_of(range(10), 1) == list(range(10))
    assert share_of(range(2), 0.1) == [0]
    assert share_of(range(2), 0) == []


@pytest.mark.parametrize(("name", "change"), [("other", {}), ("product", {"rules": -1}), ("product", {"reach": 2})])
def test_a_policy_the_profiles_do_not_define_properly_is_refused(name, change):
    profiles = {"policies": {**PROFILES["policies"], "product": {**PROFILES["policies"]["product"], **change}}}
    with pytest.raises(ProfileError):
        policy_request(profiles, name)
