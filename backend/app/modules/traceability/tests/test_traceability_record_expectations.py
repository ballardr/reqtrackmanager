"""Tests for what a project asks of a record (`GET .../artefacts/{type}/expectations`): each level and its order, and/or
requirements, sub-types, a rule with a status condition, an approved exception, a rule that cannot be evaluated, the baseline
policy's required fields, the link types offered (each makes the link it names), access, and the statement count."""

from __future__ import annotations

import uuid

from app.modules.traceability.record_expectations import MAX_LINK_TYPES
from app.modules.traceability.tests.test_governance_baseline_policy import _set_project, _settings
from app.modules.traceability.tests.test_traceability_cross_project import CHILD, PARENT, Nest
from app.modules.traceability.tests.test_traceability_exceptions import Scenario as ExceptionScenario
from app.modules.traceability.tests.test_traceability_move_refusal import QUESTION, Questions, _needs_decision
from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body, _group, _leaf, _part
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, login
from tests.link_world import ACTION, REQ


def _expect(client, token, project_id, record_type=REQ, record_id=None, status=200) -> dict:
    params = {} if record_id is None else {"record_id": str(record_id)}
    resp = client.get(
        f"/api/v1/projects/{project_id}/artefacts/{record_type}/expectations", params=params, headers=auth_headers(token),
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _names(found: dict) -> list[tuple[str, str]]:
    return [(e["level"], e["name"]) for e in found["entries"]]


def test_every_level_is_told_before_and_after_a_create_the_strongest_first(client, admin_token):
    s = Scenario(client, admin_token, "Expect Levels Org")
    token, pid = s.world.token, s.project["id"]
    assert _expect(client, token, pid)["entries"] == []
    for name, level in (("Note rule", "informational"), ("Must rule", "required"), ("Warn rule", "warning")):
        _add_rule(client, token, pid, _body(name, level=level, requires=_leaf()))
    _add_rule(client, token, pid, _body("Off", requires=_leaf(), enabled=False))
    expected = [("blocking", "Must rule"), ("warning", "Warn rule"), ("note", "Note rule")]
    before = _expect(client, token, pid)
    assert _names(before) == expected
    assert before["entries"][0]["needs"]["found"] is None

    record = s.world.requirement(s.project, "New")
    after = _expect(client, token, pid, record_id=record)
    assert _names(after) == expected and after["entries"][0]["needs"]["found"] == 0

    other = s.world.requirement(s.project, "Other")
    way = next(w for w in after["entries"][0]["needs"]["link_types"] if REQ in w["other_types"])
    made = client.post(
        f"/api/v1/projects/{pid}/artefacts/{REQ}/{record}/links", headers=auth_headers(token),
        json={"link_type_id": way["link_type_id"], "direction": way["direction"], "other_type": REQ, "other_id": str(other)},
    )
    assert made.status_code == 201, made.text
    assert _expect(client, token, pid, record_id=record)["entries"] == []


def test_an_alternative_is_kept_whole_and_a_met_part_of_an_all_group_is_left_out(client, admin_token):
    s = Scenario(client, admin_token, "Expect Groups Org")
    token, pid = s.world.token, s.project["id"]
    _add_rule(client, token, pid, _body("Either", requires=_group("any", _leaf(ACTION), _leaf(REQ, direction="incoming"))))
    _add_rule(client, token, pid, _body("Both", requires=_group("all", _leaf(ACTION), _leaf(REQ))))
    record, other = s.world.requirement(s.project, "A"), s.world.requirement(s.project, "B")

    either = next(e for e in _expect(client, token, pid, record_id=record)["entries"] if e["name"] == "Either")
    assert (either["needs"]["kind"], either["needs"]["match"]) == ("group", "any")
    assert [i["records"][0]["type"] for i in either["needs"]["items"]] == [ACTION, REQ]

    s.world.link((REQ, record), (REQ, other), s.world.link_type("Relates one way", "Is related"))
    both = next(e for e in _expect(client, token, pid, record_id=record)["entries"] if e["name"] == "Both")
    assert both["needs"]["kind"] == "link" and both["needs"]["records"][0]["type"] == ACTION
    assert _names(_expect(client, token, pid, record_id=other)) == [("note", "Both")]


def test_the_link_types_made_for_the_two_record_types_come_first_and_a_forbidden_link_names_none(client, admin_token):
    s = Scenario(client, admin_token, "Expect Order Org")
    token, pid = s.world.token, s.project["id"]
    made = client.post(
        f"/api/v1/orgs/{s.world.org['id']}/link-types", headers=auth_headers(token),
        json={"forward_name": "Tested through", "reverse_name": "Tests", "allowed_source_types": [REQ], "allowed_target_types": [ACTION]},
    )
    assert made.status_code == 201, made.text
    _add_rule(client, token, pid, _body("Tested", requires=_leaf(ACTION)))
    _add_rule(client, token, pid, _body("Stands alone", requires=_leaf(REQ, min=0, max=0)))

    needs = {e["name"]: e["needs"] for e in _expect(client, token, pid)["entries"]}
    ways = needs["Tested"]["link_types"]
    assert ways[0]["link_type_id"] == made.json()["id"], [w["phrase"] for w in ways]
    assert len(ways) == MAX_LINK_TYPES and needs["Tested"]["more_link_types"] > 0
    assert (needs["Stands alone"]["maximum"], needs["Stands alone"]["link_types"]) == (0, [])


def test_a_sub_type_and_the_conditions_of_the_other_record_are_named(client, admin_token):
    s = Scenario(client, admin_token, "Expect Subtype Org")
    token, pid = s.world.token, s.project["id"]
    _add_rule(client, token, pid, _body("Derived", subtype="Project Requirement", requires={
        "op": "link", "targets": [{"artefact_type": REQ, "subtype": "Stakeholder Requirement", "approval": "approved"}],
        "link_types": {"mode": "types", "ids": [str(s.derives)]},
    }))
    entry = _expect(client, token, pid)["entries"][0]
    assert entry["subtype"] == "Project Requirement" and entry["source"] == "rule"
    assert entry["needs"]["records"] == [
        {"type": REQ, "label": "Requirement", "subtype": "Stakeholder Requirement", "conditions": ["approved"]},
    ]
    assert [(w["link_type_id"], w["direction"]) for w in entry["needs"]["link_types"]] == [(str(s.derives), "outgoing")]
    assert _names(_expect(client, token, pid, record_id=s.requirement("Project Requirement", "P"))) == [("note", "Derived")]
    assert _expect(client, token, pid, record_id=s.requirement("Stakeholder Requirement", "S"))["entries"] == []


def test_a_rule_with_a_status_condition_is_told_before_a_create_and_not_of_a_record_outside_it(client, admin_token):
    q = Questions(client, admin_token, "Expect Status Org")
    pid, token = q.project["id"], q.world.token
    _add_rule(client, token, pid, _needs_decision(refuse_move_states=["completed"]))
    entry = _expect(client, token, pid, QUESTION)["entries"][0]
    assert entry["applies_when"].casefold() == "status is completed"
    assert entry["enforced_at"] == ["a change of status to Completed"]
    assert _expect(client, token, pid, QUESTION, q.question["id"])["entries"] == []

    _add_rule(client, token, pid, {**_needs_decision(applies_when=None), "name": "Always"})
    outstanding = _expect(client, token, pid, QUESTION, q.question["id"])["entries"]
    assert [(e["name"], e["enforced_at"]) for e in outstanding] == [("Always", ["a forward change of status"])]


def test_an_approved_exception_is_not_outstanding(client, admin_token):
    s = ExceptionScenario(client, admin_token, "Expect Exception Org")
    token, pid = s.world.token, s.project["id"]
    assert _names(_expect(client, token, pid, record_id=s.requirement)) == [("blocking", "Requirements link")]
    s.act(s.request(), "approve")
    assert _expect(client, token, pid, record_id=s.requirement)["entries"] == []


def test_a_rule_that_cannot_be_evaluated_is_named_apart(client, admin_token):
    nest = Nest(client, admin_token, "Expect Unevaluated Org")
    chosen = {"mode": "types", "ids": [str(nest.scenario.derives)]}
    nest.rule(requires=_leaf(subtype="Business Requirement", projects=[PARENT], link_types=chosen))
    pid = nest.child["id"]
    told = _expect(client, nest.token, pid)
    assert told["unevaluated"] == [] and told["entries"][0]["needs"]["projects"] == [PARENT]
    assert [w["link_type_id"] for w in told["entries"][0]["needs"]["link_types"]] == chosen["ids"]

    off = client.put(
        f"/api/v1/orgs/{nest.org_id}/modules/traceability/subcomponents/cross_project_traceability", json={"enabled": False},
        headers=auth_headers(nest.token),
    )
    assert off.status_code == 200, off.text
    for record_id in (None, nest.lonely):
        found = _expect(client, nest.token, pid, record_id=record_id)
        assert (found["entries"], found["unevaluated"]) == ([], ["Derives from business"])


def test_a_project_with_no_child_offers_no_link_type_for_a_rule_that_needs_one(client, admin_token):
    s = Scenario(client, admin_token, "Expect Childless Org")
    _add_rule(client, s.world.token, s.project["id"], _body("Below", requires=_leaf(projects=[CHILD])))
    entries = _expect(client, s.world.token, s.project["id"])["entries"]
    assert [e["needs"]["link_types"] for e in entries] in ([], [[]])


def test_required_fields_are_told_and_only_the_blank_ones_are_outstanding(client, admin_token):
    s = Scenario(client, admin_token, "Expect Fields Org")
    token, pid = s.world.token, s.project["id"]
    fields = [{"artefact_type": REQ, "field_key": key} for key in ("reasoning", "name")]
    _set_project(client, token, pid, _settings(checks=["traceability:required_fields"], fields=fields, stage=True, manual=True))
    entry = _expect(client, token, pid)["entries"][0]
    assert (entry["source"], entry["level"], entry["enforced_at"]) == ("policy", "blocking", ["a stage baseline", "a manual baseline"])
    assert {i["key"] for i in entry["needs"]["items"]} == {"reasoning", "name"}

    record = s.world.requirement(s.project, "Blank reasoning")
    needs = _expect(client, token, pid, record_id=record)["entries"][0]["needs"]
    assert (needs["kind"], needs["key"]) == ("field", "reasoning")

    _set_project(client, token, pid, _settings(checks=[], fields=fields, stage=True))
    assert _expect(client, token, pid)["entries"] == []


def test_nothing_is_asked_while_the_rules_part_or_the_module_is_off(client, admin_token):
    s = Scenario(client, admin_token, "Expect Off Org")
    token, org_id, pid = s.world.token, s.world.org["id"], s.project["id"]
    _add_rule(client, token, pid, _body(requires=_leaf()))
    _part(client, token, org_id, False)
    assert _expect(client, token, pid) == {"record_type": REQ, "record_id": None, "entries": [], "unevaluated": []}
    _part(client, token, org_id, True)
    client.put(f"/api/v1/orgs/{org_id}/modules/traceability", json={"enabled": False}, headers=auth_headers(token))
    assert _expect(client, token, pid)["entries"] == []


def test_access_follows_the_project_the_type_and_the_record(client, admin_token):
    q = Questions(client, admin_token, "Expect Access Org")
    pid, token = q.project["id"], q.world.token
    _add_rule(client, token, pid, _needs_decision())
    _expect(client, token, pid, "no_such_type", status=404)
    _expect(client, token, pid, "risk", status=404)
    _expect(client, token, pid, QUESTION, uuid.uuid4(), status=404)
    assert client.get(f"/api/v1/projects/{pid}/artefacts/{REQ}/expectations").status_code == 401

    other_org, other_token = create_org_admin_in(client, admin_token, "Expect Other Org")
    _expect(client, other_token, pid, QUESTION, status=403)
    email = f"expect_{uuid.uuid4().hex[:8]}@example.com"
    create_org_user(client, token, q.world.org["id"], email)
    _expect(client, login(client, email, "Password123!"), pid, QUESTION, status=403)


def test_the_statements_do_not_grow_with_the_records_and_grow_little_with_the_rules(client, admin_token):
    s = Scenario(client, admin_token, "Expect Count Org")
    token, pid = s.world.token, s.project["id"]
    _add_rule(client, token, pid, _body("R0", requires=_leaf()))
    record = s.world.requirement(s.project, "First")

    def count(record_id) -> int:
        with _Statements() as statements:
            _expect(client, token, pid, record_id=record_id)
        return statements.count

    count(None)
    few = (count(None), count(record))
    for n in range(4):
        s.world.requirement(s.project, f"More {n}")
    assert (count(None), count(record)) == few
    for n in range(1, 6):
        _add_rule(client, token, pid, _body(f"R{n}", requires=_leaf()))
    many = (count(None), count(record))
    assert many[0] - few[0] <= 10 and many[1] - few[1] <= 10
    assert max(few) <= 100, few
