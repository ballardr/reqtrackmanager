"""Tests for governance policy files (`policy_file`, `policy_file_router`): export of an organisation's profiles and of a
project's own profiles and policy, the import preview and apply (one plan for both), the additions-only rule on an
Enforced profile, project matching by code, the importer's rights and the organisation's control of what a project
defines, validation of the file as untrusted input, audit, and that a contributor joins the file by registering."""

from __future__ import annotations

import copy
import uuid as uuid_lib

import pytest
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules import registry
from app.modules.traceability import policy_file
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.models import (
    GovernanceProfile,
    GovernanceProfileExemption,
    GovernanceProfileTarget,
    GovernanceTraceabilityRule,
)
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from app.modules.traceability.tests.test_governance_project_profiles import Programme
from app.modules.traceability.tests.test_traceability_rules import _add_profile_rule, _body
from tests.conftest import auth_headers, create_org_user, create_project, login

ORG = "/api/v1/orgs/{org}/modules/traceability"
BASELINE = "traceability:baseline"
REVIEW = "traceability:review"
RULES = "traceability:traceability_rules"
DESCRIPTION_FIELD = {"artefact_type": "requirement", "field_key": "description"}


def _baseline_settings(fields=(), stage=True) -> dict:
    return {
        "applies_to_stage": stage, "applies_to_manual": False, "approval_checks": "off", "notify_managers": True,
        "checks": [], "required_fields": list(fields),
    }


class Org:
    """An organisation with the module on, an administrator, a parent project with a child and an unrelated project."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.org, self.token = _setup(client, admin_token, name)
        self.org_id = self.org["id"]
        self.headers = auth_headers(self.token)
        self.parent = create_project(client, self.token, self.org_id, "Parent", can_be_parent=True)
        self.child = create_project(client, self.token, self.org_id, "Child", parent_project_id=self.parent["id"])
        self.other = create_project(client, self.token, self.org_id, "Other")

    def url(self, tail: str) -> str:
        return ORG.format(org=self.org_id) + tail

    def profile(self, name: str, **kwargs) -> dict:
        return _create(self.client, self.token, self.org_id, name, **kwargs)

    def set_baseline(self, profile_id: str, **kwargs) -> None:
        resp = self.client.put(self.url(f"/profiles/{profile_id}/baseline"), json=_baseline_settings(**kwargs), headers=self.headers)
        assert resp.status_code == 200, resp.text

    def set_review(self, profile_id: str, days: int) -> None:
        resp = self.client.put(
            self.url(f"/profiles/{profile_id}/review/requirement"), json={"interval_days": days}, headers=self.headers,
        )
        assert resp.status_code == 200, resp.text

    def export(self, *profile_ids: str, status: int = 200, headers=None) -> dict:
        query = "&".join(f"profile_id={p}" for p in profile_ids)
        resp = self.client.get(self.url("/policy-files/export" + (f"?{query}" if query else "")), headers=headers or self.headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    def body(self, file: dict, selections=(), **extra) -> dict:
        return {"file": file, "selections": list(selections), **extra}

    def preview(self, file: dict, selections=(), status: int = 200, headers=None, **extra) -> dict:
        resp = self.client.post(
            self.url("/policy-files/preview"), json=self.body(file, selections, **extra), headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def apply(self, file: dict, digest: str, selections=(), status: int = 200, headers=None, **extra) -> dict:
        resp = self.client.post(
            self.url("/policy-files/apply"), json={**self.body(file, selections, **extra), "preview_digest": digest},
            headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def import_file(self, file: dict, selections=(), **extra) -> dict:
        plan = self.preview(file, selections, **extra)
        return self.apply(file, plan["digest"], selections, **extra)

    def profiles(self) -> dict[str, dict]:
        resp = self.client.get(self.url("/profiles"), headers=self.headers)
        assert resp.status_code == 200, resp.text
        return {p["name"]: p for p in resp.json()}


@pytest.fixture
def org(client, admin_token):
    return Org(client, admin_token, f"Policy Files {uuid_lib.uuid4().hex[:8]}")


def _rows(plan: dict, profile: str | None = None) -> dict[tuple[str, str], dict]:
    """The plan's rows by (policy key, row key)."""
    entries = [p for p in plan["profiles"] if profile is None or p["file_name"] == profile]
    return {(r["policy_key"], r["row_key"]): r for p in entries for r in p["rows"]}


