"""Tests for what a traceability rule needs of a project (`modules.traceability.rule_needs`, `configuration_policy`): what a
rule requires and what it only recommends, that a Blocking rule switches on and keeps the module, the part and the sub-type
it names, that nested projects follow, what refuses a change, the `type` configuration requirement, and what stays
untouched (a Warning rule, a hidden rule, the rules part off, a module the organisation does not have).

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.project import Project
from app.modules import registry
from app.modules.traceability import configuration_policy
from app.modules.traceability.rule_needs import needs_of
from app.modules.traceability.tests.test_configuration_requirements import (
    _get_project,
    _profile_url,
    _set_profile,
    _set_project,
    _switch_project_module,
)
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_traceability_rules import (
    REQ,
    _add_profile_rule,
    _add_rule,
    _body,
    _cond,
    _group,
    _leaf,
    _part,
    _project_url,
    _world,
)
from app.services import record_subtypes
from tests.conftest import auth_headers
from tests.db_helpers import must_get
from tests.link_world import World

STAKEHOLDERS = "stakeholders"
CONTEXT = "context_strategy"


def _rule(**values) -> Any:
    """A stored rule's columns as `needs_of` reads them."""
    fields = {"source_type": REQ, "source_subtype": None, "applies_when": None, "requires": _leaf(), "level": "required", **values}
    return cast(Any, SimpleNamespace(**fields))


def _offer(world: World, *keys: str) -> None:
    """The organisation has the modules, off in its projects until one is asked for."""
    for key in keys:
        resp = world.client.put(
            f"/api/v1/orgs/{world.org['id']}/modules/{key}", json={"enabled": True, "default_project_enabled": False},
            headers=auth_headers(world.token),
        )
        assert resp.status_code == 200, resp.text


def _on(project: dict, module: str, part: str | None = None) -> bool:
    with SessionLocal() as db:
        project_id = uuid.UUID(project["id"])
        if part is None:
            return registry.is_module_enabled_for_project(db, project_id, module)
        return registry.is_module_subcomponent_enabled(db, project_id, module, part)


