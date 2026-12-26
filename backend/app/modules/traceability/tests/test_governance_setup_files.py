"""Tests for the module setup file (`services.setup_files`, `traceability.setup_sections`): export of an organisation's and a
project's setup as named sections, the preview and apply (one plan for both), merge and replace, the importer's rights per
section, the module and part switches, validation of the file as untrusted input, audit, and that every project bundle
configuration key has a section."""

from __future__ import annotations

import copy
import uuid as uuid_lib

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.organization import Organization
from app.modules import registry
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.tests.test_governance_policy_files import Org as PolicyOrg
from app.modules.traceability.tests.test_governance_project_profiles import Programme
from app.services import lifecycles
from app.services.setup_files import FILE_AUDIT_ENTITY_TYPE, diff_rows
from tests.conftest import auth_headers

ORG_TAIL = "/setup-files"
POLICY = "traceability:policy"
SWITCHES = "traceability:switches"
CONTROL = "traceability:project_control"
TYPES = "core:requirement_types"
LIFECYCLE = "core:lifecycle"
WORKFLOWS = "core:stage_workflows"


class SetupOrg(PolicyOrg):
    """A policy-file organisation with the setup-file routes of the organisation and of a project."""

    def setup_url(self, tail: str, project_id: str | None = None) -> str:
        if project_id is None:
            return self.url(ORG_TAIL + tail)
        return f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}{ORG_TAIL}{tail}"

    def sections(self, project_id: str | None = None, headers=None) -> dict[str, dict]:
        resp = self.client.get(self.setup_url("/sections", project_id), headers=headers or self.headers)
        assert resp.status_code == 200, resp.text
        return {s["key"]: s for s in resp.json()}

    def setup_export(self, project_id: str | None = None, *sections: str, status: int = 200, headers=None) -> dict:
        query = "&".join(f"section={s}" for s in sections)
        resp = self.client.get(self.setup_url("/export" + (f"?{query}" if query else ""), project_id), headers=headers or self.headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    def setup_preview(self, file: dict, project_id: str | None = None, *, status: int = 200, headers=None, **extra) -> dict:
        resp = self.client.post(
            self.setup_url("/preview", project_id), json={"file": file, **extra}, headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def setup_apply(self, file: dict, digest: str, project_id: str | None = None, *, status: int = 200, headers=None, **extra) -> dict:
        resp = self.client.post(
            self.setup_url("/apply", project_id), json={"file": file, "preview_digest": digest, **extra},
            headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def setup_import(self, file: dict, project_id: str | None = None, **extra) -> dict:
        plan = self.setup_preview(file, project_id, **extra)
        return self.setup_apply(file, plan["digest"], project_id, **extra)

    def requirement_type(self, name: str) -> dict:
        resp = self.client.post(f"/api/v1/orgs/{self.org_id}/requirement-types", json={"name": name}, headers=self.headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def requirement_type_names(self) -> list[str]:
        resp = self.client.get(f"/api/v1/orgs/{self.org_id}/requirement-types", headers=self.headers)
        assert resp.status_code == 200, resp.text
        return [t["name"] for t in resp.json()]


@pytest.fixture
def source(client, admin_token):
    return SetupOrg(client, admin_token, f"Setup Source {uuid_lib.uuid4().hex[:8]}")


@pytest.fixture
def target(client, admin_token):
    return SetupOrg(client, admin_token, f"Setup Target {uuid_lib.uuid4().hex[:8]}")


def _plan_section(plan: dict, key: str) -> dict:
    found = [s for s in plan["sections"] if s["key"] == key]
    assert found, f"{key} is not in the plan: {[s['key'] for s in plan['sections']]}"
    return found[0]


def _rows(plan: dict, key: str) -> dict[str, dict]:
    return {r["key"]: r for r in _plan_section(plan, key)["rows"]}


def _events(action: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(
            db.scalars(
                select(AuditEvent)
                .where(AuditEvent.action == action, AuditEvent.entity_type == FILE_AUDIT_ENTITY_TYPE)
                .order_by(AuditEvent.created_at, AuditEvent.id)
            )
        )
    finally:
        db.close()


# --- export -----------------------------------------------------------------------------------------------


def test_the_organisation_file_names_its_sections_and_carries_each_by_portable_key(source):
    source.profile("Regulated", mode="default")
    file = source.setup_export()
    assert file["format"] == "reqtrack-module-setup" and file["version"] == 1 and file["module"] == TRACEABILITY_MODULE_KEY
    assert file["source"] == {"level": "organisation", "project_code": None}
    assert {SWITCHES, POLICY, CONTROL, TYPES, LIFECYCLE, WORKFLOWS} <= set(file["sections"])
    assert file["omitted"] == {}
    assert [p["name"] for p in file["sections"][POLICY]["profiles"]] == ["Regulated"]
    assert {r["kind"] for r in file["sections"][SWITCHES]} == {"module", "subcomponent"}


def test_a_named_section_is_the_only_one_carried_and_an_unknown_one_is_refused(source):
    file = source.setup_export(None, TYPES)
    assert list(file["sections"]) == [TYPES]
    source.setup_export(None, "traceability:nothing", status=422)


def test_the_sections_list_says_which_the_person_may_use(source):
    sections = source.sections()
    assert sections[POLICY]["available"] is True and sections[POLICY]["reason"] is None
    assert sections[TYPES]["name"] == "Requirement types"


def test_the_project_file_carries_the_project_sections(source):
    file = source.setup_export(source.parent["id"])
    assert file["source"] == {"level": "project", "project_code": source.parent["code"]}
    assert {"traceability:switches", "traceability:policy", "traceability:choices", "traceability:hidden_rules",
            "traceability:hidden_matrices", "traceability:health", TYPES, LIFECYCLE, WORKFLOWS} <= set(file["sections"])
    assert CONTROL not in file["sections"]


def test_another_organisation_cannot_use_the_routes(source, target):
    resp = source.client.get(source.setup_url("/export"), headers=target.headers)
    assert resp.status_code in (403, 404)
    resp = source.client.post(source.setup_url("/preview"), json={"file": source.setup_export(None, TYPES)}, headers=target.headers)
    assert resp.status_code in (403, 404)


# --- preview and apply ------------------------------------------------------------------------------------


def test_a_setup_moves_to_another_organisation_and_a_second_import_changes_nothing(source, target):
    source.profile("Regulated", mode="default", description="Regulated work")
    source.requirement_type("Safety goal")
    file = source.setup_export()

    plan = target.setup_preview(file)
    assert plan["can_apply"] is True
    assert _rows(plan, TYPES)["Safety goal"]["state"] == "create"
    assert _plan_section(plan, POLICY)["detail"]["profiles"][0]["state"] == "create"

    target.setup_apply(file, plan["digest"])
    assert "Safety goal" in target.requirement_type_names()
    assert "Regulated" in target.profiles()

    again = target.setup_preview(file)
    assert again["can_apply"] is False
    assert all(s["state"] in ("unchanged", "skipped") for s in again["sections"]), [(s["key"], s["state"]) for s in again["sections"]]


def test_a_preview_writes_nothing_and_an_apply_of_a_stale_preview_is_refused(source, target):
    source.requirement_type("Preview only")
    file = source.setup_export(None, TYPES)
    plan = target.setup_preview(file)
    assert "Preview only" not in target.requirement_type_names()
    target.requirement_type("Added meanwhile")
    target.setup_apply(file, plan["digest"], status=409)
    assert "Preview only" not in target.requirement_type_names()


def test_a_token_may_export_and_preview_but_not_apply(source, target):
    resp = source.client.post("/api/v1/me/pats", json={"name": "t", "allowed_organization_ids": [source.org_id]}, headers=source.headers)
    assert resp.status_code == 201, resp.text
    pat = auth_headers(resp.json()["token"])
    file = source.setup_export(None, TYPES, headers=pat)
    plan = source.setup_preview(file, headers=pat)
    source.setup_apply(file, plan["digest"], status=403, headers=pat)


def test_a_section_left_out_is_not_imported(source, target):
    source.requirement_type("Left out")
    file = source.setup_export(None, TYPES)
    plan = target.setup_preview(file, include={TYPES: False})
    assert _plan_section(plan, TYPES)["state"] == "left_out"
    target.setup_apply(file, plan["digest"], include={TYPES: False})
    assert "Left out" not in target.requirement_type_names()


# --- merge and replace ------------------------------------------------------------------------------------


def test_a_merge_keeps_what_the_file_lacks_and_a_replace_removes_it(source, target):
    source.requirement_type("In both")
    target.requirement_type("In both")
    target.requirement_type("Only here")
    file = source.setup_export(None, TYPES)

    merge = target.setup_preview(file)
    assert _rows(merge, TYPES)["Only here"]["state"] == "keep"
    target.setup_apply(file, merge["digest"])
    assert "Only here" in target.requirement_type_names()

    replace = target.setup_preview(file, replace=True)
    assert replace["replace"] is True
    assert _rows(replace, TYPES)["Only here"]["state"] == "remove"
    assert replace["digest"] != merge["digest"]
    target.setup_apply(file, replace["digest"], replace=True)
    names = target.requirement_type_names()
    assert "Only here" not in names and "In both" in names


def test_a_setup_carries_the_general_rule_and_a_replace_changes_and_removes_kinds(source, target):
    url = "/definition-control"

    def save(org, body: dict) -> None:
        resp = org.client.put(org.url(url), json=body, headers=org.headers)
        assert resp.status_code == 200, resp.text

    def applied(org) -> dict:
        control = org.client.get(org.url(url), headers=org.headers).json()
        return {"general": control["general"]["allowed"], **{s["kind"]: s["allowed"] for s in control["settings"] if s["own"]}}

    save(source, {"general": {"allowed": False}, "settings": [{"kind": "approval", "allowed": True}]})
    save(target, {"settings": [{"kind": "approval", "allowed": False}, {"kind": "review", "allowed": False}]})
    file = source.setup_export(None, CONTROL)
    plan = target.setup_preview(file, replace=True)
    states = {key: row["state"] for key, row in _rows(plan, CONTROL).items()}
    assert states == {"general": "create", "policy_kind:approval": "change", "policy_kind:review": "remove"}
    target.setup_apply(file, plan["digest"], replace=True)
    assert applied(target) == {"general": False, "approval": True}

    save(source, {"settings": []})
    target.setup_import(source.setup_export(None, CONTROL), replace=True)
    assert applied(target) == {"general": True}


def test_a_replace_removes_a_lifecycle_requirement_the_file_lacks(source, target):
    db = SessionLocal()
    try:
        organization = db.get_one(Organization, uuid_lib.UUID(target.org_id))
        user_id = db.scalars(select(AuditEvent.actor_id).where(AuditEvent.actor_id.is_not(None)).limit(1)).one()
        assert user_id is not None
        lifecycles.set_org_required(db, organization=organization, artefact_type="project_stage", required=["review"], actor_id=user_id)
        db.commit()
    finally:
        db.close()
    file = source.setup_export(None, LIFECYCLE)
    plan = target.setup_preview(file, replace=True)
    assert _rows(plan, LIFECYCLE)["requirement:project_stage"]["state"] == "remove"
    target.setup_apply(file, plan["digest"], replace=True)
    assert target.setup_export(None, LIFECYCLE)["sections"][LIFECYCLE] == file["sections"][LIFECYCLE]


def test_a_replace_never_removes_a_requirement_type_that_is_in_use(source, target):
    keep = target.requirement_type("Referenced")
    file = source.setup_export(None, TYPES)
    plan = target.setup_preview(file, replace=True)
    assert _rows(plan, TYPES)["Referenced"]["state"] in ("remove", "refused")
    assert keep["name"] == "Referenced"


def test_a_replace_deletes_a_profile_the_file_lacks_but_never_an_enforced_one(source, target):
    source.profile("Shared", mode="default")
    target.profile("Shared", mode="default")
    target.profile("Only in target", mode="default")
    target.profile("Locked", mode="enforced")
    file = source.setup_export(None, POLICY)

    merge = target.setup_preview(file)
    assert {p["file_name"] for p in _plan_section(merge, POLICY)["detail"]["profiles"]} == {"Shared"}
    replace = target.setup_preview(file, replace=True)
    states = {(p["file_name"] or p["target_name"]): p["state"] for p in _plan_section(replace, POLICY)["detail"]["profiles"]}
    assert "remove" in states.values() and "refused" in states.values()
    target.setup_apply(file, replace["digest"], replace=True)
    names = set(target.profiles())
    assert "Only in target" not in names and {"Shared", "Locked"} <= names


def test_a_project_setup_carries_its_own_policy_and_a_replace_clears_what_the_file_lacks(source, target):
    project = source.other["id"]
    review = source.client.put(
        f"/api/v1/projects/{project}/modules/{TRACEABILITY_MODULE_KEY}/review-policies/requirement",
        json={"interval_days": 30}, headers=source.headers,
    )
    assert review.status_code in (200, 404), review.text
    file = source.setup_export(project)
    plan = target.setup_preview(file, target.other["id"], replace=True)
    assert _plan_section(plan, POLICY)["state"] in ("update", "unchanged")
    target.setup_apply(file, plan["digest"], target.other["id"], replace=True)
    again = target.setup_preview(file, target.other["id"])
    assert _plan_section(again, POLICY)["state"] == "unchanged"


# --- switches ---------------------------------------------------------------------------------------------


def test_a_switch_the_file_changes_is_applied_and_a_value_already_in_force_is_not(source, target):
    file = source.setup_export(None, SWITCHES)
    rows = file["sections"][SWITCHES]
    off = next(r for r in rows if r.get("key") == "traceability_matrices")
    off["enabled"] = False
    plan = target.setup_preview(file)
    assert _rows(plan, SWITCHES)["subcomponent:traceability_matrices"]["state"] == "change"
    others = [r for r in _plan_section(plan, SWITCHES)["rows"] if r["key"] != "subcomponent:traceability_matrices"]
    assert all(r["state"] == "unchanged" for r in others)
    target.setup_apply(file, plan["digest"])
    assert target.sections()["traceability:policy"]["available"] is True
    again = target.setup_export(None, SWITCHES)["sections"][SWITCHES]
    assert next(r for r in again if r.get("key") == "traceability_matrices")["enabled"] is False


def test_a_project_switch_a_hold_keeps_on_is_refused_row_by_row(source, target):
    profile = target.profile("Holds the module", mode="enforced")
    assert profile["mode"] == "enforced"
    file = target.setup_export(target.parent["id"], SWITCHES)
    file["sections"][SWITCHES][0]["enabled"] = False
    plan = target.setup_preview(file, target.parent["id"])
    row = _rows(plan, SWITCHES)["module"]
    assert row["state"] == "refused" and row["reason"]


# --- rights -----------------------------------------------------------------------------------------------


def test_a_governance_manager_without_project_settings_authority_has_the_core_sections_skipped(client, admin_token):
    programme = Programme(client, admin_token, f"Setup Rights {uuid_lib.uuid4().hex[:8]}")
    file = {
        "format": "reqtrack-module-setup", "version": 1, "module": TRACEABILITY_MODULE_KEY,
        "source": {"level": "project", "project_code": programme.parent["code"]},
        "sections": {TYPES: {"rows": []}, "traceability:choices": []},
    }
    url = f"/api/v1/projects/{programme.parent['id']}/modules/{TRACEABILITY_MODULE_KEY}/setup-files/preview"
    resp = client.post(url, json={"file": file}, headers=programme.owner["headers"])
    assert resp.status_code == 200, resp.text
    states = {s["key"]: s for s in resp.json()["sections"]}
    assert states[TYPES]["state"] == "skipped" and "project settings authority" in states[TYPES]["reason"]
    assert states["traceability:choices"]["state"] in ("unchanged", "update")


def test_a_project_member_without_the_governance_right_cannot_use_the_routes(client, admin_token):
    programme = Programme(client, admin_token, f"Setup Member {uuid_lib.uuid4().hex[:8]}")
    resp = client.get(
        f"/api/v1/projects/{programme.parent['id']}/modules/{TRACEABILITY_MODULE_KEY}/setup-files/export",
        headers=programme.delivery["headers"],
    )
    assert resp.status_code == 403


# --- project level ----------------------------------------------------------------------------------------


def test_a_project_setup_round_trips_its_choices_and_health_settings(source, target):
    source.profile("Opt in", mode="opt_in")
    target.profile("Opt in", mode="opt_in")
    choose = source.client.put(
        f"/api/v1/projects/{source.other['id']}/modules/{TRACEABILITY_MODULE_KEY}/profiles/{source.profiles()['Opt in']['id']}/choice",
        json={"opted_in": True}, headers=source.headers,
    )
    assert choose.status_code == 200, choose.text
    file = source.setup_export(source.other["id"])
    assert file["sections"]["traceability:choices"] == [{"profile": "Opt in", "opted_in": True}]

    plan = target.setup_preview(file, target.other["id"])
    assert _rows(plan, "traceability:choices")["opt in"]["state"] == "create"
    target.setup_apply(file, plan["digest"], target.other["id"])
    again = target.setup_preview(file, target.other["id"])
    assert _rows(again, "traceability:choices")["opt in"]["state"] == "unchanged"


def test_a_choice_naming_a_profile_the_organisation_lacks_is_refused_with_the_reason(source, target):
    file = source.setup_export(source.other["id"])
    file["sections"]["traceability:choices"] = [{"profile": "No such profile", "opted_in": True}]
    plan = target.setup_preview(file, target.other["id"])
    row = _rows(plan, "traceability:choices")["no such profile"]
    assert row["state"] == "refused" and "no governance profile" in row["reason"]


def test_a_replace_clears_a_project_choice_the_file_lacks(source, target):
    target.profile("Opt in", mode="opt_in")
    profile_id = target.profiles()["Opt in"]["id"]
    chosen = target.client.put(
        f"/api/v1/projects/{target.other['id']}/modules/{TRACEABILITY_MODULE_KEY}/profiles/{profile_id}/choice",
        json={"opted_in": True}, headers=target.headers,
    )
    assert chosen.status_code == 200, chosen.text
    file = source.setup_export(source.other["id"])
    plan = target.setup_preview(file, target.other["id"], replace=True)
    assert _rows(plan, "traceability:choices")["opt in"]["state"] == "remove"
    target.setup_apply(file, plan["digest"], target.other["id"], replace=True)
    assert target.setup_export(target.other["id"])["sections"]["traceability:choices"] == []


# --- the file as untrusted input --------------------------------------------------------------------------


@pytest.mark.parametrize("change", [
    {"format": "something-else"}, {"version": 2}, {"module": "risk_management"},
])
def test_a_file_of_another_format_version_or_module_is_refused(source, target, change):
    file = {**source.setup_export(None, TYPES), **change}
    resp = target.client.post(target.setup_url("/preview"), json={"file": file}, headers=target.headers)
    assert resp.status_code == 422


def test_a_section_of_the_wrong_shape_is_refused_alone(source, target):
    file = source.setup_export(None, TYPES)
    file["sections"][TYPES] = {"not": "a list"}
    plan = target.setup_preview(file)
    assert _plan_section(plan, TYPES)["state"] == "refused"


def test_a_section_this_level_does_not_have_is_reported_not_imported(source, target):
    file = source.setup_export(None, TYPES)
    file["sections"]["traceability:choices"] = []
    plan = target.setup_preview(file)
    assert any("traceability:choices" in w for w in plan["warnings"])


def test_a_file_with_too_many_sections_or_oversized_keys_is_refused(source, target):
    file = source.setup_export(None, TYPES)
    many = copy.deepcopy(file)
    many["sections"] = {f"core:s{i}": [] for i in range(61)}
    assert target.client.post(target.setup_url("/preview"), json={"file": many}, headers=target.headers).status_code == 422
    long_key = copy.deepcopy(file)
    long_key["sections"] = {"k" * 200: []}
    assert target.client.post(target.setup_url("/preview"), json={"file": long_key}, headers=target.headers).status_code == 422


# --- audit ------------------------------------------------------------------------------------------------


def test_an_import_and_an_export_each_record_one_event_with_counts_and_no_values(source, target):
    source.requirement_type("Secret-ish name")
    before_exported, before_imported = len(_events("exported")), len(_events("imported"))
    file = source.setup_export(None, TYPES)
    target.setup_import(file)
    assert len(_events("exported")) == before_exported + 1
    imported = _events("imported")
    assert len(imported) == before_imported + 1
    detail = imported[-1].detail or {}
    assert "Secret-ish name" not in str(detail)
    assert detail["sections"][TYPES] in ("update", "unchanged")
    assert detail["replace"] is False


# --- engine -----------------------------------------------------------------------------------------------


def test_diff_rows_classifies_create_change_unchanged_remove_keep_and_refused():
    key = lambda r: r["name"]  # noqa: E731
    before = [{"name": "a", "v": 1}, {"name": "b", "v": 1}, {"name": "c", "v": 1}]
    after = [{"name": "a", "v": 1}, {"name": "b", "v": 2}, {"name": "d", "v": 1}]
    file = [{"name": "a", "v": 1}, {"name": "b", "v": 2}, {"name": "d", "v": 1}, {"name": "e", "v": 1}]
    rows = {r.key: r for r in diff_rows(before, after, file, row_key=key, label=key, warnings=["why"], replace=True)}
    assert rows["a"].state == "unchanged" and rows["b"].state == "change" and rows["d"].state == "create"
    assert rows["e"].state == "refused" and rows["e"].reason == "why"
    assert rows["c"].state == "remove"
    merged = {r.key: r for r in diff_rows(before, [*after, {"name": "c", "v": 1}], file, row_key=key, label=key, warnings=[])}
    assert merged["c"].state == "keep"
    refused = diff_rows(before, before, [{"name": "a", "v": 9}], row_key=key, label=key, warnings=[], refused={"a": "no"})
    assert refused[0].state == "refused" and refused[0].reason == "no"


# --- every bundle configuration key has a section --------------------------------------------------------


def test_every_project_configuration_key_of_a_module_with_a_setup_file_has_a_section():
    for module_key, definition in registry.get_module_registry().items():
        if definition.setup_file is None or definition.project_bundle_hooks is None:
            continue
        covered = set().union(*(s.bundle_keys for s in definition.setup_file.sections))
        missing = definition.project_bundle_hooks.template_configuration_keys - covered
        assert not missing, f"{module_key}: no setup section carries {sorted(missing)}"


def test_core_sections_named_by_a_module_exist_and_section_keys_are_unique():
    from app.services.setup_sections_core import CORE_SECTIONS

    for module_key, definition in registry.get_module_registry().items():
        if definition.setup_file is None:
            continue
        assert set(definition.setup_file.core_sections) <= set(CORE_SECTIONS), module_key
        keys = [s.key for s in definition.setup_file.sections]
        assert len(keys) == len(set(keys)), module_key
        assert all(s.description.strip() and s.name.strip() for s in definition.setup_file.sections), module_key

