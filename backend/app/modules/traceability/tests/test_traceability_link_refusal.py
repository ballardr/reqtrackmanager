"""Tests for refusing a link that breaks a Required traceability rule when the link is made (`link_guard`,
`GovernanceSeam.LINK`, `services.link_gate`): the per-rule option, which links count, exceptions, both ends of a link, the
all-or-nothing bulk endpoint and the defaults that keep an existing rule's behaviour."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select

from app.config import get_settings
from app.database import SessionLocal
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.modules.traceability import link_guard, rules
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.modules.traceability.tests.test_traceability_exceptions import Scenario as ExceptionScenario
from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body, _group, _leaf, _project_url
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from tests.conftest import auth_headers
from tests.db_helpers import must_get
from tests.link_world import REQ

PROJECT_REQUIREMENT = "Project Requirement"
STAKEHOLDER_REQUIREMENT = "Stakeholder Requirement"


def _project(db, project_id: str) -> Project:
    return must_get(db, Project, uuid.UUID(project_id))


def _at_most_one(**extra) -> dict:
    """A requirement of a Project Requirement: one Stakeholder Requirement, no more."""
    return _body(
        extra.pop("name", "At most one"), subtype=PROJECT_REQUIREMENT, level=extra.pop("level", "required"),
        requires=_leaf(subtype=STAKEHOLDER_REQUIREMENT, **{"min": 0, "max": 1}), **extra,
    )


def _post_link(s: Scenario, source: uuid.UUID, target: uuid.UUID, link_type: uuid.UUID, status: int = 201):
    resp = s.client.post(
        f"/api/v1/projects/{s.project['id']}/artefacts/{REQ}/{source}/links",
        json={"link_type_id": str(link_type), "direction": "outgoing", "other_type": REQ, "other_id": str(target)},
        headers=auth_headers(s.world.token),
    )
    assert resp.status_code == status, resp.text
    return resp


def _links_from(source: uuid.UUID) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(ArtefactLink).where(ArtefactLink.source_id == source)) or 0


def _scenario(client, admin_token, name: str, rule: dict | None = None):
    s = Scenario(client, admin_token, name)
    created = _add_rule(client, s.world.token, s.project["id"], rule or _at_most_one())
    project_requirement = s.requirement(PROJECT_REQUIREMENT, "P1")
    first = s.requirement(STAKEHOLDER_REQUIREMENT, "S1")
    second = s.requirement(STAKEHOLDER_REQUIREMENT, "S2")
    return s, created, project_requirement, first, second


def _patch_rule(s: Scenario, rule: dict, body: dict) -> dict:
    resp = s.client.patch(_project_url(s.project["id"], f"/{rule['id']}"), json=body, headers=auth_headers(s.world.token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_a_refusal_writes_one_log_line_of_keys_and_counts_unless_it_is_switched_off(client, admin_token, caplog, monkeypatch):
    s, rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Log Org")
    _post_link(s, p1, s1, s.derives)
    with caplog.at_level(logging.INFO, logger="app.services.link_gate"):
        _post_link(s, p1, s2, s.derives, status=409)
    lines = [r.getMessage() for r in caplog.records if r.name == "app.services.link_gate"]
    assert len(lines) == 1
    assert f"rule={rule['id']}" in lines[0] and "count=2" in lines[0] and "maximum=1" in lines[0]
    assert "S2" not in lines[0] and "At most one" not in lines[0]
    caplog.clear()
    monkeypatch.setenv("LINK_REFUSAL_LOG_ENABLED", "false")
    get_settings.cache_clear()
    try:
        with caplog.at_level(logging.INFO, logger="app.services.link_gate"):
            _post_link(s, p1, s2, s.derives, status=409)
        assert [r for r in caplog.records if r.name == "app.services.link_gate"] == []
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_a_link_past_a_required_maximum_is_refused_and_leaves_nothing_behind(client, admin_token):
    s, rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Link Org")
    assert rule["refuse_link"] is True
    _post_link(s, p1, s1, s.derives)
    refused = _post_link(s, p1, s2, s.derives, status=409)
    detail = refused.json()["detail"]["message"]
    assert 'traceability rule "At most one"' in detail and "allows at most 1" in detail and "would make 2" in detail
    assert "S2" not in detail and "P1" not in detail, "the sentence names the rule; the records travel beside it"
    assert _links_from(p1) == 1
    # The refusal left the request usable, and the same record by a second link type adds no record to the count.
    _post_link(s, p1, s1, s.relates)
    assert _links_from(p1) == 2


def test_a_rule_with_no_maximum_is_never_asked_about_a_link(client, admin_token):
    minimum = _body("At least two", subtype=PROJECT_REQUIREMENT, level="required", requires=_leaf(subtype=STAKEHOLDER_REQUIREMENT, min=2))
    s, rule, p1, s1, _s2 = _scenario(client, admin_token, "Refuse Minimum Org", minimum)
    assert rule["refuse_link"] is True
    with SessionLocal() as db:
        assert link_guard.may_apply(db, uuid.UUID(s.project["id"]), "link") is False
    _post_link(s, p1, s1, s.derives)
    nested = _body("Nested limit", subtype=PROJECT_REQUIREMENT, level="required", requires=_group(
        "any", _leaf(subtype=STAKEHOLDER_REQUIREMENT, min=2), _leaf(subtype=STAKEHOLDER_REQUIREMENT, **{"min": 0, "max": 1}),
    ))
    _add_rule(client, s.world.token, s.project["id"], nested)
    with SessionLocal() as db:
        assert link_guard.may_apply(db, uuid.UUID(s.project["id"]), "link") is True


def test_the_option_and_the_level_decide_whether_a_link_is_refused(client, admin_token):
    s, rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Option Org")
    _post_link(s, p1, s1, s.derives)
    _patch_rule(s, rule, {"refuse_link": False})
    _post_link(s, p1, s2, s.derives)
    for level in ("informational", "warning"):
        s3 = s.requirement(STAKEHOLDER_REQUIREMENT, f"S-{level}")
        _patch_rule(s, rule, {"refuse_link": True, "level": level})
        _post_link(s, p1, s3, s.derives)
    _patch_rule(s, rule, {"level": "required", "enabled": False})
    _post_link(s, p1, s.requirement(STAKEHOLDER_REQUIREMENT, "S-disabled"), s.derives)
    _patch_rule(s, rule, {"enabled": True})
    _post_link(s, p1, s.requirement(STAKEHOLDER_REQUIREMENT, "S-refused"), s.derives, status=409)


def test_a_link_that_adds_no_record_to_the_count_or_is_out_of_scope_is_allowed(client, admin_token):
    s, _rule, p1, s1, _s2 = _scenario(client, admin_token, "Refuse Count Org")
    _post_link(s, p1, s1, s.derives)
    _post_link(s, p1, s1, s.relates)
    business = s.requirement("Business Requirement", "B1")
    _post_link(s, p1, business, s.derives)
    other = s.requirement(PROJECT_REQUIREMENT, "P2")
    _post_link(s, other, s1, s.derives)
    stakeholder = s.requirement(STAKEHOLDER_REQUIREMENT, "S3")
    _post_link(s, stakeholder, s1, s.derives)
    _post_link(s, stakeholder, s.requirement(STAKEHOLDER_REQUIREMENT, "S4"), s.derives)


def test_a_rule_enforced_only_at_approvals_refuses_a_link_only_on_an_approved_record(client, admin_token):
    s, rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Approval Org")
    _patch_rule(s, rule, {"enforce_at": ["manual_approval", "automated_approval"]})
    _post_link(s, p1, s1, s.derives)
    _post_link(s, p1, s2, s.derives)
    assert _links_from(p1) == 2
    approved = s.requirement(PROJECT_REQUIREMENT, "P2")
    _post_link(s, approved, s1, s.derives)
    resp = s.client.post(
        f"/api/v1/projects/{s.project['id']}/requirements/{approved}/approve", json={}, headers=auth_headers(s.world.token),
    )
    assert resp.status_code == 200, resp.text
    refused = _post_link(s, approved, s2, s.derives, status=409)
    assert "allows at most 1" in refused.json()["detail"]["message"]
    _patch_rule(s, rule, {"enforce_at": None})
    _post_link(s, p1, s.requirement(STAKEHOLDER_REQUIREMENT, "S3"), s.derives, status=409)


def test_a_records_rule_status_says_whether_a_link_that_breaks_the_rule_is_refused(client, admin_token):
    s, rule, p1, _s1, _s2 = _scenario(client, admin_token, "Refuse Status Org")

    def refuses() -> list[bool]:
        status = s.client.get(
            _project_url(s.project["id"]).removesuffix("/rules") + f"/status/{REQ}/{p1}", headers=auth_headers(s.world.token),
        )
        assert status.status_code == 200, status.text
        return [r["refuses_links"] for r in status.json()["rules"]]

    assert refuses() == [True]
    _patch_rule(s, rule, {"refuse_link": False})
    assert refuses() == [False]
    _patch_rule(s, rule, {"refuse_link": True, "level": "warning"})
    assert refuses() == [False]


def test_the_record_at_the_other_end_of_the_link_is_judged_by_its_own_rules(client, admin_token):
    incoming_rule = _body(
        "One derived requirement", subtype=STAKEHOLDER_REQUIREMENT, level="required",
        requires=_leaf(subtype=PROJECT_REQUIREMENT, **{"min": 0, "max": 1, "direction": "incoming"}),
    )
    s, _rule, p1, s1, _s2 = _scenario(client, admin_token, "Refuse Far End Org", incoming_rule)
    p2 = s.requirement(PROJECT_REQUIREMENT, "P2")
    _post_link(s, p1, s1, s.derives)
    detail = _post_link(s, p2, s1, s.derives, status=409).json()["detail"]["message"]
    assert 'traceability rule "One derived requirement"' in detail
    assert _links_from(p2) == 0


def test_an_alternative_branch_that_still_holds_means_the_link_is_allowed(client, admin_token):
    either = _body(
        "Either", subtype=PROJECT_REQUIREMENT, level="required", requires=_group(
            "any", _leaf(subtype=STAKEHOLDER_REQUIREMENT, **{"min": 0, "max": 1}), _leaf(subtype="Business Requirement"),
        ),
    )
    s, _rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Branch Org", either)
    _post_link(s, p1, s.requirement("Business Requirement", "B1"), s.derives)
    _post_link(s, p1, s1, s.derives)
    _post_link(s, p1, s2, s.derives)


def test_an_approved_exception_lifts_the_refusal(client, admin_token):
    s = ExceptionScenario(client, admin_token, "Refuse Exception Org")
    token, pid = s.world.token, s.project["id"]
    rule = _add_rule(client, token, pid, _body(
        "Few links", level="required", requires=_leaf(**{"min": 0, "max": 1}),
    ))
    # Two links exist already (made directly), so the record is over the maximum before the exception.
    targets = [s.world.requirement(s.project, f"T{i}") for i in range(3)]
    link_type = s.world.link_type("Derives", "Is source of")
    for target in targets[:2]:
        s.world.link((REQ, s.requirement), (REQ, target), link_type)

    def attempt(status: int) -> None:
        resp = client.post(
            f"/api/v1/projects/{pid}/artefacts/{REQ}/{s.requirement}/links",
            json={"link_type_id": str(link_type), "direction": "outgoing", "other_type": REQ, "other_id": str(targets[2])},
            headers=auth_headers(token),
        )
        assert resp.status_code == status, resp.text

    attempt(409)
    made = s.request(rule_id=rule["id"])
    attempt(409)
    s.act(made, "approve")
    attempt(201)


def test_a_bulk_request_creates_nothing_when_one_link_is_refused(client, admin_token):
    s, _rule, p1, s1, s2 = _scenario(client, admin_token, "Refuse Bulk Org")
    resp = client.post(
        f"/api/v1/projects/{s.project['id']}/artefacts/{REQ}/{p1}/links/bulk",
        json={"links": [
            {"link_type_id": str(s.derives), "direction": "outgoing", "other_type": REQ, "other_id": str(other)}
            for other in (s1, s2)
        ]},
        headers=auth_headers(s.world.token),
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["message"].startswith("Link 2 of 2: The link was refused by the traceability rule")
    assert _links_from(p1) == 0


def test_a_rule_refuses_by_default_and_a_rule_that_existed_before_does_not(client, admin_token):
    s, rule, _p1, _s1, _s2 = _scenario(client, admin_token, "Refuse Default Org")
    assert rule["refuse_link"] is True
    with SessionLocal() as db:
        # A row written without the column (a rule that existed when the option was added) takes the stored default.
        legacy = GovernanceTraceabilityRule(
            project_id=uuid.UUID(s.project["id"]), name="Legacy", source_type=REQ, level="required", requires=rule["requires"],
        )
        db.add(legacy)
        db.flush()
        assert legacy.refuse_link is False
        # An exported rule of an earlier release has no such field and is imported with the option off.
        entry = {"name": "Imported", "source_type": REQ, "level": "required", "requires": rule["requires"]}
        warnings: list[str] = []
        rules._import_rule(
            db, entry, organization_id=uuid.UUID(s.world.org["id"]), profile=None,
            project=_project(db, s.project["id"]), warn=warnings.append,
        )
        imported = db.scalar(select(GovernanceTraceabilityRule).where(GovernanceTraceabilityRule.name == "Imported"))
        assert warnings == [] and imported is not None and imported.refuse_link is False
        exported = rules._export_rule(imported, {})
        assert exported["refuse_link"] is False
        db.rollback()


def test_the_guard_is_consulted_only_where_a_rule_could_refuse(client, admin_token):
    s, rule, _p1, _s1, _s2 = _scenario(client, admin_token, "Refuse Gate Org")
    project_id = uuid.UUID(s.project["id"])
    with SessionLocal() as db:
        assert link_guard.may_apply(db, project_id, "link") is True
        assert link_guard.may_apply(db, project_id, "other") is True
    _patch_rule(s, rule, {"refuse_link": False})
    with SessionLocal() as db:
        # `lookup_memo` keeps an answer for one request scope; a new session is a new scope.
        assert link_guard.may_apply(db, project_id, "link") is False


def test_the_cost_of_a_link_write_does_not_grow_with_the_links_a_record_has(client, admin_token):
    rule = _body(
        "Many allowed", subtype=PROJECT_REQUIREMENT, level="required",
        requires=_leaf(subtype=STAKEHOLDER_REQUIREMENT, **{"min": 0, "max": 50}),
    )
    s, _rule, p1, s1, _s2 = _scenario(client, admin_token, "Refuse Cost Org", rule)

    def statements_for(target: uuid.UUID) -> int:
        with _Statements() as counted:
            _post_link(s, p1, target, s.derives)
        return counted.count

    first = statements_for(s1)
    for index in range(5):
        statements_for(s.requirement(STAKEHOLDER_REQUIREMENT, f"Filler {index}"))
    later = statements_for(s.requirement(STAKEHOLDER_REQUIREMENT, "Later"))
    assert later <= first + 4, (first, later)
    assert later < 200, later
