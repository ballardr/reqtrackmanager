"""Tests for the configuration requirements of governance (`modules.traceability.configuration_policy`, the routes under
`/profiles/{id}/configuration` and `/configuration-requirements`, `services.configuration_requirements`): the rows and what
they validate, the merge of sources and the nested-project fallback, the demand on other modules (kept on for an Enforced
profile, reported for every other source), the two registered checks, the refusal of a stage or manual baseline at the
`required` level, the health figure and the bundles.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.project import Project
from app.modules import registry
from app.modules.compliance.tests.test_compliance_applicability_defaults import _published_standard
from app.modules.compliance.tests.test_project_compliance_api import _assign_standard_to_project
from app.modules.seams import CONFIGURATION_LEVELS, ConfigurationRequirement
from app.modules.traceability import configuration_policy
from app.modules.traceability.enums import RuleLevel
from app.modules.traceability.models import GovernanceConfigurationRequirement, GovernanceProfile
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from app.modules.workflow_capture.tests._helpers import add_step, create_workflow, project_base
from tests.conftest import auth_headers, create_org_user, create_project, login

ORG = "/api/v1/orgs/{org}/modules/traceability"
PROJECT = "/api/v1/projects/{project}/modules/traceability"
STANDARD = "compliance:standard_assigned"
DIAGRAM = "workflow_capture:diagram_present"
COMPLIANCE = "compliance"
WORKFLOWS = "workflow_capture"


def _row(kind="check", key=DIAGRAM, level="required", sub_component=None) -> dict[str, Any]:
    return {"kind": kind, "key": key, "sub_component": sub_component, "level": level}


def _project_url(project_id) -> str:
    return PROJECT.format(project=project_id) + "/configuration-requirements"


def _profile_url(org_id, profile_id) -> str:
    return ORG.format(org=org_id) + f"/profiles/{profile_id}/configuration"


def _set_project(client, token, project_id, rows, status=200) -> dict:
    resp = client.put(_project_url(project_id), json={"rows": rows}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp.json()


def _set_profile(client, token, org_id, profile_id, rows, status=200) -> dict:
    resp = client.put(_profile_url(org_id, profile_id), json={"rows": rows}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp.json()


def _get_project(client, token, project_id) -> dict:
    resp = client.get(_project_url(project_id), headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _enable_module(client, token, org_id, key) -> None:
    resp = client.put(f"/api/v1/orgs/{org_id}/modules/{key}", json={"enabled": True, "default_project_enabled": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text


def _switch_project_module(client, token, project_id, key, enabled, status=200) -> None:
    resp = client.put(f"/api/v1/projects/{project_id}/modules/{key}/enablement", json={"enabled": enabled}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text


def _module_state(client, token, project_id, key) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}/modules", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return next(m for m in resp.json() if m["module_key"] == key)


def _world(client, admin_token, name):
    """An organisation with Traceability, Compliance and Workflow Capture on, one project: `(org, token, project)`."""
    org, token = _setup(client, admin_token, name)
    for key in (COMPLIANCE, WORKFLOWS):
        _enable_module(client, token, org["id"], key)
    return org, token, create_project(client, token, org["id"], f"{name} Project", can_be_parent=True)


def _results(client, token, project_id) -> dict[str, dict]:
    return {f"{r['kind']}|{r['key']}": r for r in _get_project(client, token, project_id)["results"]}


def _manual_baseline(client, token, project_id):
    return client.post(f"/api/v1/projects/{project_id}/baselines", json={"label": "Manual"}, headers=auth_headers(token))


# --- the rows ------------------------------------------------------------------------------------------------------------


def test_the_levels_are_the_words_of_a_traceability_rule_level():
    assert CONFIGURATION_LEVELS == tuple(level.value for level in RuleLevel)


def test_a_profile_sets_and_reads_its_rows_and_the_options_and_the_change_is_audited(client, admin_token):
    org, token, _ = _world(client, admin_token, "Config Profile Co")
    profile = _create(client, token, org["id"], "Safety rules", mode="default")
    empty = client.get(_profile_url(org["id"], profile["id"]), headers=auth_headers(token)).json()
    assert empty["rows"] == []
    assert {m["key"] for m in empty["modules"]} >= {COMPLIANCE, WORKFLOWS}
    assert {c["key"] for c in empty["checks"]} == {STANDARD, DIAGRAM}
    assert all(c["description"] and c["module_name"] for c in empty["checks"])

    saved = _set_profile(client, token, org["id"], profile["id"], [
        _row("module", COMPLIANCE, "warning"), _row("check", DIAGRAM, "required"),
    ])

    assert [(r["kind"], r["key"], r["level"]) for r in saved["rows"]] == [("check", DIAGRAM, "required"), ("module", COMPLIANCE, "warning")]
    with SessionLocal() as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.entity_type == "governance_profile", AuditEvent.action == "configuration_requirements_updated")
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ).all()
        assert len(events) == 1


def test_a_row_naming_something_the_organisation_does_not_have_is_refused(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Bad Co")
    for bad in (
        _row("module", "no_such_module"), _row("module", COMPLIANCE, sub_component="no_such_part"), _row("check", "no:such_check"),
    ):
        _set_project(client, token, project["id"], [bad], status=404)
    _set_project(client, token, project["id"], [_row("check", DIAGRAM, sub_component="workflow")], status=422)
    _set_project(client, token, project["id"], [_row("check", DIAGRAM, level="severe")], status=422)
    _set_project(client, token, project["id"], [_row("check", DIAGRAM), _row("check", DIAGRAM, "warning")], status=422)


def test_a_module_the_organisation_has_off_is_not_offered_and_cannot_be_required(client, admin_token):
    org, token = _setup(client, admin_token, "Config Off Co")
    project = create_project(client, token, org["id"], "P")
    resp = client.put(f"/api/v1/orgs/{org['id']}/modules/{WORKFLOWS}", json={"enabled": False}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    offered = _get_project(client, token, project["id"])
    assert WORKFLOWS not in {m["key"] for m in offered["modules"]}
    assert DIAGRAM not in {c["key"] for c in offered["checks"]}
    _set_project(client, token, project["id"], [_row("check", DIAGRAM)], status=404)


def test_a_project_sets_its_own_rows_and_a_child_without_rows_follows_its_parent(client, admin_token):
    org, token, parent = _world(client, admin_token, "Config Nest Co")
    child = create_project(client, token, org["id"], "Child", parent_project_id=parent["id"])
    saved = _set_project(client, token, parent["id"], [_row("module", COMPLIANCE)])
    assert [(r["source"], r["requirement"]["key"]) for r in saved["effective"]] == [("project", COMPLIANCE)]

    followed = _get_project(client, token, child["id"])
    assert followed["own"] is None
    assert followed["inherited_from"] == parent["name"]
    assert [(r["source"], r["requirement"]["key"]) for r in followed["effective"]] == [("parent_project", COMPLIANCE)]

    own = _set_project(client, token, child["id"], [_row("check", DIAGRAM)])
    assert [r["requirement"]["key"] for r in own["effective"]] == [DIAGRAM]
    assert _set_project(client, token, child["id"], [])["own"] is None
    with SessionLocal() as db:
        assert db.scalars(select(GovernanceConfigurationRequirement).where(
            GovernanceConfigurationRequirement.project_id == uuid.UUID(child["id"])
        ).order_by(GovernanceConfigurationRequirement.id)).first() is None


def test_the_strictest_level_of_the_sources_applies_and_each_source_is_named(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Merge Co")
    profile = _create(client, token, org["id"], "Baseline care", mode="enforced")
    _set_profile(client, token, org["id"], profile["id"], [_row("check", STANDARD, "warning")])
    _set_project(client, token, project["id"], [_row("check", STANDARD, "required")])

    found = _results(client, token, project["id"])[f"check|{STANDARD}"]

    assert found["level"] == "required"
    assert found["sources"] == ["Baseline care", configuration_policy.PROJECT_SOURCE]


# --- the demand on other modules --------------------------------------------------------------------------------------


def test_an_enforced_profile_keeps_a_required_module_on_and_the_switch_is_locked(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Hold Co")
    _switch_project_module(client, token, project["id"], WORKFLOWS, False)
    assert _module_state(client, token, project["id"], WORKFLOWS)["effective_enabled"] is False

    profile = _create(client, token, org["id"], "Workflows required", mode="enforced")
    _set_profile(client, token, org["id"], profile["id"], [_row("module", WORKFLOWS)])

    state = _module_state(client, token, project["id"], WORKFLOWS)
    assert state["effective_enabled"] is True
    assert state["kept_on_by"] == ["Workflows required"]
    assert state["kept_on_label"] == "Enforced governance profile"
    _switch_project_module(client, token, project["id"], WORKFLOWS, False, status=409)
    summary = client.get(f"/api/v1/orgs/{org['id']}/modules/{WORKFLOWS}/use-summary", headers=auth_headers(token)).json()
    assert summary["kept_on_by"] == ["Workflows required"]

    _set_profile(client, token, org["id"], profile["id"], [])
    assert _module_state(client, token, project["id"], WORKFLOWS)["effective_enabled"] is False


def test_a_default_profile_and_a_project_report_a_required_module_that_is_off_and_never_keep_it_on(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Report Co")
    _switch_project_module(client, token, project["id"], WORKFLOWS, False)
    profile = _create(client, token, org["id"], "Advice", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_row("module", WORKFLOWS, "warning")])
    _set_project(client, token, project["id"], [_row("module", COMPLIANCE, "warning")])

    state = _module_state(client, token, project["id"], WORKFLOWS)
    assert state["effective_enabled"] is False
    assert state["kept_on_by"] == []
    assert state["required_by"] == ["Advice"]
    result = _results(client, token, project["id"])[f"module|{WORKFLOWS}"]
    assert result["state"] == "module_off"
    assert result["failures"][0]["message"] == "Workflow Capture is not enabled in this project."
    create_project(client, token, org["id"], "Using the module")
    summary = client.get(f"/api/v1/orgs/{org['id']}/modules/{WORKFLOWS}/use-summary", headers=auth_headers(token)).json()
    assert summary["project_count"] == 1
    assert summary["kept_on_by"] == [] and summary["required_by"] == ["Advice"]
    _switch_project_module(client, token, project["id"], WORKFLOWS, False)


def test_a_required_check_reports_that_its_module_is_not_enabled_and_is_never_skipped(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Skip Co")
    _switch_project_module(client, token, project["id"], WORKFLOWS, False)
    _set_project(client, token, project["id"], [_row("check", DIAGRAM, "required")])

    result = _results(client, token, project["id"])[f"check|{DIAGRAM}"]

    assert result["state"] == "module_off"
    assert "not enabled" in result["failures"][0]["message"]
    state = _module_state(client, token, project["id"], WORKFLOWS)
    assert state["required_by"] == [configuration_policy.PROJECT_SOURCE]
    assert _manual_baseline(client, token, project["id"]).status_code == 409


def test_a_requirement_no_registered_check_provides_is_unavailable_and_neither_counts_nor_refuses(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Gone Co")
    with SessionLocal() as db:
        db.add(GovernanceConfigurationRequirement(project_id=uuid.UUID(project["id"]), kind="check", key="gone:module_removed", level="required"))
        db.commit()

    assert _results(client, token, project["id"])["check|gone:module_removed"]["state"] == "unavailable"
    assert _manual_baseline(client, token, project["id"]).status_code == 201
    view = client.get(f"/api/v1/projects/{project['id']}/modules/traceability/health", headers=auth_headers(token)).json()
    assert "traceability:configuration_requirements" not in {c["key"] for c in view["categories"]}


# --- the two registered checks ---------------------------------------------------------------------------------------------


def test_the_standard_check_passes_once_a_standard_is_assigned(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Standard Co")
    _set_project(client, token, project["id"], [_row("check", STANDARD)])
    failed = _results(client, token, project["id"])[f"check|{STANDARD}"]
    assert failed["state"] == "not_met"
    assert failed["failures"] == [{
        "message": "No compliance standard is assigned to the project.", "artefact_type": None, "artefact_id": None, "code": "",
    }]

    standard, version = _published_standard(client, token, org["id"], reference="CFG-1")
    _assign_standard_to_project(client, token, org["id"], project["id"], standard["id"], version["id"])

    assert _results(client, token, project["id"])[f"check|{STANDARD}"]["state"] == "met"


def test_the_diagram_check_names_each_workflow_that_has_no_step_and_passes_with_one(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Diagram Co")
    base = project_base(project["id"])
    empty = create_workflow(client, token, base, "Empty one")
    drawn = create_workflow(client, token, base, "Drawn one")
    add_step(client, token, base, drawn["id"], "Do the thing")
    _set_project(client, token, project["id"], [_row("check", DIAGRAM)])

    failed = _results(client, token, project["id"])[f"check|{DIAGRAM}"]

    assert failed["state"] == "not_met"
    assert [(f["artefact_type"], f["artefact_id"], f["code"]) for f in failed["failures"]] == [
        ("workflow", empty["id"], empty["unique_code"]),
    ]
    add_step(client, token, base, empty["id"], "Another step")
    assert _results(client, token, project["id"])[f"check|{DIAGRAM}"]["state"] == "met"


def test_a_workflow_that_hides_both_drawn_views_has_no_diagram(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Hidden Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Outline only")
    add_step(client, token, base, workflow["id"], "Do the thing")
    hidden = client.put(
        f"{base}/workflows/{workflow['id']}/views", json={"hidden_views": ["bpmn", "blueprint"]}, headers=auth_headers(token),
    )
    assert hidden.status_code == 200, hidden.text
    _set_project(client, token, project["id"], [_row("check", DIAGRAM)])

    failed = _results(client, token, project["id"])[f"check|{DIAGRAM}"]

    assert failed["state"] == "not_met"
    assert "shows no diagram" in failed["failures"][0]["message"]


# --- what a requirement refuses and reports --------------------------------------------------------------------------------


def test_a_required_requirement_refuses_a_manual_baseline_and_a_warning_does_not(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Refuse Co")
    _set_project(client, token, project["id"], [_row("check", STANDARD, "warning")])
    assert _manual_baseline(client, token, project["id"]).status_code == 201

    _set_project(client, token, project["id"], [_row("check", STANDARD, "required")])
    refused = _manual_baseline(client, token, project["id"])

    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert "1 configuration requirement not met" in detail["message"]
    assert [(f["check_key"], f["artefact_type"], f["artefact_id"]) for f in detail["failures"]] == [
        (f"configuration:check:{STANDARD}", "project", project["id"]),
    ]
    preview = client.get(
        PROJECT.format(project=project["id"]) + "/baseline-checks", params={"kind": "manual"}, headers=auth_headers(token),
    ).json()
    assert [f["check_name"] for f in preview["failures"]] == ["A compliance standard is assigned"]

    standard, version = _published_standard(client, token, org["id"], reference="CFG-2")
    _assign_standard_to_project(client, token, org["id"], project["id"], standard["id"], version["id"])
    assert _manual_baseline(client, token, project["id"]).status_code == 201


def test_the_health_view_counts_the_requirements_that_are_met(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Health Co")
    view = client.get(f"/api/v1/projects/{project['id']}/modules/traceability/health", headers=auth_headers(token)).json()
    assert "traceability:configuration_requirements" not in {c["key"] for c in view["categories"]}

    _set_project(client, token, project["id"], [_row("check", STANDARD, "warning"), _row("module", COMPLIANCE, "informational")])
    view = client.get(f"/api/v1/projects/{project['id']}/modules/traceability/health", headers=auth_headers(token)).json()
    figure = next(c for c in view["categories"] if c["key"] == "traceability:configuration_requirements")

    assert (figure["total"], figure["done"]) == (2, 1)


def test_a_member_without_the_governance_right_sees_the_rows_but_not_what_each_finds(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Member Co")
    _set_project(client, token, project["id"], [_row("check", STANDARD)])
    user_id = create_org_user(client, token, org["id"], "plain.member@example.com")
    added = client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"}, headers=auth_headers(token),
    )
    assert added.status_code == 204, added.text
    member = login(client, "plain.member@example.com", "Password123!")

    seen = _get_project(client, member, project["id"])

    assert seen["can_manage"] is False and seen["results"] == []
    assert [r["requirement"]["key"] for r in seen["effective"]] == [STANDARD]
    denied = client.put(_project_url(project["id"]), json={"rows": []}, headers=auth_headers(member))
    assert denied.status_code == 403


# --- bundles -------------------------------------------------------------------------------------------------------------


def test_a_profile_and_a_project_round_trip_their_rows_and_skip_what_the_organisation_lacks(client, admin_token):
    org, token, project = _world(client, admin_token, "Config Bundle Co")
    other = create_project(client, token, org["id"], "Other")
    _set_project(client, token, project["id"], [_row("module", COMPLIANCE, "warning"), _row("check", DIAGRAM, "required")])
    profile = _create(client, token, org["id"], "Source", mode="default")
    copy = _create(client, token, org["id"], "Copy", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_row("check", STANDARD, "required")])

    warnings: list[str] = []
    with SessionLocal() as db:
        source_project = db.get(Project, uuid.UUID(project["id"]))
        target_project = db.get(Project, uuid.UUID(other["id"]))
        assert source_project is not None and target_project is not None
        entries = configuration_policy.export_project_rows(db, source_project)
        configuration_policy.import_project_rows(db, target_project, entries, warnings.append)
        configuration_policy.import_rows(db, uuid.UUID(copy["id"]), configuration_policy.export_rows(db, uuid.UUID(profile["id"])), warnings.append)
        configuration_policy.import_rows(db, uuid.UUID(copy["id"]), [
            {"kind": "configuration_requirements", "requirement": "module", "key": "no_such_module", "level": "required"},
            {"kind": "configuration_requirements", "requirement": "check", "key": DIAGRAM, "level": "severe"},
        ], warnings.append)
        db.commit()

    assert _get_project(client, token, other["id"])["own"] == _get_project(client, token, project["id"])["own"]
    assert _set_profile(client, token, org["id"], copy["id"], [_row("check", STANDARD, "required")])["rows"][0]["key"] == STANDARD
    assert len(warnings) == 2 and all("was not imported" in w for w in warnings)


def test_deleting_a_profile_removes_its_rows_and_the_row_key_names_kind_key_and_part(client, admin_token):
    org, token, _ = _world(client, admin_token, "Config Delete Co")
    profile = _create(client, token, org["id"], "Temporary", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_row("module", COMPLIANCE)])
    assert configuration_policy.row_key({"requirement": "module", "key": COMPLIANCE, "sub_component": None}) == f"module|{COMPLIANCE}|*"

    resp = client.delete(ORG.format(org=org["id"]) + f"/profiles/{profile['id']}", headers=auth_headers(token))

    assert resp.status_code in (200, 204), resp.text
    with SessionLocal() as db:
        assert db.get(GovernanceProfile, uuid.UUID(profile["id"])) is None
        assert db.scalars(select(GovernanceConfigurationRequirement).where(
            GovernanceConfigurationRequirement.profile_id == uuid.UUID(profile["id"])
        ).order_by(GovernanceConfigurationRequirement.id)).first() is None


def test_a_check_registers_once_under_its_module_and_the_registry_names_it(client):
    checks = registry.get_configuration_checks()
    assert set(checks) >= {STANDARD, DIAGRAM}
    assert checks[STANDARD][0] == COMPLIANCE and checks[DIAGRAM][0] == WORKFLOWS
    assert ConfigurationRequirement("check", STANDARD, "required").sub_component is None