def _count(model) -> int:
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(model)) or 0
    finally:
        db.close()


def _events(action: str, entity_type: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action, AuditEvent.entity_type == entity_type)))
    finally:
        db.close()


# --- export -----------------------------------------------------------------------------------------


def test_export_carries_a_profile_with_its_reach_exemptions_and_policy_by_project_code(org):
    profile = org.profile("Regulated", mode="enforced", target_kind="selected_projects", targets=[
        {"project_id": org.parent["id"], "include_children": True},
    ], description="Regulated work")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    org.set_review(profile["id"], 30)
    resp = org.client.post(
        org.url(f"/profiles/{profile['id']}/exemptions"),
        json={"project_id": org.other["id"], "include_children": False, "reason": "Pilot"}, headers=org.headers,
    )
    assert resp.status_code == 200, resp.text
    file = org.export()
    assert file["format"] == policy_file.FORMAT and file["version"] == policy_file.VERSION
    assert file["source"] == {"level": "organisation", "project_code": None}
    (entry,) = file["profiles"]
    assert entry["name"] == "Regulated" and entry["mode"] == "enforced" and entry["description"] == "Regulated work"
    assert entry["targets"] == [{"project_code": org.parent["code"], "include_children": True}]
    assert entry["exemptions"] == [{"project_code": org.other["code"], "include_children": False, "reason": "Pilot"}]
    assert set(entry["policies"]) == {BASELINE, REVIEW}
    assert "own_policies" not in file


def test_export_of_named_profiles_only_and_a_profile_of_another_organisation_is_refused(client, admin_token, org):
    one, two = org.profile("One", mode="default"), org.profile("Two", mode="default")
    assert [p["name"] for p in org.export(one["id"])["profiles"]] == ["One"]
    assert [p["name"] for p in org.export()["profiles"]] == ["One", "Two"]
    other = Org(client, admin_token, f"Policy Files Other {uuid_lib.uuid4().hex[:8]}")
    other_profile = other.profile("Foreign", mode="default")
    org.export(other_profile["id"], status=422)
    assert two["id"]


def test_export_is_audited_with_counts_and_no_values(org):
    profile = org.profile("Audited", mode="default")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    org.export()
    events = [e for e in _events("exported", policy_file.FILE_AUDIT_ENTITY_TYPE) if str(e.organization_id) == org.org_id]
    assert len(events) == 1 and events[0].detail == {"profiles": 1, "rows": 1, "by_token": False}


def test_an_administrator_of_another_organisation_cannot_export_preview_or_apply(client, org, admin_token):
    file = org.export()
    outsider = Org(client, admin_token, f"Policy Files Outsider {uuid_lib.uuid4().hex[:8]}")
    # An administrator of another organisation has no right here, and the organisation is not disclosed to them.
    org.export(status=404, headers=outsider.headers)
    org.preview(file, status=404, headers=outsider.headers)
    org.apply(file, "0" * 64, status=404, headers=outsider.headers)


def test_a_plain_organisation_member_cannot_export_preview_or_apply(client, org):
    email = f"member_{uuid_lib.uuid4().hex[:8]}@example.com"
    create_org_user(client, org.token, org.org_id, email)
    member = auth_headers(login(client, email, "Password123!"))
    file = org.export()
    org.export(status=403, headers=member)
    org.preview(file, status=403, headers=member)
    org.apply(file, "0" * 64, status=403, headers=member)


def test_a_token_may_export_and_preview_but_not_apply(client, org):
    resp = client.post("/api/v1/me/pats", json={"name": "t", "allowed_organization_ids": [org.org_id]}, headers=org.headers)
    assert resp.status_code == 201, resp.text
    pat = auth_headers(resp.json()["token"])
    org.profile("Token", mode="default")
    file = org.export(headers=pat)
    plan = org.preview(file, headers=pat)
    org.apply(file, plan["digest"], status=403, headers=pat)
    exported = [e for e in _events("exported", policy_file.FILE_AUDIT_ENTITY_TYPE) if str(e.organization_id) == org.org_id]
    assert [(e.detail or {})["by_token"] for e in exported] == [True]


# --- preview and apply ------------------------------------------------------------------------------


