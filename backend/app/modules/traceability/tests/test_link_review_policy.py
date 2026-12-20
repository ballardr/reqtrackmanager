"""Tests for the link review policy of governance (`modules.traceability.link_review_policy`, the routes under
`/profiles/{id}/link-review` and `/link-review-policies`) and what it causes: the baseline and approval check
`traceability:links_reviewed`, the set-aside of a marked link in a traceability rule, the notice, the health measure, the
nested-project fallback and the bundle round trip. The marking itself is tested in `tests/test_link_review.py`.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.registry import get_module
from app.modules.traceability import bundle, link_review_health
from app.modules.traceability.models import GovernanceLinkReviewPolicy, GovernanceProfile
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from app.modules.traceability.tests.test_traceability_far_end_conditions import _evaluate, _targets
from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body
from app.services import link_review
from tests.conftest import auth_headers
from tests.link_world import REQ

PROJECT = "/api/v1/projects/{project}/modules/traceability"
ORG = "/api/v1/orgs/{org}/modules/traceability"


def _project_url(project_id) -> str:
    return PROJECT.format(project=project_id) + "/link-review-policies"


def _set_project(client, token, project_id, rules, status=200):
    resp = client.put(_project_url(project_id), json={"rules": rules}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp.json()


def _approve(scenario: Scenario, record: uuid.UUID, status: int = 200):
    resp = scenario.client.post(
        f"/api/v1/projects/{scenario.project['id']}/requirements/{record}/approve", json={},
        headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == status, resp.text
    return resp


def _withdraw(scenario: Scenario, record: uuid.UUID) -> None:
    headers = auth_headers(scenario.world.token)
    pid = scenario.project["id"]
    reasons = scenario.client.get(f"/api/v1/projects/{pid}/withdrawal-reasons", headers=headers).json()
    reason = next(r for r in reasons if r["kind"] == "retired")
    done = scenario.client.post(
        f"/api/v1/projects/{pid}/artefacts/{REQ}/{record}/withdraw", json={"reason_id": reason["id"], "note": "Retired"},
        headers=headers,
    )
    assert done.status_code == 200, done.text


def _linked_then_withdrawn(client, admin_token, name: str):
    """A source requirement linked to an approved requirement that is then withdrawn."""
    scenario = Scenario(client, admin_token, name)
    source = scenario.requirement("Project Requirement", "Source")
    far = scenario.requirement("Stakeholder Requirement", "Far")
    _approve(scenario, far)
    scenario.world.link((REQ, source), (REQ, far), scenario.derives)
    _withdraw(scenario, far)
    return scenario, source, far


# --- the policy rows ----------------------------------------------------------------------------------------------------


def test_a_project_sets_and_reads_its_own_rows_and_the_options(client, admin_token):
    scenario = Scenario(client, admin_token, "Policy Co")
    token, pid = scenario.world.token, scenario.project["id"]
    empty = client.get(_project_url(pid), headers=auth_headers(token)).json()
    assert empty["own"] == [] or empty["own"] is None
    assert any(t["artefact_type"] == REQ for t in empty["record_types"])
    assert any(t["id"] == str(scenario.derives) for t in empty["link_types"])

    saved = _set_project(client, token, pid, [
        {"artefact_type": REQ, "link_type_id": str(scenario.derives), "review_required": True, "not_valid": True, "notify": False},
    ])

    assert [(r["rule"]["review_required"], r["rule"]["not_valid"], r["rule"]["notify"]) for r in saved["effective"]] == [(True, True, False)]
    assert saved["effective"][0]["source"] == "project"
    db = SessionLocal()
    try:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.entity_type == "governance_link_review_policy")
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ).all()
        assert events, "the change is audited"
    finally:
        db.close()


def test_a_row_naming_an_unknown_record_type_or_link_type_is_refused(client, admin_token):
    scenario = Scenario(client, admin_token, "Policy Bad Co")
    token, pid = scenario.world.token, scenario.project["id"]
    _set_project(client, token, pid, [{"artefact_type": "no_such_type", "review_required": True}], status=404)
    _set_project(client, token, pid, [{"link_type_id": str(uuid.uuid4()), "review_required": True}], status=404)


def test_a_child_project_with_no_rows_follows_its_nearest_ancestor(client, admin_token):
    scenario = Scenario(client, admin_token, "Policy Nest Co")
    token = scenario.world.token
    child = scenario.world.project("Child", parent=scenario.project)
    _set_project(client, token, scenario.project["id"], [{"review_required": True}])

    with SessionLocal() as db:
        policy = link_review.policy_for(db, uuid.UUID(child["id"]))
        assert policy.effect(REQ, None).review_required
    _set_project(client, token, child["id"], [{"not_valid": True}])
    with SessionLocal() as db:
        own = link_review.policy_for(db, uuid.UUID(child["id"]))
        assert own.effect(REQ, None).not_valid and not own.effect(REQ, None).review_required


def test_a_profile_gives_rows_to_the_projects_it_reaches(client, admin_token):
    org, token = _setup(client, admin_token, "Policy Profile Co")
    profile = _create(client, token, org["id"], "Link review", mode="enforced")
    project = client.post(
        "/api/v1/projects", json={"name": "P", "organization_id": org["id"]}, headers=auth_headers(token),
    ).json()
    url = ORG.format(org=org["id"]) + f"/profiles/{profile['id']}/link-review"
    put = client.put(url, json={"rules": [{"review_required": True, "notify": False}]}, headers=auth_headers(token))
    assert put.status_code == 200, put.text
    assert [r["review_required"] for r in client.get(url, headers=auth_headers(token)).json()["rules"]] == [True]

    with SessionLocal() as db:
        effect = link_review.policy_for(db, uuid.UUID(project["id"])).effect(REQ, None)
        assert effect.review_required and effect.notify is False


# --- what a mark causes -------------------------------------------------------------------------------------------------


def test_a_rule_counts_a_marked_link_unless_the_policy_says_it_is_not_valid(client, admin_token):
    scenario, source, _far = _linked_then_withdrawn(client, admin_token, "Rule Co")
    token, pid = scenario.world.token, scenario.project["id"]
    rule = _add_rule(client, token, pid, _body(
        "Needs a link", subtype="Project Requirement", requires=_targets({"artefact_type": REQ}),
    ))

    before = _evaluate(scenario, rule)
    leaf = next(r for r in before.in_scope if r.record_id == source).leaves[0]
    assert (leaf.count, leaf.set_aside) == (1, 0), "with no policy the link still counts"

    _set_project(client, token, pid, [{"not_valid": True}])
    after = _evaluate(scenario, rule)
    leaf = next(r for r in after.in_scope if r.record_id == source).leaves[0]
    assert (leaf.count, leaf.set_aside) == (0, 1)


def test_an_unhandled_mark_refuses_approval_only_where_the_policy_requires_review(client, admin_token):
    scenario, source, _far = _linked_then_withdrawn(client, admin_token, "Gate Co")
    token, pid = scenario.world.token, scenario.project["id"]

    _approve(scenario, source)  # no policy: nothing is refused

    other_scenario, other, _far2 = _linked_then_withdrawn(client, admin_token, "Gate Two Co")
    _set_project(client, other_scenario.world.token, other_scenario.project["id"], [{"review_required": True}])
    refused = _approve(other_scenario, other, status=409)
    assert "left force" in refused.text
    assert token and pid


def test_handling_the_mark_lets_the_approval_through(client, admin_token):
    scenario, source, far = _linked_then_withdrawn(client, admin_token, "Handle Co")
    token, pid = scenario.world.token, scenario.project["id"]
    _set_project(client, token, pid, [{"review_required": True}])
    _approve(scenario, source, status=409)

    edges = client.get(
        f"/api/v1/projects/{pid}/artefacts/{REQ}/{source}/link-graph", params={"depth": 1}, headers=auth_headers(token),
    ).json()["edges"]
    confirmed = client.post(
        f"/api/v1/projects/{pid}/artefacts/{REQ}/{source}/links/{edges[0]['id']}/confirm", headers=auth_headers(token),
    )
    assert confirmed.status_code == 204, confirmed.text

    _approve(scenario, source)
    assert far


def test_the_health_measure_counts_the_links_still_to_review(client, admin_token):
    scenario, source, _far = _linked_then_withdrawn(client, admin_token, "Health Co")
    with SessionLocal() as db:
        measure = link_review_health.measure_links_to_review(db, uuid.UUID(scenario.project["id"]))
    assert measure is not None and measure.total == 1 and measure.done == 0
    assert source


def test_policy_rows_and_marks_travel_in_the_project_bundle(client, admin_token):
    scenario, source, _far = _linked_then_withdrawn(client, admin_token, "Bundle Co")
    token, pid = scenario.world.token, scenario.project["id"]
    link_type = str(scenario.derives)
    _set_project(client, token, pid, [{"artefact_type": REQ, "link_type_id": link_type, "review_required": True, "notify": False}])
    exported = client.get(f"/api/v1/projects/{pid}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json"))
    assert data[bundle.LINK_REVIEW_POLICIES_KEY] == [{
        "artefact_type": REQ, "link_type": data[bundle.LINK_REVIEW_POLICIES_KEY][0]["link_type"],
        "review_required": True, "not_valid": False, "notify": False,
    }]

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": scenario.world.org["id"], "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copy = imported.json()["project"]["id"]
    rows = client.get(_project_url(copy), headers=auth_headers(token)).json()["effective"]
    assert [(r["rule"]["review_required"], r["rule"]["notify"]) for r in rows] == [(True, False)]
    records = client.get(f"/api/v1/projects/{copy}/requirements", headers=auth_headers(token)).json()
    items = records["items"] if isinstance(records, dict) else records
    imported_source = next(r for r in items if r["name"] == "Source")
    graph = client.get(
        f"/api/v1/projects/{copy}/artefacts/{REQ}/{imported_source['id']}/link-graph", params={"depth": 1}, headers=auth_headers(token),
    ).json()
    assert graph["review_count"] == 1, "the mark travels with the link"


def test_a_profiles_rows_travel_in_the_organisation_bundle(client, admin_token):
    org, token = _setup(client, admin_token, "Link Review Org Bundle Org")
    profile = _create(client, token, org["id"], "Regulated")
    url = ORG.format(org=org["id"]) + f"/profiles/{profile['id']}/link-review"
    assert client.put(url, json={"rules": [{"not_valid": True}]}, headers=auth_headers(token)).status_code == 200
    exported = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text

    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Link Review Imported Org"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    new_org = imported.json().get("id") or imported.json()["organization"]["id"]
    with SessionLocal() as db:
        new_profile = db.scalars(select(GovernanceProfile).where(
            GovernanceProfile.organization_id == uuid.UUID(new_org), GovernanceProfile.name == "Regulated",
        )).one()
        row = db.scalars(select(GovernanceLinkReviewPolicy).where(GovernanceLinkReviewPolicy.profile_id == new_profile.id)).one()
        assert (row.artefact_type, row.not_valid, row.review_required) == (None, True, False)


def test_the_link_review_rows_are_template_configuration():
    module = get_module("traceability")
    assert module is not None and module.project_bundle_hooks is not None
    assert bundle.LINK_REVIEW_POLICIES_KEY in module.project_bundle_hooks.template_configuration_keys


def test_an_archived_far_record_still_counts_towards_a_rule_until_the_policy_sets_it_aside(client, admin_token):
    scenario = Scenario(client, admin_token, "Archived Far Co")
    token, pid = scenario.world.token, scenario.project["id"]
    source = scenario.requirement("Project Requirement", "Source")
    far = scenario.requirement("Stakeholder Requirement", "Far")
    _approve(scenario, far)
    scenario.world.link((REQ, source), (REQ, far), scenario.derives)
    archived = client.post(
        f"/api/v1/projects/{pid}/artefacts/{REQ}/{far}/archive", json={"note": "Obsolete"}, headers=auth_headers(token),
    )
    assert archived.status_code == 200, archived.text
    rule = _add_rule(client, token, pid, _body(
        "Needs a link", subtype="Project Requirement", requires=_targets({"artefact_type": REQ}),
    ))

    counted = next(r for r in _evaluate(scenario, rule).in_scope if r.record_id == source).leaves[0]
    assert (counted.count, counted.set_aside) == (1, 0)

    _set_project(client, token, pid, [{"not_valid": True}])
    set_aside = next(r for r in _evaluate(scenario, rule).in_scope if r.record_id == source).leaves[0]
    assert (set_aside.count, set_aside.set_aside) == (0, 1)
