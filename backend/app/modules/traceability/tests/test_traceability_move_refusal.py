"""Tests for a Blocking traceability rule that refuses a forward change of status (`refuse_move`, `refuse_move_states`,
`BaselineCheckProvider.runs_at_moves`): that an Open Question cannot be completed until a Decision is linked, that the rule
needs no baseline policy, which moves and rules are judged, exceptions, a stage baseline, Save and activate, the
validation, the audit trail, the options and the policy bundle."""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.project import Project
from app.modules.traceability import baseline_policy, rules
from app.modules.traceability.models import GovernanceProfile
from app.modules.traceability.tests.test_governance_baseline_policy import _lock
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_traceability_exceptions import Scenario as ExceptionScenario
from app.modules.traceability.tests.test_traceability_rules import (
    REQ,
    _add_profile_rule,
    _add_rule,
    _audit,
    _body,
    _cond,
    _leaf,
    _part,
    _project_url,
    _rules,
    _world,
)
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from tests.conftest import auth_headers
from tests.db_helpers import must_get
from tests.link_world import World

QUESTION = "open_question"


class Questions:
    """A project with Context & Strategy, Decisions and Traceability on, and an Open Question being investigated."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.world = _world(client, admin_token, name)
        for key in ("context_strategy", "decisions"):
            self.world.enable(key)
        self.project = self.world.project()
        self.url = f"/api/v1/projects/{self.project['id']}/modules/context_strategy/open-questions"
        self.question = self.ask("Which vendor?")

    @property
    def headers(self) -> dict:
        return auth_headers(self.world.token)

    def ask(self, text: str) -> dict:
        created = self.client.post(self.url, json={"question": text}, headers=self.headers)
        assert created.status_code == 201, created.text
        return created.json()

    def move(self, action: str, status: int = 200, question: dict | None = None) -> dict:
        resp = self.client.post(f"{self.url}/{(question or self.question)['id']}/{action}", json={}, headers=self.headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    def state(self) -> str:
        return self.client.get(f"{self.url}/{self.question['id']}", headers=self.headers).json()["status"]

    def link_decision(self) -> None:
        decision = self.world.decision(self.project)
        link_type = self.world.link_type("Resolves", "Resolved by")
        made = self.world.generic_link(self.project, ("decision", decision), link_type, (QUESTION, uuid.UUID(self.question["id"])))
        assert made.status_code == 201, made.text


def _needs_decision(**extra) -> dict:
    """The rule: a completed Open Question is resolved by a Decision."""
    values = {
        "source": QUESTION, "level": "required", "requires": _leaf("decision", direction="incoming"),
        "applies_when": _cond("status", value="completed"), "refuse_move": True, **extra,
    }
    return _body("Completed questions have a decision", **values)


def test_an_open_question_is_completed_only_once_a_decision_is_linked(client, admin_token):
    q = Questions(client, admin_token, "Move Question Org")
    rule = _add_rule(client, q.world.token, q.project["id"], _needs_decision())
    assert rule["refuses_moves"] is True and rule["not_enforced_reason"] is None and rule["enforced_at"] == []

    q.move("investigate")
    refused = q.move("resolve", status=409)["detail"]
    assert refused["message"].startswith("The status change was refused.")
    assert 'Traceability rule "Completed questions have a decision" is not met' in refused["message"]
    assert [(f["check_name"], f["code"]) for f in refused["failures"]] == [("Traceability rules", q.question["unique_code"])]
    assert q.state() == "investigating"

    q.link_decision()
    q.move("resolve")
    assert q.state() == "completed"


def test_the_baseline_policies_part_is_not_needed_and_the_rules_part_is(client, admin_token):
    q = Questions(client, admin_token, "Move Parts Org")
    _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=None))
    off = client.put(
        f"/api/v1/orgs/{q.world.org['id']}/modules/traceability/subcomponents/baseline_policies", json={"enabled": False},
        headers=q.headers,
    )
    assert off.status_code == 200, off.text
    q.move("investigate", status=409)
    _part(client, q.world.token, q.world.org["id"], False)
    q.move("investigate")


@pytest.mark.parametrize("change", [
    {"refuse_move": False}, {"level": "warning"}, {"level": "informational"}, {"enabled": False}, {"refuse_move_states": ["completed"]},
])
def test_only_an_enabled_blocking_rule_with_the_option_for_that_state_refuses(client, admin_token, change):
    q = Questions(client, admin_token, f"Move Option {uuid.uuid4().hex[:6]} Org")
    rule = _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=None))
    q.move("investigate", status=409)
    changed = client.patch(_project_url(q.project["id"], f"/{rule['id']}"), json=change, headers=q.headers)
    assert changed.status_code == 200, changed.text
    q.move("investigate")


def test_the_chosen_states_limit_which_moves_are_checked(client, admin_token):
    q = Questions(client, admin_token, "Move States Org")
    rule = _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=None, refuse_move_states=["completed"]))
    assert rule["refuse_move_states"] == ["completed"]
    q.move("investigate")
    q.move("resolve", status=409)


def test_a_status_condition_on_the_state_being_left_does_not_hold_at_the_move(client, admin_token):
    q = Questions(client, admin_token, "Move Leaving Org")
    _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=_cond("status", value="open")))
    q.move("investigate")


def test_an_abandonment_is_never_refused(client, admin_token):
    q = Questions(client, admin_token, "Move Abandon Org")
    _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=None))
    resp = client.post(
        f"/api/v1/projects/{q.project['id']}/artefacts/{QUESTION}/{q.question['id']}/abandon",
        json={"reason_kind": "not_needed"}, headers=q.headers,
    )
    assert resp.status_code == 200, resp.text
    assert q.state() == "abandoned"


def test_a_rule_on_another_type_or_project_refuses_nothing(client, admin_token):
    q = Questions(client, admin_token, "Move Other Org")
    other = q.world.project("Other")
    _add_rule(client, q.world.token, other["id"], _needs_decision(applies_when=None))
    _add_rule(client, q.world.token, q.project["id"], _body("Pain", source="pain_point", level="required", requires=_leaf(), refuse_move=True))
    q.move("investigate")


def test_a_rule_without_the_option_leaves_moves_alone_when_the_policy_checks_rules_at_moves(client, admin_token):
    """A rule enforced everywhere refuses no move unless it asks to, even where the baseline policy runs the check there."""
    s = ExceptionScenario(client, admin_token, "Move Policy Org")
    saved = client.put(
        f"/api/v1/projects/{s.project['id']}/modules/traceability/baseline-policy", headers=auth_headers(s.world.token),
        json={
            "applies_to_stage": False, "applies_to_manual": False, "applies_to_moves": True, "approval_checks": "off",
            "notify_managers": True, "checks": ["traceability:traceability_rules"], "required_fields": [],
        },
    )
    assert saved.status_code == 200, saved.text
    approved = client.post(
        f"/api/v1/projects/{s.project['id']}/requirements/{s.requirement}/approve", json={}, headers=auth_headers(s.world.token),
    )
    assert approved.status_code == 200, approved.text


def test_an_approved_exception_lifts_the_refusal(client, admin_token):
    s = ExceptionScenario(client, admin_token, "Move Exception Org")
    changed = client.patch(
        _project_url(s.project["id"], f"/{s.rule['id']}"), json={"refuse_move": True}, headers=auth_headers(s.world.token),
    )
    assert changed.status_code == 200, changed.text
    approve = f"/api/v1/projects/{s.project['id']}/requirements/{s.requirement}/approve"
    assert client.post(approve, json={}, headers=auth_headers(s.world.token)).status_code == 409
    s.act(s.request(), "approve")
    assert client.post(approve, json={}, headers=auth_headers(s.world.token)).status_code == 200


def test_save_and_activate_is_refused_and_stores_nothing(client, admin_token):
    world = _world(client, admin_token, "Move Activate Org")
    world.enable("stakeholders")
    project = world.project()
    _add_rule(client, world.token, project["id"], _body(
        "Personas link", source="persona", level="required", requires=_leaf(), refuse_move=True, refuse_move_states=["active"],
    ))
    url = f"/api/v1/projects/{project['id']}/modules/stakeholders/personas"
    refused = client.post(url, json={"name": "Operator", "activate": True}, headers=auth_headers(world.token))
    assert refused.status_code == 409, refused.text
    assert client.get(url, headers=auth_headers(world.token)).json() == []
    assert client.post(url, json={"name": "Operator"}, headers=auth_headers(world.token)).status_code == 201


def test_a_stage_baseline_judges_every_requirement_it_approves(client, admin_token):
    s = ExceptionScenario(client, admin_token, "Move Stage Org")
    client.patch(_project_url(s.project["id"], f"/{s.rule['id']}"), json={"refuse_move": True}, headers=auth_headers(s.world.token))
    second = s.world.requirement(s.project, "Also unlinked")
    locked = _lock(client, s.world.token, s.project["id"])
    assert locked.status_code == 409, locked.text
    assert {f["artefact_id"] for f in locked.json()["detail"]["failures"]} == {str(s.requirement), str(second)}


def test_the_option_is_validated_against_the_types_states(client, admin_token):
    world = _world(client, admin_token, "Move Validation Org")
    world.enable("context_strategy")
    project = world.project()
    bad = _add_rule(client, world.token, project["id"], _needs_decision(requires=_leaf(), refuse_move_states=["abandoned"]), status=422)
    assert "The statuses it can check are: investigating, completed." in bad["detail"]
    _add_rule(client, world.token, project["id"], _body("Act", source="requirement_action", refuse_move=True), status=422)
    every = _add_rule(client, world.token, project["id"], _needs_decision(requires=_leaf(), refuse_move_states=[]))
    assert every["refuse_move_states"] is None
    url = _project_url(project["id"], f"/{every['id']}")
    chosen = client.patch(url, json={"refuse_move_states": ["completed"]}, headers=auth_headers(world.token)).json()
    assert chosen["refuse_move"] is True and chosen["refuse_move_states"] == ["completed"]
    # The states belong to the record type, so a change of type that leaves them behind is refused.
    assert client.patch(url, json={"source_type": REQ}, headers=auth_headers(world.token)).status_code == 422
    off = client.patch(url, json={"refuse_move": False}, headers=auth_headers(world.token)).json()
    assert off["refuse_move"] is False and off["refuse_move_states"] is None


def test_the_options_offer_the_states_a_move_enters_and_the_record_status_names_them(client, admin_token):
    q = Questions(client, admin_token, "Move Options Org")
    options = client.get(_project_url(q.project["id"], "/options"), headers=q.headers).json()
    states = {t["artefact_type"]: t["move_states"] for t in options["types"]}
    assert [s["value"] for s in states[QUESTION]] == ["investigating", "completed"]
    assert all(s["label"] and s["label"] != s["value"] for s in states[QUESTION])
    assert states["requirement_action"] == []

    _add_rule(client, q.world.token, q.project["id"], _needs_decision(applies_when=None, refuse_move_states=["completed"]))
    shown = client.get(
        f"/api/v1/projects/{q.project['id']}/modules/traceability/status/{QUESTION}/{q.question['id']}", headers=q.headers,
    ).json()["rules"][0]
    assert shown["refuses_moves"] is True and shown["refuse_move_states"] == ["Completed"]
    assert shown["not_enforced_reason"] is None


def test_the_change_is_audited_and_travels_with_the_profile(client, admin_token):
    world: World = _world(client, admin_token, "Move Bundle Org")
    world.enable("context_strategy")
    profile = _create(client, world.token, world.org["id"], "Source")
    body = _needs_decision(refuse_move_states=["completed"])
    rule = _add_profile_rule(client, world.token, world.org["id"], profile["id"], body)
    created = _audit(rule["id"])[0].detail
    assert created is not None and "refuse_move_states" in str(created)

    copy = _create(client, world.token, world.org["id"], "Copy")
    warnings: list[str] = []
    with SessionLocal() as db:
        rows = rules.export_rows(db, uuid.UUID(profile["id"]))
        assert rows[0]["refuse_move"] is True and rows[0]["refuse_move_states"] == ["completed"]
        rules.import_rows(db, uuid.UUID(copy["id"]), rows, warnings.append)
        older = {k: v for k, v in rows[0].items() if not k.startswith("refuse_move")} | {"name": "Older"}
        rules.import_rows(db, uuid.UUID(copy["id"]), [older], warnings.append)
        db.flush()
        held = {r.name: r for r in rules.profile_rules(db, must_get(db, GovernanceProfile, uuid.UUID(copy["id"])).id)}
        assert held["Completed questions have a decision"].refuse_move_states == ["completed"]
        assert held["Older"].refuse_move is False, "a file written before the option existed refuses no move"
        db.rollback()
    assert warnings == []


def test_a_project_without_such_a_rule_pays_no_extra_statement_for_a_move(client, admin_token):
    """The question whether a rule refuses moves is part of the one statement the baseline policy already asks."""
    q = Questions(client, admin_token, "Move Cost Org")
    with SessionLocal() as db:
        project_id = must_get(db, Project, uuid.UUID(q.project["id"])).id
        with _Statements() as counted:
            assert baseline_policy.may_apply(db, project_id, "move") is False
        assert counted.count == 1
    _add_rule(client, q.world.token, q.project["id"], _needs_decision())
    with SessionLocal() as db:
        assert baseline_policy.may_apply(db, project_id, "move") is True
    assert _rules(client, q.world.token, q.project["id"])[0]["refuse_move"] is True