def test_a_file_round_trips_through_preview_and_apply_into_a_fresh_organisation_profile(org):
    profile = org.profile("Regulated", mode="enforced", target_kind="selected_projects", targets=[
        {"project_id": org.parent["id"], "include_children": True},
    ])
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    org.set_review(profile["id"], 30)
    file = org.export()
    # Remove the profile, then bring it back from the file.
    assert org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers).status_code == 204
    assert org.profiles() == {}
    plan = org.preview(file)
    assert org.profiles() == {}, "a preview writes nothing"
    assert plan["can_apply"] and plan["counts"]["profile_create"] == 1 and plan["counts"]["row_create"] == 2
    (entry,) = plan["profiles"]
    assert entry["state"] == "create" and {r["state"] for r in entry["rows"]} == {"create"}
    org.apply(file, plan["digest"])
    again = org.export()
    assert again == file


def test_applying_a_second_time_changes_nothing(org):
    profile = org.profile("Twice", mode="default")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    file = org.export()
    org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers)
    org.import_file(file)
    plan = org.preview(file)
    assert not plan["can_apply"] and plan["profiles"][0]["state"] == "unchanged"
    assert {r["state"] for r in plan["profiles"][0]["rows"]} == {"unchanged"}


def test_an_apply_refuses_a_preview_the_data_has_moved_away_from(org):
    profile = org.profile("Late", mode="default")
    file = org.export()
    org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers)
    plan = org.preview(file)
    org.profile("Late", mode="opt_in")  # another person creates it between preview and apply
    org.apply(file, plan["digest"], status=409)
    assert org.profiles()["Late"]["mode"] == "opt_in"


def test_a_changed_row_shows_before_and_after_and_the_file_never_removes_a_row(org):
    profile = org.profile("Evolving", mode="default")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    org.set_review(profile["id"], 30)
    file = org.export()
    changed = copy.deepcopy(file)
    changed["profiles"][0]["policies"][BASELINE][0]["applies_to_manual"] = True
    del changed["profiles"][0]["policies"][REVIEW]  # a row the file lacks is left alone
    plan = org.preview(changed)
    rows = _rows(plan)
    baseline = rows[(BASELINE, "baseline")]
    assert baseline["state"] == "change"
    assert baseline["before"]["applies_to_manual"] is False and baseline["after"]["applies_to_manual"] is True
    assert (REVIEW, "requirement") not in rows
    org.apply(changed, plan["digest"])
    exported = org.export()["profiles"][0]["policies"]
    assert exported[BASELINE][0]["applies_to_manual"] is True and exported[REVIEW][0]["interval_days"] == 30


def test_selections_send_a_file_profile_to_an_existing_profile_or_a_new_name_or_leave_it_out(org):
    source = org.profile("Source", mode="default")
    org.set_review(source["id"], 14)
    target = org.profile("Target", mode="default")
    file = org.export(source["id"])
    plan = org.preview(file, [{"file_name": "Source", "target_name": "Target"}])
    assert plan["profiles"][0]["target_name"] == "Target" and plan["profiles"][0]["state"] == "update"
    org.apply(file, plan["digest"], [{"file_name": "Source", "target_name": "Target"}])
    assert org.export(target["id"])["profiles"][0]["policies"][REVIEW][0]["interval_days"] == 14
    created = org.import_file(file, [{"file_name": "Source", "target_name": "Copy"}])
    assert created["profiles"][0]["state"] == "create" and "Copy" in org.profiles()
    left_out = org.preview(file, [{"file_name": "Source", "include": False}])
    assert left_out["profiles"][0]["state"] == "left_out" and not left_out["can_apply"]


# --- the rules an import keeps --------------------------------------------------------------------


def test_an_enforced_profile_takes_only_additions(org):
    profile = org.profile("Binding", mode="enforced")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    file = org.export()
    edited = copy.deepcopy(file)
    entry = edited["profiles"][0]
    entry["policies"][BASELINE][0]["applies_to_manual"] = True          # changes an existing row
    entry["policies"][REVIEW] = [{"kind": "review", "artefact_type": "requirement", "interval_days": 45}]  # adds one
    entry["mode"] = "opt_in"                                            # loosens the mode
    entry["exemptions"] = [{"project_code": org.other["code"], "include_children": False, "reason": "Pilot"}]
    plan = org.preview(edited)
    (result,) = plan["profiles"]
    rows = _rows(plan)
    assert rows[(BASELINE, "baseline")]["state"] == "refused"
    assert rows[(REVIEW, "requirement")]["state"] == "create"
    assert [(f["field"], f["state"]) for f in result["fields"]] == [("mode", "refused")]
    assert [(r["kind"], r["state"]) for r in result["reach"]] == [("exemption", "refused")]
    org.apply(edited, plan["digest"])
    after = org.export()["profiles"][0]
    assert after["mode"] == "enforced" and after["exemptions"] == []
    assert after["policies"][BASELINE][0]["applies_to_manual"] is False
    assert after["policies"][REVIEW][0]["interval_days"] == 45


