"""Tests for previewing a rule before it is created (`POST .../rules/preview`): the counts equal those of the saved rule, nothing
is stored, a duplicate name or an invalid rule is refused as a create would, and a person who may not create rules may not
preview."""

from __future__ import annotations

from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body, _leaf, _member, _project_url, _rules
from tests.conftest import auth_headers
from tests.link_world import REQ

PROJECT_REQUIREMENT = "Project Requirement"
STAKEHOLDER_REQUIREMENT = "Stakeholder Requirement"


def _rule_body(name: str = "Needs one stakeholder requirement") -> dict:
    return _body(name, subtype=PROJECT_REQUIREMENT, level="required", requires=_leaf(subtype=STAKEHOLDER_REQUIREMENT, **{"min": 1}))


def _preview(s: Scenario, body: dict, token: str | None = None, status: int = 200) -> dict:
    resp = s.client.post(_project_url(s.project["id"], "/preview"), json=body, headers=auth_headers(token or s.world.token))
    assert resp.status_code == status, resp.text
    return resp.json()


def test_a_preview_counts_what_the_saved_rule_counts_and_stores_nothing(client, admin_token):
    s = Scenario(client, admin_token, "Rule Preview Org")
    linked = s.requirement(PROJECT_REQUIREMENT, "P1")
    s.requirement(PROJECT_REQUIREMENT, "P2")
    target = s.requirement(STAKEHOLDER_REQUIREMENT, "S1")
    s.world.link((REQ, linked), (REQ, target), s.derives)

    preview = _preview(s, _rule_body())
    assert _rules(client, s.world.token, s.project["id"]) == []

    saved = _add_rule(client, s.world.token, s.project["id"], _rule_body())
    evaluation = s.evaluation(saved)
    assert (preview["source_total"], preview["in_scope"], preview["satisfied"], preview["unsatisfied"]) == (
        evaluation["source_total"], evaluation["in_scope"], evaluation["satisfied"], evaluation["unsatisfied"],
    ) == (2, 2, 1, 1)


def test_a_preview_is_refused_like_a_create(client, admin_token):
    s = Scenario(client, admin_token, "Rule Preview Refuse Org")
    _add_rule(client, s.world.token, s.project["id"], _rule_body())
    _preview(s, _rule_body(), status=409)
    invalid = _rule_body("Invalid")
    invalid["source_type"] = "no_such_type"
    _preview(s, invalid, status=422)


def test_a_person_who_may_not_manage_rules_may_not_preview(client, admin_token):
    s = Scenario(client, admin_token, "Rule Preview Right Org")
    member = _member(client, s.world.token, s.world.org["id"], s.project["id"], "stakeholder")
    _preview(s, _rule_body(), token=member, status=403)
