"""
Tests for the body of a refused governance action (`services.refusal_detail`): an approval, a baseline and a link are refused
with the records that stand in the way, named only when the acting person may open them, and the number of statements stays
flat as the records grow.
"""

from __future__ import annotations

import uuid

from app.modules.traceability.tests.test_governance_baseline_policy import _lock, _manual
from app.modules.traceability.tests.test_traceability_link_refusal import _post_link, _scenario
from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body, _leaf
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from app.modules.traceability.tests.test_traceability_status import CHECK, _approve, _enforce
from app.services.link_graph import ArtefactResolver
from tests.link_world import REQ

STAKEHOLDER = "Stakeholder Requirement"
PROJECT_TYPE = "Project Requirement"


def _approved_links_rule(scenario: Scenario) -> dict:
    """A Required rule: a project requirement links to no stakeholder requirement that is not approved."""
    leaf = {
        "op": "link", "min": 0, "max": 0,
        "targets": [{"artefact_type": REQ, "subtype": STAKEHOLDER, "approval": "not_approved"}],
    }
    return _add_rule(scenario.client, scenario.world.token, scenario.project["id"], _body(
        "Approved stakeholders", subtype=PROJECT_TYPE, level="required", requires=leaf,
    ))


def _scene(client, admin_token, name: str, drafts: int = 2):
    """A project requirement linked to `drafts` draft stakeholder requirements and one approved one; approvals are checked."""
    scenario = Scenario(client, admin_token, name)
    _approved_links_rule(scenario)
    dependant = scenario.requirement(PROJECT_TYPE, "Dependant")
    approved = scenario.requirement(STAKEHOLDER, "Approved one")
    blocking = [scenario.requirement(STAKEHOLDER, f"Draft {i}") for i in range(drafts)]
    for other in (approved, *blocking):
        scenario.world.link((REQ, dependant), (REQ, other), scenario.derives)
    assert _approve(scenario, approved).status_code == 200
    _enforce(scenario, approvals="manual")
    return scenario, dependant, approved, blocking


def test_an_approval_refusal_lists_the_linked_records_that_are_not_approved(client, admin_token):
    scenario, dependant, approved, blocking = _scene(client, admin_token, "Refusal Approval Org")

    refused = _approve(scenario, dependant)
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert (detail["kind"], detail["headline"]) == ("approval", "The approval was refused.")
    assert detail["message"].startswith("The approval was refused. Traceability rule")
    [failure] = detail["failures"]
    assert failure["artefact_id"] == str(dependant)
    assert failure["record"]["artefact_id"] == str(dependant) and failure["record"]["artefact_type"] == REQ
    named = {b["artefact_id"]: b for b in failure["blockers"]}
    assert set(named) == {str(b) for b in blocking}, "the approved record counts, so it does not block"
    assert str(approved) not in named
    assert {b["reason"] for b in named.values()} == {"is not approved"}
    assert all(b["label"] and b["project_id"] == scenario.project["id"] for b in named.values())
    assert failure["hidden_blockers"] == 0


def test_an_approval_that_meets_the_rule_is_not_refused(client, admin_token):
    scenario, dependant, _approved, blocking = _scene(client, admin_token, "Refusal Cleared Org", drafts=1)
    assert _approve(scenario, dependant).status_code == 409
    assert _approve(scenario, blocking[0]).status_code == 200
    assert _approve(scenario, dependant).status_code == 200


def test_a_blocking_record_the_person_may_not_open_is_counted_and_never_named(client, admin_token, monkeypatch):
    scenario, dependant, _approved, blocking = _scene(client, admin_token, "Refusal Hidden Org", drafts=2)
    hidden = blocking[0]
    original = ArtefactResolver.visible
    monkeypatch.setattr(
        ArtefactResolver, "visible", lambda self, key: None if key == (REQ, hidden) else original(self, key),
    )

    refused = _approve(scenario, dependant)
    assert refused.status_code == 409, refused.text
    [failure] = refused.json()["detail"]["failures"]
    assert [b["artefact_id"] for b in failure["blockers"]] == [str(blocking[1])]
    assert failure["hidden_blockers"] == 1
    assert str(hidden) not in refused.text


def test_a_blocker_beyond_the_limit_of_a_rule_is_named_as_counted_against_it(client, admin_token):
    s, _rule, p1, s1, s2 = _scenario(client, admin_token, "Refusal Link Org")
    _post_link(s, p1, s1, s.derives)

    refused = _post_link(s, p1, s2, s.derives, status=409)
    detail = refused.json()["detail"]
    assert detail["kind"] == "link" and detail["headline"] == "The link was refused."
    assert 'traceability rule "At most one"' in detail["message"] and "would make 2" in detail["message"]
    [failure] = detail["failures"]
    assert failure["check_name"] == "At most one"
    assert failure["record"]["artefact_id"] == str(p1)
    assert {b["artefact_id"] for b in failure["blockers"]} == {str(s1), str(s2)}
    assert {b["reason"] for b in failure["blockers"]} == {"counts towards the limit of 1"}