def test_an_unchanged_row_of_an_enforced_profile_is_not_a_refusal(org):
    profile = org.profile("Binding", mode="enforced")
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    plan = org.preview(org.export())
    assert _rows(plan)[(BASELINE, "baseline")]["state"] == "unchanged" and not plan["can_apply"]


def test_targets_are_added_never_removed_and_the_reach_never_narrows(org):
    org.profile("Reach", mode="default", target_kind="selected_projects", targets=[
        {"project_id": org.parent["id"], "include_children": False},
    ])
    file = org.export()
    edited = copy.deepcopy(file)
    edited["profiles"][0]["targets"] = [{"project_code": org.other["code"], "include_children": False}]
    org.import_file(edited)
    codes = sorted(t["project_code"] for t in org.export()["profiles"][0]["targets"])
    assert codes == sorted([org.parent["code"], org.other["code"]])
    # A profile that reaches every project is not narrowed to a chosen few.
    wide = org.profile("Wide", mode="default")
    narrowed = copy.deepcopy(org.export(wide["id"]))
    narrowed["profiles"][0]["target_kind"] = "selected_projects"
    narrowed["profiles"][0]["targets"] = [{"project_code": org.other["code"], "include_children": False}]
    plan = org.preview(narrowed)
    assert [(f["field"], f["state"]) for f in plan["profiles"][0]["fields"]] == [("target_kind", "refused")]
    assert org.profiles()["Wide"]["target_kind"] == "all_projects"


def test_a_widened_reach_is_applied_and_children_can_be_added_to_a_target(org):
    profile = org.profile("Grow", mode="default", target_kind="selected_projects", targets=[
        {"project_id": org.parent["id"], "include_children": False},
    ])
    edited = copy.deepcopy(org.export())
    edited["profiles"][0]["targets"] = [{"project_code": org.parent["code"], "include_children": True}]
    plan = org.preview(edited)
    assert [(r["kind"], r["state"]) for r in plan["profiles"][0]["reach"]] == [("target", "change")]
    org.apply(edited, plan["digest"])
    assert org.export()["profiles"][0]["targets"][0]["include_children"] is True
    widened = copy.deepcopy(edited)
    widened["profiles"][0]["target_kind"] = "all_projects"
    org.import_file(widened)
    assert org.profiles()["Grow"]["target_kind"] == "all_projects" and profile["id"]


def test_a_project_code_the_organisation_lacks_is_listed_and_left_out_never_widened(org):
    file = {
        "format": policy_file.FORMAT, "version": 1, "source": {"level": "organisation", "project_code": None},
        "profiles": [{
            "name": "Elsewhere", "description": "", "mode": "enforced", "target_kind": "selected_projects",
            "targets": [{"project_code": "NOPE", "include_children": False}, {"project_code": org.other["code"], "include_children": False}],
            "exemptions": [{"project_code": "GONE", "include_children": False, "reason": "x"}], "policies": {},
        }],
    }
    plan = org.import_file(file)
    reach = {(r["kind"], r["project_code"]): r["state"] for r in plan["profiles"][0]["reach"]}
    assert reach == {("target", "NOPE"): "unmatched", ("target", org.other["code"]): "add", ("exemption", "GONE"): "unmatched"}
    stored = org.export()["profiles"][0]
    assert stored["target_kind"] == "selected_projects"
    assert stored["targets"] == [{"project_code": org.other["code"], "include_children": False}]


