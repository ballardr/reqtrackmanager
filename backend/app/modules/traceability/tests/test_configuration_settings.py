"""Tests for the project settings a governance profile can require, apply or lock (`ProjectConfigurationSetting`,
`services.configuration_enforcement`, `services.configuration_setting_values`): the rows and what they validate, how sources
combine without one relaxing another, applying once and re-applying, locking and the refusal of a project's own change,
check-only settings, the right to apply, a module that is off, and the bundles.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.configuration_application import ConfigurationApplication
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import ProjectConfigurationSetting
from app.modules.traceability import configuration_policy
from app.modules.traceability.tests.test_configuration_requirements import (
    COMPLIANCE,
    WORKFLOWS,
    _enable_module,
    _get_project,
    _module_state,
    _profile_url,
    _results,
    _row,
    _set_profile,
    _world,
)
from app.modules.traceability.tests.test_governance_profiles import _create
from app.services import configuration_enforcement
from app.services import configuration_setting_values as values
from tests.conftest import auth_headers, create_org_user, login

CONTENT = "workflow_capture:content_rule"
TYPE_RULE = "workflow_capture:type_rule"
STEPS = "workflow_capture:common_step_types"
GUARD = "workflow_capture:review_guard"
TERMS = "core:terminology"
SCORING = "core:scoring_default_model"
AI = "core:allow_ai_approvals"


def _setting(key: str, value: Any, enforcement: str = "apply", level: str = "required") -> dict[str, Any]:
    return {"kind": "setting", "key": key, "sub_component": None, "level": level, "enforcement": enforcement, "value": value}


def _content_url(project_id) -> str:
    return f"/api/v1/projects/{project_id}/modules/workflow_capture/content-settings"


def _project_content(client, token, project_id) -> dict:
    resp = client.get(_content_url(project_id), headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _put_content(client, token, project_id, rule, status=200):
    resp = client.put(_content_url(project_id), json={"content_rule": rule}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp


def _terminology(client, token, project_id, words, status=200):
    resp = client.put(f"/api/v1/projects/{project_id}/terminology", json={"terminology": words}, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp


def _project_terms(client, token, project_id) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()["terminology"]


def _applied_events(project_id) -> int:
    with SessionLocal() as db:
        return len(db.scalars(select(AuditEvent).where(
            AuditEvent.project_id == uuid.UUID(project_id), AuditEvent.action == "configuration_applied",
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all())


def _apply_now(client, token, org_id, profile_id) -> dict:
    resp = client.post(_profile_url(org_id, profile_id) + "/apply", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- the value rules -----------------------------------------------------------------------------------------------------


def _choice(ordered: bool) -> ProjectConfigurationSetting:
    return ProjectConfigurationSetting(
        key="x", name="X", description="", value_type="choice", ordered=ordered, read=lambda db, p: None, write=lambda db, p, v, a: None,
    )


def test_an_ordered_choice_takes_the_stricter_value_and_a_stricter_project_meets_it():
    order = ["optional", "required_to_approve", "required_on_create"]
    setting = _choice(True)
    assert values.combine(setting, ["required_to_approve", "optional"], order) == "required_to_approve"
    assert values.satisfies(setting, "required_on_create", "required_to_approve", order)
    assert not values.satisfies(setting, "optional", "required_to_approve", order)
    assert not values.satisfies(setting, None, "optional", order)
    assert values.value_to_write(setting, "required_on_create", "required_to_approve", order) == "required_on_create"
    assert values.value_to_write(setting, "optional", "required_to_approve", order) == "required_to_approve"


def test_an_unordered_choice_takes_the_first_source_and_must_be_equal():
    setting = _choice(False)
    assert values.combine(setting, ["a", "b"], ["a", "b"]) == "a"
    assert values.satisfies(setting, "a", "a", ["a", "b"]) and not values.satisfies(setting, "b", "a", ["a", "b"])


def test_a_set_takes_the_union_and_a_mapping_takes_each_entry_from_the_first_source():
    members = ProjectConfigurationSetting(
        key="s", name="S", description="", value_type="set", read=lambda db, p: None, write=lambda db, p, v, a: None,
    )
    mapping = ProjectConfigurationSetting(
        key="m", name="M", description="", value_type="mapping", read=lambda db, p: None, write=lambda db, p, v, a: None,
    )
    order = ["a", "b", "c"]
    assert values.combine(members, [["c"], ["a"]], order) == ["a", "c"]
    assert values.satisfies(members, ["a", "b", "c"], ["a", "c"], order) and not values.satisfies(members, ["a"], ["a", "c"], order)
    assert values.value_to_write(members, ["b"], ["a"], order) == ["a", "b"]
    assert values.combine(mapping, [{"stage": "Horizon"}, {"stage": "Phase", "project": "Programme"}], []) == {
        "stage": "Horizon", "project": "Programme",
    }
    assert values.satisfies(mapping, {"stage": "Horizon", "other": "x"}, {"stage": "Horizon"}, [])
    assert values.value_to_write(mapping, {"project": "P"}, {"stage": "S"}, []) == {"project": "P", "stage": "S"}


# --- the rows ------------------------------------------------------------------------------------------------------------


def test_the_registry_offers_the_core_and_workflow_settings_and_marks_the_approval_gate_check_only(client, admin_token):
    org, token, _ = _world(client, admin_token, "Setting Options Co")
    profile = _create(client, token, org["id"], "Options", mode="default")
    offered = {s["key"]: s for s in client.get(_profile_url(org["id"], profile["id"]), headers=auth_headers(token)).json()["settings"]}

    assert set(offered) >= {CONTENT, TYPE_RULE, STEPS, GUARD, TERMS, SCORING, AI}
    assert offered[AI]["check_only_reason"] and offered[CONTENT]["check_only_reason"] is None
    assert [c["value"] for c in offered[CONTENT]["choices"]] == ["optional", "steps_required"] and offered[CONTENT]["ordered"] is True
    assert {e["key"] for e in offered[TERMS]["entries"]} >= {"stage", "project"}
    assert set(registry.get_configuration_settings()) >= set(offered)


def test_a_setting_row_is_validated_and_kept_in_its_canonical_form(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Rows Co")
    profile = _create(client, token, org["id"], "Rows", mode="default")
    ok = _set_profile(client, token, org["id"], profile["id"], [
        _setting(STEPS, ["event", "task"]), _setting(TERMS, {"stage": "Horizon"}, "lock"), _setting(CONTENT, "steps_required", "check"),
    ])
    stored = {r["key"]: r for r in ok["rows"]}
    assert stored[STEPS]["value"] == ["task", "event"] and stored[TERMS]["enforcement"] == "lock"

    for bad, status in (
        (_setting("core:no_such_setting", "x"), 404),
        (_setting(CONTENT, "sometimes"), 422),
        (_setting(STEPS, []), 422),
        (_setting(STEPS, ["task", "task"]), 422),
        (_setting(TERMS, {"no_such_noun": "x"}), 422),
        (_setting(TERMS, {"stage": ""}), 422),
        (_setting(AI, "not_allowed", "lock"), 422),
        (_setting(AI, "not_allowed", "apply"), 422),
        ({**_row("check", "workflow_capture:diagram_present"), "enforcement": "lock"}, 422),
        ({**_setting(CONTENT, "steps_required"), "sub_component": "workflow"}, 422),
    ):
        _set_profile(client, token, org["id"], profile["id"], [bad], status=status)
    _set_profile(client, token, org["id"], profile["id"], [_setting(AI, "not_allowed", "check")])
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required"), _setting(CONTENT, "optional")], status=422)

    own = client.put(
        f"/api/v1/projects/{project['id']}/modules/traceability/configuration-requirements",
        json={"rows": [_setting(CONTENT, "steps_required", "check")]}, headers=auth_headers(token),
    )
    assert own.status_code == 422, own.text
    lock = client.put(
        f"/api/v1/projects/{project['id']}/modules/traceability/configuration-requirements",
        json={"rows": [_row("module", COMPLIANCE) | {"enforcement": "lock"}]}, headers=auth_headers(token),
    )
    assert lock.status_code == 422, lock.text


# --- combining sources ---------------------------------------------------------------------------------------------------


def test_sources_combine_so_none_relaxes_another_and_the_strongest_enforcement_applies(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Merge Co")
    enforced = _create(client, token, org["id"], "A enforced", mode="enforced")
    default = _create(client, token, org["id"], "B default", mode="default")
    _set_profile(client, token, org["id"], enforced["id"], [
        _setting(CONTENT, "optional", "check", "warning"), _setting(STEPS, ["event"], "check"),
        _setting(TERMS, {"stage": "Horizon"}, "check"),
    ])
    _set_profile(client, token, org["id"], default["id"], [
        _setting(CONTENT, "steps_required", "lock", "required"), _setting(STEPS, ["task"], "apply"),
        _setting(TERMS, {"stage": "Phase", "project": "Programme"}, "check"),
    ])

    with SessionLocal() as db:
        policy = {r.key: r for r in configuration_enforcement.requirements_of(db, uuid.UUID(project["id"])) if r.kind == "setting"}

    assert policy[CONTENT].value == "steps_required" and policy[CONTENT].enforcement == "lock" and policy[CONTENT].level == "required"
    assert policy[STEPS].value == ["task", "event"] and policy[STEPS].enforcement == "apply"
    assert policy[TERMS].value == {"stage": "Horizon", "project": "Programme"}
    assert policy[TERMS].sources == ("A enforced", "B default")


# --- applying and locking ------------------------------------------------------------------------------------------------


def test_apply_writes_the_value_once_audited_and_leaves_the_projects_later_choice_alone(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Apply Co")
    assert _project_content(client, token, project["id"])["source"] == "default"
    profile = _create(client, token, org["id"], "Apply", mode="default")

    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "apply")])

    assert _project_content(client, token, project["id"])["content_rule"] == "steps_required"
    assert _applied_events(project["id"]) == 1
    with SessionLocal() as db:
        marker = db.scalar(select(ConfigurationApplication).where(
            ConfigurationApplication.project_id == uuid.UUID(project["id"]), ConfigurationApplication.setting_key == CONTENT,
        ))
        assert marker is not None and marker.value == "steps_required"

    again = _apply_now(client, token, org["id"], profile["id"])
    assert [r["outcome"] for r in again["results"] if r["key"] == CONTENT] == ["unchanged"]
    assert _applied_events(project["id"]) == 1

    _put_content(client, token, project["id"], "optional")
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "apply")])
    assert _project_content(client, token, project["id"])["content_rule"] == "optional"
    drift = _results(client, token, project["id"])[f"setting|{CONTENT}"]
    assert drift["state"] == "not_met" and "steps required" in drift["required"].lower() and "optional" in drift["current"].lower()

    _apply_now(client, token, org["id"], profile["id"])
    assert _project_content(client, token, project["id"])["content_rule"] == "steps_required"
    assert _results(client, token, project["id"])[f"setting|{CONTENT}"]["state"] == "met"


def test_a_changed_required_value_is_applied_again(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Change Co")
    profile = _create(client, token, org["id"], "Change", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(TYPE_RULE, "required_to_approve", "apply")])
    _set_profile(client, token, org["id"], profile["id"], [_setting(TYPE_RULE, "required_on_create", "apply")])

    resp = client.get(f"/api/v1/projects/{project['id']}/modules/workflow_capture/type-settings", headers=auth_headers(token))

    assert resp.json()["type_rule"] == "required_on_create"


def test_a_stricter_project_value_meets_a_requirement_and_is_not_overwritten(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Stricter Co")
    _put_content(client, token, project["id"], "steps_required")
    profile = _create(client, token, org["id"], "Stricter", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "optional", "lock")])

    assert _project_content(client, token, project["id"])["content_rule"] == "steps_required"
    assert _results(client, token, project["id"])[f"setting|{CONTENT}"]["state"] == "met"
    assert _applied_events(project["id"]) == 0


def test_a_lock_writes_the_value_and_refuses_the_projects_change_naming_the_profile(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Lock Co")
    profile = _create(client, token, org["id"], "House rules", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "lock")])
    assert _project_content(client, token, project["id"])["content_rule"] == "steps_required"

    weaker = _put_content(client, token, project["id"], "optional", status=409)
    cleared = _put_content(client, token, project["id"], None, status=409)

    assert "House rules" in weaker.json()["detail"] and "Steps required" in weaker.json()["detail"]
    assert "locked" in cleared.json()["detail"]
    assert _project_content(client, token, project["id"])["content_rule"] == "steps_required"
    _put_content(client, token, project["id"], "steps_required")

    _set_profile(client, token, org["id"], profile["id"], [])
    _put_content(client, token, project["id"], "optional")


def test_a_lock_on_a_mapping_refuses_only_the_entries_it_names(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Terms Co")
    profile = _create(client, token, org["id"], "Words", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(TERMS, {"stage": "Horizon"}, "lock")])
    assert _project_terms(client, token, project["id"]) == {"stage": "Horizon"}

    _terminology(client, token, project["id"], {"stage": "Phase"}, status=409)
    _terminology(client, token, project["id"], {}, status=409)
    _terminology(client, token, project["id"], {"stage": "Horizon", "project": "Programme"})

    assert _project_terms(client, token, project["id"]) == {"stage": "Horizon", "project": "Programme"}


def test_a_check_only_setting_is_reported_and_never_written(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Check Co")
    profile = _create(client, token, org["id"], "No AI", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(AI, "not_allowed", "check", "warning")])
    assert _results(client, token, project["id"])[f"setting|{AI}"]["state"] == "met"

    with SessionLocal() as db:
        row = db.get(Project, uuid.UUID(project["id"]))
        assert row is not None
        row.allow_ai_approvals = True
        db.commit()
        result = configuration_enforcement.reconcile_project(db, row, actor=None)
        assert result == []

    assert _results(client, token, project["id"])[f"setting|{AI}"]["state"] == "not_met"


def test_a_setting_of_a_module_that_is_off_reports_the_module_and_writes_nothing(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Off Co")
    profile = _create(client, token, org["id"], "Needs workflows", mode="default")
    resp = client.put(
        f"/api/v1/projects/{project['id']}/modules/{WORKFLOWS}/enablement", json={"enabled": False}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text

    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "lock")])

    result = _results(client, token, project["id"])[f"setting|{CONTENT}"]
    assert result["state"] == "module_off"
    with SessionLocal() as db:
        assert db.scalar(select(ConfigurationApplication).where(
            ConfigurationApplication.project_id == uuid.UUID(project["id"]),
        ).order_by(ConfigurationApplication.id)) is None


def test_a_scoring_default_is_applied_per_scheme_and_a_lock_refuses_the_projects_override(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Scoring Co")
    _enable_module(client, token, org["id"], "risk_management")
    model_url = f"/api/v1/projects/{project['id']}/scoring-schemes/risk"
    before = client.get(model_url, headers=auth_headers(token))
    assert before.status_code == 200, before.text
    profile = _create(client, token, org["id"], "Scoring", mode="default")

    _set_profile(client, token, org["id"], profile["id"], [_setting(SCORING, {"risk": "lxcxd"}, "lock")])

    assert client.get(model_url, headers=auth_headers(token)).json()["default_model_key"] == "lxcxd"
    refused = client.put(model_url + "/default-model", json={"model": "lxc"}, headers=auth_headers(token))
    assert refused.status_code == 409 and "Default scoring model" in refused.json()["detail"]
    assert _results(client, token, project["id"])[f"setting|{SCORING}"]["state"] == "met"


# --- modules -------------------------------------------------------------------------------------------------------------


def test_apply_switches_a_required_module_on_once_and_a_lock_keeps_it_on(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Module Co")
    off = client.put(
        f"/api/v1/projects/{project['id']}/modules/{COMPLIANCE}/enablement", json={"enabled": False}, headers=auth_headers(token),
    )
    assert off.status_code == 200, off.text
    profile = _create(client, token, org["id"], "Modules", mode="default")

    _set_profile(client, token, org["id"], profile["id"], [_row("module", COMPLIANCE) | {"enforcement": "apply"}])

    assert _module_state(client, token, project["id"], COMPLIANCE)["effective_enabled"] is True
    off_again = client.put(
        f"/api/v1/projects/{project['id']}/modules/{COMPLIANCE}/enablement", json={"enabled": False}, headers=auth_headers(token),
    )
    assert off_again.status_code == 200, off_again.text
    _set_profile(client, token, org["id"], profile["id"], [_row("module", COMPLIANCE) | {"enforcement": "apply"}])
    assert _module_state(client, token, project["id"], COMPLIANCE)["effective_enabled"] is False

    _set_profile(client, token, org["id"], profile["id"], [_row("module", COMPLIANCE) | {"enforcement": "lock"}])
    assert _module_state(client, token, project["id"], COMPLIANCE)["effective_enabled"] is True
    refused = client.put(
        f"/api/v1/projects/{project['id']}/modules/{COMPLIANCE}/enablement", json={"enabled": False}, headers=auth_headers(token),
    )
    assert refused.status_code == 409, refused.text


# --- authority -----------------------------------------------------------------------------------------------------------


def test_a_person_without_the_right_to_manage_the_projects_settings_applies_nothing(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Right Co")
    profile = _create(client, token, org["id"], "Right", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "apply")])
    with SessionLocal() as db:
        marker = db.scalars(select(ConfigurationApplication).where(
            ConfigurationApplication.project_id == uuid.UUID(project["id"]),
        ).order_by(ConfigurationApplication.id)).all()
        for row in marker:
            db.delete(row)
        db.commit()
    _put_content(client, token, project["id"], "optional")
    member_id = create_org_user(client, token, org["id"], "settings.member@example.com")
    client.post(f"/api/v1/projects/{project['id']}/roles", json={"user_id": member_id, "role": "member"}, headers=auth_headers(token))
    login(client, "settings.member@example.com", "Password123!")

    with SessionLocal() as db:
        member = db.get(User, uuid.UUID(member_id))
        project_row = db.get(Project, uuid.UUID(project["id"]))
        assert member is not None and project_row is not None
        results = configuration_enforcement.reconcile_project(db, project_row, actor=member)
        db.commit()

    assert [r.outcome for r in results] == ["skipped"]
    assert _project_content(client, token, project["id"])["content_rule"] == "optional"


# --- bundles and files ---------------------------------------------------------------------------------------------------


def test_a_profile_round_trips_its_setting_rows_and_skips_what_does_not_fit(client, admin_token):
    org, token, _ = _world(client, admin_token, "Setting Bundle Co")
    source = _create(client, token, org["id"], "Source", mode="default")
    copy = _create(client, token, org["id"], "Copy", mode="default")
    _set_profile(client, token, org["id"], source["id"], [_setting(STEPS, ["event"], "lock", "warning"), _setting(TERMS, {"stage": "Horizon"})])

    warnings: list[str] = []
    with SessionLocal() as db:
        entries = configuration_policy.export_rows(db, uuid.UUID(source["id"]))
        configuration_policy.import_rows(db, uuid.UUID(copy["id"]), entries, warnings.append)
        configuration_policy.import_rows(db, uuid.UUID(copy["id"]), [
            {"kind": "configuration_requirements", "requirement": "setting", "key": "core:no_such_setting", "value": "x"},
            {"kind": "configuration_requirements", "requirement": "setting", "key": CONTENT, "value": "sometimes"},
            {"kind": "configuration_requirements", "requirement": "setting", "key": CONTENT, "value": "optional", "enforcement": "sometimes"},
            {"kind": "configuration_requirements", "requirement": "setting", "key": AI, "value": "not_allowed", "enforcement": "lock"},
        ], warnings.append)
        db.commit()

    rows = client.get(_profile_url(org["id"], copy["id"]), headers=auth_headers(token)).json()["rows"]
    assert {(r["key"], r["enforcement"]) for r in rows} == {(STEPS, "lock"), (TERMS, "apply")}
    assert next(r for r in rows if r["key"] == STEPS)["value"] == ["event"]
    assert len(warnings) == 4 and all("was not imported" in w for w in warnings)


def test_a_profile_export_names_a_setting_by_key_and_never_a_secret(client, admin_token):
    org, token, _ = _world(client, admin_token, "Setting Export Co")
    profile = _create(client, token, org["id"], "Export", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(CONTENT, "steps_required", "lock")])
    with SessionLocal() as db:
        entry = configuration_policy.export_rows(db, uuid.UUID(profile["id"]))[0]

    assert entry == {
        "kind": "configuration_requirements", "requirement": "setting", "key": CONTENT, "sub_component": None,
        "level": "required", "enforcement": "lock", "value": "steps_required",
    }
    assert configuration_policy.row_key(entry) == f"setting|{CONTENT}|*"


def test_the_project_view_lists_the_requirements_with_their_current_value(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting View Co")
    profile = _create(client, token, org["id"], "View", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [_setting(TYPE_RULE, "required_on_create", "check")])

    view = _get_project(client, token, project["id"])

    result = next(r for r in view["results"] if r["key"] == TYPE_RULE)
    assert result["state"] == "not_met" and "creation" in result["required"] and result["enforcement"] == "check"
    assert "optional" in result["current"] and any(s["key"] == TYPE_RULE for s in view["settings"])


def test_the_locks_read_names_the_profile_and_the_value_for_any_member_and_nothing_else(client, admin_token):
    org, token, project = _world(client, admin_token, "Setting Locks Co")
    profile = _create(client, token, org["id"], "House rules", mode="default")
    _set_profile(client, token, org["id"], profile["id"], [
        _setting(CONTENT, "steps_required", "lock"), _setting(TYPE_RULE, "required_on_create", "apply"), _setting(AI, "not_allowed", "check"),
    ])
    member_id = create_org_user(client, token, org["id"], "locks.member@example.com")
    client.post(f"/api/v1/projects/{project['id']}/roles", json={"user_id": member_id, "role": "member"}, headers=auth_headers(token))
    member = login(client, "locks.member@example.com", "Password123!")

    resp = client.get(f"/api/v1/projects/{project['id']}/configuration-locks", headers=auth_headers(member))

    assert resp.status_code == 200, resp.text
    assert resp.json() == [{
        "key": CONTENT, "name": "Workflow flow check", "sources": ["House rules"], "required": "Steps required", "value": "steps_required",
    }]
    outsider = create_org_user(client, token, org["id"], "locks.outsider@example.com")
    assert outsider
    assert client.get(
        f"/api/v1/projects/{project['id']}/configuration-locks", headers=auth_headers(login(client, "locks.outsider@example.com", "Password123!")),
    ).status_code in (403, 404)