def _types(world: World, project: dict) -> list[dict]:
    resp = world.client.get(f"/api/v1/projects/{project['id']}/requirement-types", headers=auth_headers(world.token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _type_names(world: World, project: dict) -> list[str]:
    return [t["name"] for t in _types(world, project) if t["is_enabled"]]


def _type_id(world: World, project: dict, name: str) -> str:
    return next(t["id"] for t in _types(world, project) if t["name"] == name)


def _demands(response: dict, level: str) -> list[tuple[str, list[str]]]:
    return [(d["name"], d["rules"]) for d in response["rule_demands"] if d["level"] == level]


def _applied_events(project: dict) -> list[dict]:
    with SessionLocal() as db:
        return [
            e.detail or {} for e in db.scalars(
                select(AuditEvent).where(
                    AuditEvent.project_id == uuid.UUID(project["id"]), AuditEvent.action == "configuration_applied",
                ).order_by(AuditEvent.created_at, AuditEvent.id)
            )
        ]


# --- what a rule needs ------------------------------------------------------------------------------


@pytest.mark.parametrize(("rule", "required", "also_named"), [
    ({"requires": _leaf("persona")}, {(REQ, None), ("persona", None)}, set()),
    ({"source_subtype": "Goal", "requires": _leaf(REQ, "Vision")}, {(REQ, None), (REQ, "Goal"), (REQ, "Vision")}, set()),
    # Alternatives: a link that accepts several types, and an `any` group.
    (
        {"requires": {"op": "link", "targets": [{"artefact_type": "persona"}, {"artefact_type": "stakeholder"}]}},
        {(REQ, None)}, {("persona", None), ("stakeholder", None)},
    ),
    (
        {"requires": {"op": "link", "targets": [
            {"artefact_type": "decision", "subtype": "A"}, {"artefact_type": "decision", "subtype": "B"},
        ]}},
        {(REQ, None), ("decision", None)}, {("decision", "A"), ("decision", "B")},
    ),
    ({"requires": _group("any", _leaf("persona"), _leaf("risk"))}, {(REQ, None)}, {("persona", None), ("risk", None)}),
    ({"requires": _group("all", _leaf("persona"), _leaf("risk"))}, {(REQ, None), ("persona", None), ("risk", None)}, set()),
    # A link that need not exist, may only leave the project, or only ends at the organisation's records needs nothing here.
    ({"requires": _leaf("risk", min=0, max=3)}, {(REQ, None)}, {("risk", None)}),
    ({"requires": _leaf("risk", projects=["parent_project"])}, {(REQ, None)}, {("risk", None)}),
    ({"requires": _leaf("risk", projects=["this_project", "parent_project"])}, {(REQ, None), ("risk", None)}, set()),
    (
        {"requires": {"op": "link", "targets": [{"artefact_type": "strategy", "owner_scope": "organisation"}]}},
        {(REQ, None)}, {("strategy", None)},
    ),
    # The records a rule covers.
    ({"applies_when": _cond("subtype", value="Goal")}, {(REQ, None), (REQ, "Goal")}, set()),
    ({"applies_when": _cond("subtype", "in", ["Goal", "Aim"])}, {(REQ, None)}, {(REQ, "Goal"), (REQ, "Aim")}),
    ({"applies_when": {"op": "not", "child": _cond("subtype", value="Goal")}}, {(REQ, None)}, {(REQ, "Goal")}),
    ({"applies_when": _cond("status", value="draft")}, {(REQ, None)}, set()),
])
def test_what_a_rule_cannot_be_met_without(rule, required, also_named):
    needs = needs_of(_rule(**rule))
    assert needs.required == required
    assert needs.named == required | also_named


def test_a_rule_that_no_longer_parses_needs_nothing():
    needs = needs_of(_rule(requires={"op": "unknown"}))
    assert needs.required == needs.named == frozenset()


# --- a Blocking rule ---------------------------------------------------------------------------------


def test_a_blocking_rule_of_a_profile_switches_on_and_keeps_what_it_needs(client, admin_token):
    world = _world(client, admin_token, "Needs Profile Org")
    _offer(world, STAKEHOLDERS, CONTEXT)
    project = world.project()
    assert not _on(project, STAKEHOLDERS) and "Goal" not in _type_names(world, project)

    profile = _create(client, world.token, world.org["id"], "Baseline set", mode="default")
    rule = _add_profile_rule(client, world.token, world.org["id"], profile["id"], _body(
        "Goals name a persona", source=REQ, subtype="Goal", level="required", requires=_leaf("persona"),
    ))
    assert _on(project, STAKEHOLDERS, "persona") and not _on(project, CONTEXT)
    assert "Goal" in _type_names(world, project)
    assert [(e["key"], e["type"], e["change"]) for e in _applied_events(project)] == [(REQ, "Goal", "created")]

    # The profile and the project say what is required and by which rule.
    listed = client.get(_profile_url(world.org["id"], profile["id"]), headers=auth_headers(world.token)).json()
    assert _demands(listed, "required") == [
        ("Stakeholders & Personas: Personas", ["Goals name a persona"]), ("Requirement: Goal", ["Goals name a persona"]),
    ]
    assert _demands(listed, "recommended") == [] and all(d["available"] for d in listed["rule_demands"])
    shown = _get_project(client, world.token, project["id"])
    assert _demands(shown, "required")[0] == ("Stakeholders & Personas: Personas", ["Goals name a persona (Baseline set)"])
    results = {(r["kind"], r["name"]): (r["state"], r["enforcement"], r["sources"]) for r in shown["results"]}
    assert results[("type", "Requirement: Goal")] == (
        "met", "lock", ["Blocking traceability rule: Goals name a persona (Baseline set)"],
    )

    # The project cannot take either away, and is told why.
    modules = client.get(f"/api/v1/projects/{project['id']}/modules", headers=auth_headers(world.token)).json()
    held = next(m for m in modules if m["module_key"] == STAKEHOLDERS)
    assert "Goals name a persona (Baseline set)" in str(held)
    refused = client.put(
        f"/api/v1/projects/{project['id']}/modules/{STAKEHOLDERS}/enablement", json={"enabled": False}, headers=auth_headers(world.token),
    )
    assert refused.status_code == 409, refused.text
    assert "Blocking traceability rule Goals name a persona (Baseline set)" in refused.json()["detail"]
    goal = f"/api/v1/projects/{project['id']}/requirement-types/{_type_id(world, project, 'Goal')}"
    for resp in (
        client.put(goal, json={"name": "Aim"}, headers=auth_headers(world.token)),
        client.put(goal, json={"is_enabled": False}, headers=auth_headers(world.token)),
        client.delete(goal, headers=auth_headers(world.token)),
    ):
        assert resp.status_code == 409, resp.text
        assert "must offer the type Goal" in resp.json()["detail"] and "Goals name a persona (Baseline set)" in resp.json()["detail"]
    assert client.put(goal, json={"display_order": 9}, headers=auth_headers(world.token)).status_code == 200

    # The needs end with the rule; the sub-type stays, and is the project's to change.
    gone = client.delete(f"{_profile_url(world.org['id'], profile['id']).removesuffix('/configuration')}/rules/{rule['id']}",
                         headers=auth_headers(world.token))
    assert gone.status_code == 204, gone.text
    assert not _on(project, STAKEHOLDERS)
    assert client.delete(goal, headers=auth_headers(world.token)).status_code == 204


@pytest.mark.parametrize("change", [{"level": "warning"}, {"level": "informational"}, {"enabled": False}])
def test_only_an_enabled_blocking_rule_puts_its_needs_into_effect(client, admin_token, change):
    world = _world(client, admin_token, f"Needs Level {uuid.uuid4().hex[:6]} Org")
    _offer(world, STAKEHOLDERS)
    project = world.project()
    body = _body("Goals name a persona", subtype="Goal", requires=_leaf("persona"), **{"level": "required", **change})
    rule = _add_rule(client, world.token, project["id"], body)
    assert not _on(project, STAKEHOLDERS) and "Goal" not in _type_names(world, project)
    shown = _get_project(client, world.token, project["id"])
    assert _demands(shown, "required") == [] and shown["results"] == []
    recommended = [name for name, _ in _demands(shown, "recommended")]
    assert recommended == ([] if "enabled" in change else ["Stakeholders & Personas: Personas", "Requirement: Goal"])

    client.patch(_project_url(project["id"], f"/{rule['id']}"), json={"level": "required", "enabled": True}, headers=auth_headers(world.token))
    assert _on(project, STAKEHOLDERS, "persona") and "Goal" in _type_names(world, project)


def test_alternatives_are_recommended_and_one_added_to_the_required_setup_is_covered(client, admin_token):
    world = _world(client, admin_token, "Needs Alternatives Org")
    _offer(world, STAKEHOLDERS, "risk_management")
    project = world.project()
    _add_rule(client, world.token, project["id"], _body(
        "Named by someone", level="required", requires=_group("any", _leaf("persona"), _leaf("risk")),
    ))
    assert not _on(project, STAKEHOLDERS) and not _on(project, "risk_management")
    shown = _get_project(client, world.token, project["id"])
    wanted = next(d for d in shown["rule_demands"] if d["name"] == "Stakeholders & Personas: Personas")
    assert wanted["level"] == "recommended" and wanted["covered"] is False
    after = _set_project(client, world.token, project["id"], [{**wanted["requirement"], "enforcement": "lock"}])
    assert _on(project, STAKEHOLDERS, "persona")
    assert {d["name"]: d["covered"] for d in after["rule_demands"]}["Stakeholders & Personas: Personas"] is True


def test_a_projects_own_rule_reaches_the_projects_nested_in_it(client, admin_token):
    world = _world(client, admin_token, "Needs Nested Org")
    _offer(world, STAKEHOLDERS)
    parent = world.project("Parent")
    child = world.project("Child", parent=parent)
    other = world.project("Other")
    _add_rule(client, world.token, parent["id"], _body("Goals name a persona", subtype="Goal", level="required", requires=_leaf("persona")))
    for project in (parent, child):
        assert _on(project, STAKEHOLDERS, "persona") and "Goal" in _type_names(world, project)
    assert not _on(other, STAKEHOLDERS) and "Goal" not in _type_names(world, other)
    # The child follows the parent's list; it was given no list of its own.
    assert _applied_events(child) == [] and len(_applied_events(parent)) == 1
    refused = client.delete(
        f"/api/v1/projects/{child['id']}/requirement-types/{_type_id(world, child, 'Goal')}", headers=auth_headers(world.token),
    )
    assert refused.status_code == 409 and "Goals name a persona (Parent)" in refused.json()["detail"]

    # A project created later starts with what it needs.
    late = world.project("Late", parent=parent)
    assert _on(late, STAKEHOLDERS, "persona") and "Goal" in _type_names(world, late)


def test_an_existing_entry_is_restored_or_enabled_before_one_is_added(client, admin_token):
    world = _world(client, admin_token, "Needs Restore Org")
    hidden, disabled = world.project("Hidden"), world.project("Disabled")
    name = "Stakeholder Requirement"
    headers = auth_headers(world.token)
    url = "/api/v1/projects/{}/requirement-types/{}"
    assert client.delete(url.format(hidden["id"], _type_id(world, hidden, name)), headers=headers).status_code == 204
    assert client.put(
        url.format(disabled["id"], _type_id(world, disabled, name)), json={"is_enabled": False}, headers=headers,
    ).status_code == 200
    for project, change in ((hidden, "restored"), (disabled, "enabled")):
        _add_rule(client, world.token, project["id"], _body("Any case", subtype=name.upper(), level="required", requires=_leaf()))
        assert _type_names(world, project).count(name) == 1
        assert [e["change"] for e in _applied_events(project)] == [change]


def test_the_organisations_list_keeps_a_type_a_project_must_offer(client, admin_token):
    world = _world(client, admin_token, "Needs Org List Org")
    project = world.project()
    headers = auth_headers(world.token)
    url = f"/api/v1/orgs/{world.org['id']}/requirement-types"
    types = {t["name"]: t["id"] for t in client.get(url, headers=headers).json()}
    _add_rule(client, world.token, project["id"], _body("Uses", subtype="Project Requirement", level="required", requires=_leaf()))
    for resp in (
        client.patch(f"{url}/{types['Project Requirement']}", json={"name": "Other"}, headers=headers),
        client.patch(f"{url}/{types['Project Requirement']}", json={"is_active": False}, headers=headers),
        client.delete(f"{url}/{types['Project Requirement']}", headers=headers),
    ):
        assert resp.status_code == 409 and "The project P must offer the type Project Requirement" in resp.json()["detail"], resp.text
    assert client.patch(f"{url}/{types['Stakeholder Requirement']}", json={"is_active": False}, headers=headers).status_code == 200


def test_action_types_are_added_and_kept(client, admin_token):
    world = _world(client, admin_token, "Needs Actions Org")
    parent = world.project("Parent")
    child = world.project("Child", parent=parent)
    url = "/api/v1/projects/{}/action-types"
    headers = auth_headers(world.token)
    before = [t["name"] for t in client.get(url.format(parent["id"]), headers=headers).json()]
    _add_rule(client, world.token, child["id"], _body("Audited", level="required", requires=_leaf("requirement_action", "Audit")))
    rows = client.get(url.format(child["id"]), headers=headers).json()
    assert [t["name"] for t in rows] == [*before, "Audit"]
    assert [t["name"] for t in client.get(url.format(parent["id"]), headers=headers).json()] == before
    audit = next(t["id"] for t in rows if t["name"] == "Audit")
    assert client.patch(f"{url.format(child['id'])}/{audit}", json={"name": "X"}, headers=headers).status_code == 409
    assert client.delete(f"{url.format(child['id'])}/{audit}", headers=headers).status_code == 409


def test_a_hidden_rule_and_the_rules_part_off_need_nothing(client, admin_token):
    world = _world(client, admin_token, "Needs Hidden Org")
    _offer(world, STAKEHOLDERS)
    project = world.project()
    profile = _create(client, world.token, world.org["id"], "Set", mode="default")
    rule = _add_profile_rule(client, world.token, world.org["id"], profile["id"], _body("Persona", level="required", requires=_leaf("persona")))
    assert _on(project, STAKEHOLDERS)
    client.post(_project_url(project["id"], f"/{rule['id']}/hide"), headers=auth_headers(world.token))
    assert not _on(project, STAKEHOLDERS)
    client.post(_project_url(project["id"], "/restore"), json={}, headers=auth_headers(world.token))
    assert _on(project, STAKEHOLDERS)
    _part(client, world.token, world.org["id"], False)
    assert not _on(project, STAKEHOLDERS)


def test_a_module_the_organisation_does_not_have_is_listed_and_not_required(client, admin_token):
    world = _world(client, admin_token, "Needs Unavailable Org")
    _offer(world, STAKEHOLDERS)
    project = world.project()
    _add_rule(client, world.token, project["id"], _body("Persona", level="required", requires=_leaf("persona")))
    off = client.put(
        f"/api/v1/orgs/{world.org['id']}/modules/{STAKEHOLDERS}", json={"enabled": False, "default_project_enabled": False},
        headers=auth_headers(world.token),
    )
    assert off.status_code == 200, off.text
    shown = _get_project(client, world.token, project["id"])
    assert [(d["name"], d["level"], d["available"]) for d in shown["rule_demands"]] == [("Stakeholders & Personas: Personas", "required", False)]
    assert shown["results"] == []


def test_the_organisation_wide_answer_agrees_with_each_projects(client, admin_token):
    world = _world(client, admin_token, "Needs Agree Org")
    _offer(world, STAKEHOLDERS, CONTEXT)
    parent = world.project("Parent")
    projects = [parent, world.project("Child", parent=parent), world.project("Other")]
    profile = _create(client, world.token, world.org["id"], "Set", mode="default")
    rule = _add_profile_rule(client, world.token, world.org["id"], profile["id"], _body("Persona", level="required", requires=_leaf("persona")))
    _add_rule(client, world.token, parent["id"], _body("Pain", level="required", requires=_leaf("pain_point")))
    client.post(_project_url(projects[2]["id"], f"/{rule['id']}/hide"), headers=auth_headers(world.token))
    with SessionLocal() as db:
        together = configuration_policy.organization_demands(db, uuid.UUID(world.org["id"]))
        for project in projects:
            project_id = uuid.UUID(project["id"])
            assert together.get(project_id, {}) == configuration_policy.project_demands(db, project_id)
        assert set(together[uuid.UUID(projects[1]["id"])]) == {STAKEHOLDERS, CONTEXT}
        assert uuid.UUID(projects[2]["id"]) not in together


# --- a required sub-type as a configuration requirement ----------------------------------------------


def _type_row(name="Goal", enforcement="check", key=REQ, level="required") -> dict:
    return {"kind": "type", "key": key, "sub_component": name, "level": level, "enforcement": enforcement}


def test_a_required_type_is_reported_applied_once_or_kept(client, admin_token):
    world = _world(client, admin_token, "Type Row Org")
    project = world.project()
    headers = auth_headers(world.token)
    checked = _set_project(client, world.token, project["id"], [_type_row()])
    assert [(r["name"], r["state"], r["failures"][0]["message"]) for r in checked["results"]] == [
        ("Requirement: Goal", "not_met", "The project does not offer the type Requirement: Goal."),
    ]
    assert "Goal" not in _type_names(world, project)

    applied = _set_project(client, world.token, project["id"], [_type_row(enforcement="apply")])
    assert [r["state"] for r in applied["results"]] == ["met"]
    goal = f"/api/v1/projects/{project['id']}/requirement-types/{_type_id(world, project, 'Goal')}"
    assert client.delete(goal, headers=headers).status_code == 204
    again = _set_project(client, world.token, project["id"], [_type_row(enforcement="apply")])
    assert [r["state"] for r in again["results"]] == ["not_met"]

    kept = _set_project(client, world.token, project["id"], [_type_row(" goal ", enforcement="lock")])
    assert [(r["name"], r["state"]) for r in kept["results"]] == [("Requirement: goal", "met")]
    goal = f"/api/v1/projects/{project['id']}/requirement-types/{_type_id(world, project, 'goal')}"
    refused = client.delete(goal, headers=headers)
    assert refused.status_code == 409 and "Project configuration requirements" in refused.json()["detail"]


def test_a_project_may_lock_a_module_for_itself_and_the_projects_nested_in_it(client, admin_token):
    world = _world(client, admin_token, "Type Lock Module Org")
    _offer(world, STAKEHOLDERS)
    parent = world.project("Parent")
    child = world.project("Child", parent=parent)
    _set_project(client, world.token, parent["id"], [
        {"kind": "module", "key": STAKEHOLDERS, "sub_component": None, "level": "required", "enforcement": "lock"},
    ])
    assert _on(parent, STAKEHOLDERS) and _on(child, STAKEHOLDERS)
    _switch_project_module(client, world.token, child["id"], STAKEHOLDERS, False, status=409)
    _set_project(client, world.token, parent["id"], None)
    assert not _on(child, STAKEHOLDERS)


def test_what_a_type_row_may_name(client, admin_token):
    world = _world(client, admin_token, "Type Validation Org")
    _offer(world, "decisions")
    project = world.project()
    _set_project(client, world.token, project["id"], [_type_row(name="  ")], status=422)
    _set_project(client, world.token, project["id"], [_type_row(name="x" * 101)], status=422)
    _set_project(client, world.token, project["id"], [_type_row(), _type_row("GOAL")], status=422)
    _set_project(client, world.token, project["id"], [_type_row(key="risk")], status=404)
    _set_project(client, world.token, project["id"], [_type_row(key="strategy")], status=404)
    saved = _set_project(client, world.token, project["id"], [_type_row("Product decision", "lock", key="decision")])
    # A type of a module that is off asks for the module too.
    assert _on(project, "decisions") and [r["state"] for r in saved["results"]] == ["met"]
    offered = {t["key"]: t["names"] for t in saved["types"]}
    assert "Business Requirement" in offered[REQ] and "Product decision" in offered["decision"] and "risk" not in offered


def test_a_profile_type_row_reaches_its_projects_and_travels_in_the_bundle(client, admin_token):
    world = _world(client, admin_token, "Type Profile Org")
    project = world.project()
    profile = _create(client, world.token, world.org["id"], "Set", mode="default")
    _set_profile(client, world.token, world.org["id"], profile["id"], [_type_row(enforcement="lock")])
    assert "Goal" in _type_names(world, project)
    with SessionLocal() as db:
        rows = configuration_policy.export_rows(db, uuid.UUID(profile["id"]))
        assert [(r["requirement"], r["key"], r["sub_component"], r["enforcement"]) for r in rows] == [("type", REQ, "Goal", "lock")]
        warnings: list[str] = []
        configuration_policy.import_rows(db, uuid.UUID(profile["id"]), [
            {**rows[0], "sub_component": "GOAL", "enforcement": "apply"}, {**rows[0], "key": "risk"}, {**rows[0], "sub_component": None},
        ], warnings.append)
        after = configuration_policy.export_rows(db, uuid.UUID(profile["id"]))
        assert [(r["sub_component"], r["enforcement"]) for r in after] == [("GOAL", "apply")]
        assert len(warnings) == 2
        db.rollback()


def test_every_list_of_sub_types_can_be_reached_by_its_record_type(client, admin_token):
    world = _world(client, admin_token, "Type Lists Org")
    for key in ("decisions", CONTEXT, "workflow_capture"):
        world.enable(key)
    project = world.project()
    assert {"requirement", "requirement_action", "decision", "strategy", "workflow"} <= set(record_subtypes.artefact_types())
    with SessionLocal() as db:
        row = must_get(db, Project, project["id"])
        for artefact_type in record_subtypes.artefact_types():
            before = record_subtypes.offered(db, row, artefact_type)
            assert record_subtypes.ensure(db, row, artefact_type, "Newly named") == "created"
            assert record_subtypes.offered(db, row, artefact_type) == [*before, "Newly named"]
            assert record_subtypes.ensure(db, row, artefact_type, "newly NAMED") == "unchanged"
        db.rollback()