def test_a_rule_of_the_same_name_is_updated_in_place_so_its_identity_is_kept(org):
    profile = org.profile("Rules", mode="default")
    _add_profile_rule(org.client, org.token, org.org_id, profile["id"], _body("Needs a parent"))
    db = SessionLocal()
    try:
        before_id = db.scalar(select(GovernanceTraceabilityRule.id).where(GovernanceTraceabilityRule.name == "Needs a parent"))
    finally:
        db.close()
    file = org.export()
    edited = copy.deepcopy(file)
    edited["profiles"][0]["policies"][RULES][0]["description"] = "Changed in the file"
    plan = org.preview(edited)
    assert _rows(plan)[(RULES, "needs a parent")]["state"] == "change"
    org.apply(edited, plan["digest"])
    db = SessionLocal()
    try:
        rule = db.scalars(select(GovernanceTraceabilityRule).where(GovernanceTraceabilityRule.name == "Needs a parent")).one()
        assert rule.id == before_id and rule.description == "Changed in the file"
    finally:
        db.close()


# --- audit ------------------------------------------------------------------------------------------


def test_an_import_records_one_event_per_profile_changed_with_row_keys_and_no_values(org):
    profile = org.profile("Recorded", mode="default")
    org.set_review(profile["id"], 20)
    file = org.export()
    org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers)
    org.import_file(file)
    created = [e for e in _events("policy_imported", "governance_profile") if str(e.organization_id) == org.org_id]
    assert len(created) == 1
    detail = created[0].detail or {}
    assert detail["created_rows"] == [f"{REVIEW}:requirement"] and "20" not in str(detail)
    done = [e for e in _events("imported", policy_file.FILE_AUDIT_ENTITY_TYPE) if str(e.organization_id) == org.org_id]
    assert len(done) == 1


def test_a_preview_leaves_no_audit_event_or_profile_behind(org):
    file = org.export()
    file["profiles"] = [{
        "name": "Ghost", "description": "", "mode": "default", "target_kind": "all_projects", "targets": [],
        "exemptions": [], "policies": {},
    }]
    before = len(_events("policy_imported", "governance_profile")), _count(GovernanceProfile)
    org.preview(file)
    assert (len(_events("policy_imported", "governance_profile")), _count(GovernanceProfile)) == before


# --- the file is untrusted input --------------------------------------------------------------------


def test_a_file_of_another_format_or_version_or_too_many_profiles_is_refused(org):
    file = org.export()
    for change in ({"format": "something-else"}, {"version": 2}, {"version": "one"}):
        org.preview({**file, **change}, status=422)
    org.preview({**file, "profiles": [
        {"name": f"P{i}", "mode": "default", "target_kind": "all_projects"} for i in range(policy_file_limit() + 1)
    ]}, status=422)
    org.preview({**file, "profiles": [{"name": "", "mode": "default", "target_kind": "all_projects"}]}, status=422)


def policy_file_limit() -> int:
    from app.modules.traceability.policy_file_schemas import MAX_PROFILES
    return MAX_PROFILES


def test_a_profile_with_an_invalid_mode_is_refused_alone_and_others_still_apply(org):
    file = {
        "format": policy_file.FORMAT, "version": 1, "source": {"level": "organisation", "project_code": None},
        "profiles": [
            {"name": "Broken", "mode": "sometimes", "target_kind": "all_projects"},
            {"name": "Fine", "mode": "default", "target_kind": "all_projects"},
        ],
    }
    plan = org.import_file(file)
    states = {p["file_name"]: p["state"] for p in plan["profiles"]}
    assert states == {"Broken": "refused", "Fine": "create"}
    assert "mode" in plan["profiles"][0]["reason"].lower() and set(org.profiles()) == {"Fine"}


def test_an_unknown_policy_kind_and_a_row_a_kind_cannot_write_are_reported(org):
    file = {
        "format": policy_file.FORMAT, "version": 1, "source": {"level": "organisation", "project_code": None},
        "profiles": [{
            "name": "Odd", "mode": "default", "target_kind": "all_projects",
            "policies": {"nothing:here": [{"kind": "x"}], REVIEW: [{"kind": "review", "artefact_type": "no_such_type", "interval_days": 5}]},
        }],
    }
    plan = org.import_file(file)
    (entry,) = plan["profiles"]
    assert any("nothing:here" in w for w in entry["warnings"])
    assert [r["state"] for r in entry["rows"]] == ["refused"] and "no_such_type" in entry["rows"][0]["reason"]


# --- a project's own profiles and policy ---------------------------------------------------------------


@pytest.fixture
def world(client, admin_token):
    return Programme(client, admin_token, f"Project Files {uuid_lib.uuid4().hex[:8]}")


def _project_url(project_id: str, tail: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}{tail}"