def test_a_bulk_request_keeps_the_records_of_the_refused_link(client, admin_token):
    s, _rule, p1, s1, s2 = _scenario(client, admin_token, "Refusal Bulk Org")
    resp = client.post(
        f"/api/v1/projects/{s.project['id']}/artefacts/{REQ}/{p1}/links/bulk",
        json={"links": [
            {"link_type_id": str(s.derives), "direction": "outgoing", "other_type": REQ, "other_id": str(other)}
            for other in (s1, s2)
        ]},
        headers={"Authorization": f"Bearer {s.world.token}"},
    )
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["message"].startswith("Link 2 of 2: The link was refused by the traceability rule")
    assert {b["artefact_id"] for b in detail["failures"][0]["blockers"]} == {str(s1), str(s2)}


def test_a_baseline_refusal_names_each_failing_record_the_person_may_open(client, admin_token):
    scenario = Scenario(client, admin_token, "Refusal Baseline Org")
    token, project_id = scenario.world.token, scenario.project["id"]
    _add_rule(client, token, project_id, _body(
        "Needs a stakeholder", subtype=PROJECT_TYPE, level="required", requires=_leaf(subtype=STAKEHOLDER),
    ))
    lonely = scenario.requirement(PROJECT_TYPE, "Lonely")
    _enforce(scenario, stage=True, manual=True)

    refused = _manual(client, token, project_id)
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert detail["kind"] == "baseline" and detail["headline"] == detail["message"]
    [failure] = [f for f in detail["failures"] if f["check_key"] == CHECK]
    assert failure["artefact_id"] == str(lonely) and failure["record"]["artefact_id"] == str(lonely)
    assert failure["blockers"] == [] and failure["hidden_blockers"] == 0
    assert _lock(client, token, project_id).status_code == 409


def test_the_statements_of_a_refusal_do_not_grow_with_the_blocking_records(client, admin_token):
    few, dependant_few, _a, _b = _scene(client, admin_token, "Refusal Flat Few Org", drafts=1)
    many, dependant_many, _c, _d = _scene(client, admin_token, "Refusal Flat Many Org", drafts=8)
    with _Statements() as small:
        assert _approve(few, dependant_few).status_code == 409
    with _Statements() as large:
        assert _approve(many, dependant_many).status_code == 409
    assert large.count <= small.count + 2, (small.count, large.count)


def test_a_record_with_no_link_at_all_is_refused_with_no_blocking_record(client, admin_token):
    scenario = Scenario(client, admin_token, "Refusal Unlinked Org")
    _add_rule(client, scenario.world.token, scenario.project["id"], _body(
        "Needs a stakeholder", subtype=PROJECT_TYPE, level="required", requires=_leaf(subtype=STAKEHOLDER),
    ))
    lonely = scenario.requirement(PROJECT_TYPE, "Lonely")
    _enforce(scenario, approvals="manual")
    refused = _approve(scenario, lonely)
    assert refused.status_code == 409, refused.text
    [failure] = refused.json()["detail"]["failures"]
    assert failure["blockers"] == [] and failure["hidden_blockers"] == 0
    assert uuid.UUID(failure["artefact_id"]) == lonely


def test_the_status_of_a_record_names_the_linked_records_in_the_way(client, admin_token):
    scenario, dependant, approved, blocking = _scene(client, admin_token, "Refusal Status Org", drafts=2)
    status = scenario.client.get(
        f"/api/v1/projects/{scenario.project['id']}/modules/traceability/status/{REQ}/{dependant}",
        headers={"Authorization": f"Bearer {scenario.world.token}"},
    )
    assert status.status_code == 200, status.text
    [leaf] = status.json()["rules"][0]["leaves"]
    assert leaf["state"] == "unmet" and leaf["hidden_blocking"] == 0
    assert {b["artefact_id"] for b in leaf["blocking"]} == {str(b) for b in blocking}
    assert str(approved) not in {b["artefact_id"] for b in leaf["blocking"]}
    assert {b["reason"] for b in leaf["blocking"]} == {"is not approved"}


def test_the_status_of_a_record_counts_a_record_in_the_way_the_person_may_not_open(client, admin_token, monkeypatch):
    scenario, dependant, _approved, blocking = _scene(client, admin_token, "Refusal Status Hidden Org", drafts=2)
    original = ArtefactResolver.visible
    monkeypatch.setattr(
        ArtefactResolver, "visible", lambda self, key: None if key == (REQ, blocking[0]) else original(self, key),
    )
    status = scenario.client.get(
        f"/api/v1/projects/{scenario.project['id']}/modules/traceability/status/{REQ}/{dependant}",
        headers={"Authorization": f"Bearer {scenario.world.token}"},
    )
    [leaf] = status.json()["rules"][0]["leaves"]
    assert [b["artefact_id"] for b in leaf["blocking"]] == [str(blocking[1])]
    assert leaf["hidden_blocking"] == 1
    assert str(blocking[0]) not in status.text
