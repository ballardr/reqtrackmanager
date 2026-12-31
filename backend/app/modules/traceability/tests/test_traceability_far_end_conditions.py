"""Tests for the conditions a link requirement may put on the record at the other end of a link: who owns it
(`owner_scope`) and whether it has passed its approval (`approval`), the set an approval or baseline approves counting as
approved, and the points a rule is enforced at (`enforce_at`)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Literal

from sqlalchemy import select, update

from app.database import SessionLocal
from app.models.project import Project
from app.modules.context_strategy.enums import StrategyStatus
from app.modules.context_strategy.models import StrategyVersion
from app.modules.context_strategy.tests.test_context_strategy_api import _create_org_strategy, _create_project_strategy
from app.modules.seams import BaselineCheckContext
from app.modules.traceability import baseline_checks, rule_evaluation, rule_tree, rules
from app.modules.traceability.enums import EnforcementPoint, TraceabilityState
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.modules.traceability.status import points_of, record_statuses
from app.modules.traceability.tests.test_traceability_rules import (
    Scenario,
    _add_rule,
    _body,
    _group,
    _leaf,
    _project_url,
)
from tests.conftest import auth_headers
from tests.db_helpers import must_get
from tests.link_world import ACTION, REQ

STRATEGY = "strategy"


def _scenario(client, admin_token, name="Far End Org") -> Scenario:
    scenario = Scenario(client, admin_token, name)
    scenario.world.enable("context_strategy")
    return scenario


def _approve(scenario: Scenario, requirement: uuid.UUID) -> None:
    resp = scenario.client.post(
        f"/api/v1/projects/{scenario.project['id']}/requirements/{requirement}/approve", json={}, headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == 200, resp.text


def _strategy(scenario: Scenario, *, scope: str, status: StrategyStatus = StrategyStatus.DRAFT) -> uuid.UUID:
    token, org_id = scenario.world.token, scenario.world.org["id"]
    made = (
        _create_org_strategy(scenario.client, token, org_id) if scope == "organisation"
        else _create_project_strategy(scenario.client, token, scenario.project["id"])
    )
    strategy_id = uuid.UUID(made["id"])
    if status != StrategyStatus.DRAFT:
        with SessionLocal() as db:
            db.execute(update(StrategyVersion).where(
                StrategyVersion.strategy_id == strategy_id, StrategyVersion.valid_to.is_(None),
            ).values(status=status))
            db.commit()
    return strategy_id


def _targets(*targets: dict) -> dict:
    return {"op": "link", "targets": list(targets), "link_types": {"mode": "any"}, "direction": "outgoing"}


def _evaluate(scenario: Scenario, rule: dict, **extra):
    """The rule's evaluation for the scenario's project, read from the database like a baseline check does."""
    with SessionLocal() as db:
        row = must_get(db, GovernanceTraceabilityRule, uuid.UUID(rule["id"]))
        project = must_get(db, Project, uuid.UUID(scenario.project["id"]))
        return rules.evaluate(db, project, row, view=None, **extra)


def _leaf_counts(result) -> dict[uuid.UUID, int]:
    return {r.record_id: r.leaves[0].count for r in result.in_scope}


# --- approval of the record at the other end ---------------------------------------------------------------------------


def test_an_approval_condition_counts_only_the_records_that_have_passed_approval(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    source = scenario.requirement("Project Requirement", "Source")
    approved, draft = scenario.requirement("Stakeholder Requirement", "Approved"), scenario.requirement("Stakeholder Requirement", "Draft")
    _approve(scenario, approved)
    for other in (approved, draft):
        scenario.world.link((REQ, source), (REQ, other), scenario.derives)

    def count(approval: str) -> int:
        rule = _add_rule(client, token, pid, _body(
            f"Count {approval}", subtype="Project Requirement", requires=_targets({"artefact_type": REQ, "approval": approval}),
        ))
        return _leaf_counts(_evaluate(scenario, rule))[source]

    assert (count("any"), count("approved"), count("not_approved")) == (2, 1, 1)


class _Unscanned(list):
    """Ids that fail when searched one at a time: a scan per link makes a whole-project check quadratic."""

    def __contains__(self, item: object) -> bool:
        raise AssertionError("the ids that count as approved were scanned")


def test_the_records_that_count_as_approved_are_looked_up_and_never_scanned(client, admin_token):
    scenario = _scenario(client, admin_token)
    source, other = scenario.requirement("Project Requirement", "Source"), scenario.requirement("Stakeholder Requirement", "Draft")
    scenario.world.link((REQ, source), (REQ, other), scenario.derives)
    rule = _add_rule(client, scenario.world.token, scenario.project["id"], _body(
        "Approved", subtype="Project Requirement", requires=_targets({"artefact_type": REQ, "approval": "approved"}),
    ))

    assert _leaf_counts(_evaluate(scenario, rule, assume_approved={REQ: _Unscanned([source, other])}))[source] == 1


def test_every_linked_record_approved_is_a_not_approved_leaf_with_a_maximum_of_zero(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    source = scenario.requirement("Project Requirement", "Source")
    rule = _add_rule(client, token, pid, _body(
        "All approved", subtype="Project Requirement", level="required",
        requires={**_targets({"artefact_type": REQ, "approval": "not_approved"}), "min": 0, "max": 0},
    ))
    other = scenario.requirement("Stakeholder Requirement", "Other")
    scenario.world.link((REQ, source), (REQ, other), scenario.derives)
    assert _evaluate(scenario, rule).count(TraceabilityState.UNMET) == 1
    _approve(scenario, other)
    assert _evaluate(scenario, rule).count(TraceabilityState.MET) == 1


def test_a_record_whose_only_state_is_active_counts_as_approved_and_never_as_not_approved(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    source = scenario.requirement("Project Requirement", "Source")
    action = scenario.world.action(scenario.project)
    scenario.world.link((REQ, source), (ACTION, action), scenario.derives)

    def count(approval: str) -> int:
        rule = _add_rule(client, token, pid, _body(
            f"Action {approval}", subtype="Project Requirement", requires={
                **_targets({"artefact_type": ACTION, "approval": approval}), "min": 0, "max": 5,
            },
        ))
        return _leaf_counts(_evaluate(scenario, rule)).get(source, 0)

    assert (count("any"), count("approved"), count("not_approved")) == (1, 1, 0)


def test_a_strategy_that_has_left_force_is_not_approved(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    source = scenario.requirement("Project Requirement", "Source")
    strategies = {
        status: _strategy(scenario, scope="project", status=status)
        for status in (StrategyStatus.DRAFT, StrategyStatus.UNDER_REVIEW, StrategyStatus.ACTIVE, StrategyStatus.WITHDRAWN)
    }
    for strategy_id in strategies.values():
        scenario.world.link((REQ, source), (STRATEGY, strategy_id), scenario.derives)
    approved = _add_rule(client, token, pid, _body(
        "In force", subtype="Project Requirement", requires={**_targets({"artefact_type": STRATEGY, "approval": "approved"}), "max": 5},
    ))
    not_approved = _add_rule(client, token, pid, _body(
        "Not in force", subtype="Project Requirement",
        requires={**_targets({"artefact_type": STRATEGY, "approval": "not_approved"}), "max": 5},
    ))
    assert _leaf_counts(_evaluate(scenario, approved))[source] == 1
    assert _leaf_counts(_evaluate(scenario, not_approved))[source] == 3


# --- who owns the record at the other end ------------------------------------------------------------------------------


def test_an_owner_condition_tells_an_organisation_strategy_from_a_project_strategy(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    uses_org, uses_project = (scenario.requirement("Project Requirement", n) for n in ("Org", "Project"))
    organisation, project = _strategy(scenario, scope="organisation"), _strategy(scenario, scope="project")
    scenario.world.link((REQ, uses_org), (STRATEGY, organisation), scenario.derives)
    scenario.world.link((REQ, uses_project), (STRATEGY, project), scenario.derives)
    rule = _add_rule(client, token, pid, _body(
        "Organisation strategy only", subtype="Project Requirement", level="required", requires=_group(
            "all",
            {**_targets({"artefact_type": STRATEGY, "owner_scope": "organisation"}), "min": 1},
            {**_targets({"artefact_type": STRATEGY, "owner_scope": "project"}), "min": 0, "max": 0},
        ),
    ))
    result = _evaluate(scenario, rule)
    states = {r.record_id: r.state for r in result.in_scope}
    assert states[uses_org] == TraceabilityState.MET
    assert states[uses_project] == TraceabilityState.UNMET
    assert [leaf.count for r in result.in_scope if r.record_id == uses_project for leaf in r.leaves] == [0, 1]


def test_a_leaf_names_its_conditions_in_the_status_view(client, admin_token):
    leaf = rule_tree.parse_requires(_targets(
        {"artefact_type": STRATEGY, "owner_scope": "organisation", "approval": "approved"},
    ))
    assert isinstance(leaf, rule_tree.LinkLeaf)
    assert rule_evaluation.leaf_label(leaf) == "Links to approved organisation Strategy"


# --- a set that is approved together ------------------------------------------------------------------------------------


def test_the_records_being_approved_together_count_as_approved(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    first, second = (scenario.requirement("Project Requirement", n) for n in ("First", "Second"))
    scenario.world.link((REQ, first), (REQ, second), scenario.derives)
    scenario.world.link((REQ, second), (REQ, first), scenario.derives)
    rule = _add_rule(client, token, pid, _body(
        "Approved links only", subtype="Project Requirement", level="required",
        requires={**_targets({"artefact_type": REQ, "approval": "not_approved"}), "min": 0, "max": 0},
    ))
    assert _evaluate(scenario, rule).count(TraceabilityState.UNMET) == 2
    assert _evaluate(scenario, rule, assume_approved={REQ: [first, second]}).count(TraceabilityState.MET) == 2
    assert _evaluate(scenario, rule, assume_approved={REQ: [second]}).count(TraceabilityState.UNMET) == 1


# --- where a rule is enforced ------------------------------------------------------------------------------------------


def _failures(
    scenario: Scenario, kind: Literal["stage", "manual", "approval", "move"], ids: Mapping[str, Sequence[uuid.UUID]],
    *, automated: bool = False,
):
    with SessionLocal() as db:
        context = BaselineCheckContext(project_id=uuid.UUID(scenario.project["id"]), kind=kind, actor_id=None, automated=automated)
        return baseline_checks.check_traceability_rules(db, context, dict(ids))


def _required_rule(scenario: Scenario, enforce_at):
    token, pid = scenario.world.token, scenario.project["id"]
    body = _body(
        f"Enforced {enforce_at}", subtype="Project Requirement", level="required", requires=_leaf(subtype="Stakeholder Requirement"),
    )
    if enforce_at is not None:
        body["enforce_at"] = enforce_at
    return _add_rule(scenario.client, token, pid, body)


def test_a_rule_is_judged_only_at_the_points_it_is_enforced_at(client, admin_token):
    scenario = _scenario(client, admin_token)
    source = scenario.requirement("Project Requirement", "Unlinked")
    rule = _required_rule(scenario, ["manual_approval"])
    assert rule["enforce_at"] == ["manual_approval"]
    ids = {REQ: [source]}
    assert len(_failures(scenario, "approval", ids)) == 1
    assert _failures(scenario, "stage", ids) == []
    assert _failures(scenario, "manual", ids) == []
    assert _failures(scenario, "stage", ids, automated=True) == []


def test_an_automated_stage_baseline_runs_the_rules_of_both_its_points(client, admin_token):
    scenario = _scenario(client, admin_token)
    source = scenario.requirement("Project Requirement", "Unlinked")
    _required_rule(scenario, ["automated_approval"])
    assert _failures(scenario, "stage", {REQ: [source]}) == []
    assert len(_failures(scenario, "stage", {REQ: [source]}, automated=True)) == 1
    assert points_of("stage", automated=True) == {EnforcementPoint.STAGE_BASELINE, EnforcementPoint.AUTOMATED_APPROVAL}
    assert points_of("move") == frozenset()


def test_a_rule_that_names_no_points_is_judged_at_every_one(client, admin_token):
    scenario = _scenario(client, admin_token)
    source = scenario.requirement("Project Requirement", "Unlinked")
    rule = _required_rule(scenario, None)
    assert rule["enforce_at"] is None
    for kind in ("approval", "stage", "manual"):
        assert len(_failures(scenario, kind, {REQ: [source]})) == 1, kind
    unset = _required_rule(scenario, [])
    assert unset["enforce_at"] is None


def test_an_unknown_enforcement_point_is_refused_and_a_change_may_clear_the_points(client, admin_token):
    scenario = _scenario(client, admin_token)
    token, pid = scenario.world.token, scenario.project["id"]
    bad = client.post(_project_url(pid), json={**_body("Bad"), "enforce_at": ["on_tuesdays"]}, headers=auth_headers(token))
    assert bad.status_code == 422, bad.text
    rule = _required_rule(scenario, ["stage_baseline", "manual_baseline", "stage_baseline"])
    assert rule["enforce_at"] == ["stage_baseline", "manual_baseline"]
    changed = client.patch(_project_url(pid, f"/{rule['id']}"), json={"enforce_at": ["manual_approval"]}, headers=auth_headers(token))
    assert changed.status_code == 200 and changed.json()["enforce_at"] == ["manual_approval"]
    cleared = client.patch(_project_url(pid, f"/{rule['id']}"), json={"enforce_at": None}, headers=auth_headers(token))
    assert cleared.status_code == 200 and cleared.json()["enforce_at"] is None
    kept = client.patch(_project_url(pid, f"/{rule['id']}"), json={"description": "Why"}, headers=auth_headers(token))
    assert kept.json()["enforce_at"] is None


def test_the_status_view_still_reports_a_rule_enforced_only_at_other_points(client, admin_token):
    scenario = _scenario(client, admin_token)
    source = scenario.requirement("Project Requirement", "Unlinked")
    _required_rule(scenario, ["manual_approval"])
    with SessionLocal() as db:
        project = must_get(db, Project, uuid.UUID(scenario.project["id"]))
        everything = record_statuses(db, project, REQ, [source], viewer_id=None)
        at_stage = record_statuses(db, project, REQ, [source], viewer_id=None, at=points_of("stage"))
        at_approval = record_statuses(db, project, REQ, [source], viewer_id=None, at=points_of("approval"))
    assert len(everything.records[source].rules) == 1
    assert at_stage.records[source].rules == ()
    assert len(at_approval.records[source].rules) == 1


def test_a_mutual_link_between_drafts_is_refused_for_one_approval_and_passes_when_the_pair_is_approved_together(client, admin_token):
    scenario = _scenario(client, admin_token)
    first, second = (scenario.requirement("Project Requirement", n) for n in ("First", "Second"))
    scenario.world.link((REQ, first), (REQ, second), scenario.derives)
    scenario.world.link((REQ, second), (REQ, first), scenario.derives)
    token, pid = scenario.world.token, scenario.project["id"]
    _add_rule(client, token, pid, _body(
        "Approved links only", subtype="Project Requirement", level="required", enforce_at=["manual_approval", "stage_baseline"],
        requires={**_targets({"artefact_type": REQ, "approval": "not_approved"}), "min": 0, "max": 0},
    ))
    assert len(_failures(scenario, "approval", {REQ: [first]})) == 1
    assert _failures(scenario, "stage", {REQ: [first, second]}) == []
    with SessionLocal() as db:
        assert db.scalar(select(GovernanceTraceabilityRule.enforce_at).where(GovernanceTraceabilityRule.name == "Approved links only")) == [
            "stage_baseline", "manual_approval",
        ]


# --- the conditions and the points travel with the rule ----------------------------------------------------------------


def test_the_far_end_conditions_and_the_points_travel_in_a_project_bundle(client, admin_token):
    scenario = _scenario(client, admin_token, "Far End Bundle Org")
    token, pid = scenario.world.token, scenario.project["id"]
    _add_rule(client, token, pid, _body(
        "Approved organisation strategy", subtype="Project Requirement", level="required", enforce_at=["manual_approval"],
        requires=_targets({"artefact_type": STRATEGY, "owner_scope": "organisation", "approval": "approved"}),
    ))
    exported = client.get(f"/api/v1/projects/{pid}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": scenario.world.org["id"], "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    listed = client.get(_project_url(imported.json()["project"]["id"]), headers=auth_headers(token)).json()["rules"]
    copied = next(r for r in listed if r["name"] == "Approved organisation strategy")
    assert copied["enforce_at"] == ["manual_approval"]
    assert copied["requires"]["targets"] == [
        {"artefact_type": STRATEGY, "subtype": None, "owner_scope": "organisation", "approval": "approved"},
    ]


def test_a_rule_without_points_or_conditions_exports_and_imports_unchanged(client, admin_token):
    scenario = _scenario(client, admin_token, "Far End Plain Org")
    token, pid = scenario.world.token, scenario.project["id"]
    _add_rule(client, token, pid, _body("Plain", subtype="Project Requirement", requires=_leaf(subtype="Stakeholder Requirement")))
    with SessionLocal() as db:
        project = must_get(db, Project, uuid.UUID(pid))
        rows = rules.export_project_rows(db, project)
        assert rows[0]["enforce_at"] is None
        assert rows[0]["requires"]["targets"] == [{"artefact_type": REQ, "subtype": "Stakeholder Requirement"}]


def test_the_statements_of_an_evaluation_with_far_end_conditions_do_not_grow_with_the_records(client, admin_token):
    from sqlalchemy import event

    from app.database import engine

    scenario = _scenario(client, admin_token, "Far End Flat Org")
    token, pid = scenario.world.token, scenario.project["id"]
    rule = _add_rule(client, token, pid, _body(
        "Flat", subtype="Project Requirement", level="required", requires=_group(
            "all",
            {**_targets({"artefact_type": REQ, "approval": "not_approved"}), "min": 0, "max": 0},
            {**_targets({"artefact_type": STRATEGY, "owner_scope": "organisation", "approval": "approved"}), "min": 0, "max": 9},
        ),
    ))
    organisation = _strategy(scenario, scope="organisation")

    def add(count: int) -> None:
        for _ in range(count):
            source = scenario.requirement("Project Requirement", f"P{uuid.uuid4().hex[:6]}")
            other = scenario.requirement("Stakeholder Requirement", f"S{uuid.uuid4().hex[:6]}")
            scenario.world.link((REQ, source), (REQ, other), scenario.derives)
            scenario.world.link((REQ, source), (STRATEGY, organisation), scenario.derives)

    def statements() -> int:
        seen: list[str] = []
        listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            _evaluate(scenario, rule)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    add(3)
    few = statements()
    add(10)
    assert statements() == few