def _project_preview(world, project_id, file, selections=(), status=200, headers=None, **extra) -> dict:
    resp = world.client.post(
        _project_url(project_id, "/policy-files/preview"), json={"file": file, "selections": list(selections), **extra},
        headers=headers or world.owner["headers"],
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _project_apply(world, project_id, file, digest, selections=(), status=200, headers=None, **extra) -> dict:
    resp = world.client.post(
        _project_url(project_id, "/policy-files/apply"),
        json={"file": file, "selections": list(selections), "preview_digest": digest, **extra},
        headers=headers or world.owner["headers"],
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _project_export(world, project_id, status=200, headers=None, query="") -> dict:
    resp = world.client.get(_project_url(project_id, "/policy-files/export" + query), headers=headers or world.owner["headers"])
    assert resp.status_code == status, resp.text
    return resp.json()


def _set_project_baseline(world, project_id) -> None:
    resp = world.client.put(
        _project_url(project_id, "/baseline-policy"), json={"settings": _baseline_settings(fields=[DESCRIPTION_FIELD])},
        headers=world.owner["headers"],
    )
    assert resp.status_code == 200, resp.text


def test_a_project_exports_its_own_profiles_and_policy_and_imports_them_into_another_project(world):
    profile = world.own(world.parent["id"], "Programme policy", mode="default", description="Shared")
    world.send("PUT", world.profile_url(profile["id"], "/review/requirement"), 200, json={"interval_days": 21})
    _set_project_baseline(world, world.parent["id"])
    file = _project_export(world, world.parent["id"])
    assert file["source"] == {"level": "project", "project_code": world.parent["code"]}
    assert [p["name"] for p in file["profiles"]] == ["Programme policy"]
    assert set(file["profiles"][0]["policies"]) == {REVIEW}
    assert set(file["own_policies"]) == {BASELINE}
    # Another project the same person manages takes the file: the profile becomes its own and so does the policy.
    second = world._person(world.other["id"], "governance_manager")["headers"]
    plan = _project_preview(world, world.other["id"], file, headers=second)
    assert plan["profiles"][0]["state"] == "create" and plan["own_policies"]["state"] == "update"
    _project_apply(world, world.other["id"], file, plan["digest"], headers=second)
    again = _project_export(world, world.other["id"], headers=second)
    assert again["profiles"][0]["name"] == "Programme policy" and again["own_policies"] == file["own_policies"]
    # The profile belongs to the importing project, not to the organisation.
    assert world.send("GET", f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/profiles", 200, headers=world.headers) == []


def test_a_profile_that_reached_its_own_project_reaches_the_project_it_is_imported_into(world):
    world.own(world.parent["id"], "Own reach", mode="default", target_kind="selected_projects", targets=[
        {"project_id": world.parent["id"], "include_children": True},
    ])
    file = _project_export(world, world.parent["id"])
    assert file["profiles"][0]["targets"] == [{"project_code": world.parent["code"], "include_children": True}]
    second = world._person(world.other["id"], "governance_manager")["headers"]
    plan = _project_preview(world, world.other["id"], file, headers=second)
    assert [(r["state"], r["project_code"]) for r in plan["profiles"][0]["reach"]] == [("add", world.parent["code"])]
    assert plan["profiles"][0]["reach"][0]["project_name"] == "Elsewhere"


def test_a_project_import_never_names_a_project_outside_its_own_subtree(world):
    file = {
        "format": policy_file.FORMAT, "version": 1, "source": {"level": "project", "project_code": world.parent["code"]},
        "profiles": [{
            "name": "Wide", "mode": "default", "target_kind": "selected_projects",
            "targets": [
                {"project_code": world.other["code"], "include_children": False},
                {"project_code": world.child["code"], "include_children": False},
            ],
        }],
    }
    plan = _project_preview(world, world.parent["id"], file)
    reach = {r["project_code"]: r for r in plan["profiles"][0]["reach"]}
    assert reach[world.other["code"]]["state"] == "unmatched" and reach[world.other["code"]]["project_name"] is None
    assert reach[world.child["code"]]["state"] == "add" and reach[world.child["code"]]["project_name"] == "Delivery"


def test_own_policy_in_a_file_is_skipped_at_organisation_level_and_required_groups_at_project_level(world):
    _set_project_baseline(world, world.parent["id"])
    file = _project_export(world, world.parent["id"])
    resp = world.client.post(
        f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/policy-files/preview",
        json={"file": file}, headers=world.headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["own_policies"]["state"] == "skipped" and not resp.json()["can_apply"]
    org_profile = world.profile("Regulated", mode="default")
    world.require(org_profile, name="Safety reviewers")
    org_file = world.client.get(
        f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/policy-files/export", headers=world.headers,
    ).json()
    assert "traceability:required_groups" in org_file["profiles"][0]["policies"]
    plan = _project_preview(world, world.parent["id"], org_file)
    skipped = [r for r in plan["profiles"][0]["rows"] if r["state"] == "skipped"]
    assert [r["policy_key"] for r in skipped] == ["traceability:required_groups"]


def test_a_project_import_follows_the_organisations_control_of_what_a_project_defines(world):
    _set_project_baseline(world, world.parent["id"])
    file = _project_export(world, world.parent["id"])
    world.control("baseline")
    plan = _project_preview(world, world.parent["id"], file)
    assert [r["state"] for r in plan["own_policies"]["rows"]] == ["skipped"]
    assert "baseline" in plan["own_policies"]["rows"][0]["reason"].lower()
    world.control("governance_profile")
    profile_file = {
        "format": policy_file.FORMAT, "version": 1, "source": {"level": "project", "project_code": world.parent["code"]},
        "profiles": [{"name": "Blocked", "mode": "default", "target_kind": "all_projects"}],
    }
    plan = _project_preview(world, world.parent["id"], profile_file)
    assert plan["profiles"][0]["state"] == "refused" and plan["profiles"][0]["reason"]


def test_a_traceability_row_is_skipped_for_a_governance_manager_without_the_traceability_right(world):
    profile = world.profile("Org with rules", mode="default")
    _add_profile_rule(world.client, world.token, world.org_id, profile["id"], _body("Needs a parent"))
    file = world.client.get(
        f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/policy-files/export", headers=world.headers,
    ).json()
    plan = _project_preview(world, world.parent["id"], file)
    rules = [r for r in plan["profiles"][0]["rows"] if r["policy_key"] == RULES]
    assert [r["state"] for r in rules] == ["skipped"] and "right" in rules[0]["reason"]


def test_a_project_member_without_the_governance_right_cannot_use_the_project_routes(world):
    file = _project_export(world, world.parent["id"])
    _project_export(world, world.parent["id"], status=404, headers=world.delivery["headers"])
    _project_preview(world, world.parent["id"], file, status=404, headers=world.delivery["headers"])
    _project_apply(world, world.parent["id"], file, "0" * 64, status=404, headers=world.delivery["headers"])


def test_a_project_import_into_a_project_outside_the_organisation_is_not_possible(client, admin_token, world):
    foreign = Org(client, admin_token, f"Policy Files Foreign {uuid_lib.uuid4().hex[:8]}")
    file = _project_export(world, world.parent["id"])
    resp = client.post(
        _project_url(foreign.parent["id"], "/policy-files/preview"), json={"file": file}, headers=world.owner["headers"],
    )
    assert resp.status_code in (403, 404)


# --- a policy kind joins the file by registering --------------------------------------------------------


def test_every_policy_kind_of_the_module_names_how_its_rows_are_identified_and_pairs_its_project_hooks():
    for module_key, contributor in registry.get_profile_contributors():
        assert contributor.row_key is not None, f"{module_key}:{contributor.key} has no row_key"
        assert (contributor.export_project is None) == (contributor.import_project is None)
        if contributor.export_project is not None:
            assert contributor.definition_kind is not None


def test_the_file_engine_names_no_policy_kind():
    from pathlib import Path

    text = Path(policy_file.__file__).read_text(encoding="utf-8")
    for kind in ("approval_policy", "review_policy", "baseline_policy", "lifecycle_policy", "stage_workflow", "matrices"):
        assert f"import {kind}" not in text and f"{kind}." not in text


def test_the_counts_of_a_plan_match_its_rows_and_the_data_model_is_untouched_by_a_preview(org):
    profile = org.profile("Counted", mode="default")
    org.set_review(profile["id"], 10)
    file = org.export()
    before = (_count(GovernanceProfileTarget), _count(GovernanceProfileExemption))
    plan = org.preview(file)
    assert plan["counts"] == {"profile_unchanged": 1, "row_unchanged": 1}
    assert (_count(GovernanceProfileTarget), _count(GovernanceProfileExemption)) == before
