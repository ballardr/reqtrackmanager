"""Tests for required fields checked when a record moves forward on its state path
(`BaselinePolicy.move_checks`, `services.lifecycles.check_move`, `services.baseline.check_record_move`) and for a required
field limited to one kind of record (`GovernanceBaselineRequiredField.subtype`): that a forward move is refused with every
blank field named and nothing changes, that a draft can always be saved and a backward or off-path move is never refused,
that a field limited to one kind of record is demanded of that kind only, that the sources merge by union, that a stage
baseline judges every requirement it approves before approving the first, that a workflow type is the first field the rule
serves for a module's record, that a kind of record a field names cannot be renamed or removed, the validation, the audit
trail and the bundles."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from sqlalchemy import select

from app.database import SessionLocal
from app.modules.traceability import baseline_policy, bundle
from app.modules.traceability.models import GovernanceProfile
from app.modules.traceability.tests.test_governance_approval_policy_subtype import OTHER, SAFETY, _typed_requirement, _types
from app.modules.traceability.tests.test_governance_baseline_policy import (
    DESCRIPTION,
    FIELDS,
    REASONING,
    _audit,
    _baseline_count,
    _create,
    _edit_requirement,
    _lock,
    _policy,
    _requirement,
    _set_profile,
    _set_project,
    _settings,
    _status,
    _world,
)
from app.modules.workflow_capture.tests._helpers import (
    built_workflow,
    detail,
    enable_module,
    make_valid,
    move_to,
    project_base,
)
from tests.conftest import auth_headers

TYPE_FIELD = {"artefact_type": "workflow", "field_key": "type", "subtype": None}


def _moves(checks=(FIELDS,), fields=(), **extra) -> dict:
    """A policy that checks only when a record moves forward."""
    return _settings(checks=list(checks), fields=list(fields), stage=False, moves=True, **extra)


def _limited(field: dict, subtype: str) -> dict:
    return {**field, "subtype": subtype}


def _approve(client, token, project_id, requirement_id):
    return client.post(f"/api/v1/projects/{project_id}/requirements/{requirement_id}/approve", json={}, headers=auth_headers(token))


def _set_status(client, token, project_id, requirement_id, status):
    current = client.get(f"/api/v1/projects/{project_id}/requirements/{requirement_id}", headers=auth_headers(token)).json()
    body = {
        "name": current["name"], "reasoning": current["reasoning"], "clarification": current["clarification"],
        "description": current["description"], "component_id": current["component_id"],
        "category_id": current["category_id"], "owner": current["owner"], "status": status,
    }
    return client.put(f"/api/v1/projects/{project_id}/requirements/{requirement_id}", json=body, headers=auth_headers(token))


# --- which moves are checked ---------------------------------------------------------------------


def test_a_forward_move_is_refused_naming_each_blank_field_and_nothing_changes(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Refused Org")
    bare = _requirement(client, token, project["id"], "Bare")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION, REASONING]))

    refused = _approve(client, token, project["id"], bare["id"])
    assert refused.status_code == 409, refused.text
    body = refused.json()["detail"]
    assert body["message"].startswith("The status change was refused.")
    assert sorted((f["code"], f["message"]) for f in body["failures"]) == sorted([
        (bare["unique_code"], "The field Description is required and is blank."),
        (bare["unique_code"], "The field Reasoning is required and is blank."),
    ])
    assert {f["check_name"] for f in body["failures"]} == {"Required fields"}
    assert _status(client, token, project["id"], bare["id"]) == "draft"
    assert _set_status(client, token, project["id"], bare["id"], "under_review").status_code == 409

    _edit_requirement(client, token, project["id"], bare["id"], description="Described", reasoning="Reasoned")
    assert _approve(client, token, project["id"], bare["id"]).status_code == 200
    assert _status(client, token, project["id"], bare["id"]) == "approved"


def test_a_draft_can_always_be_saved_with_a_blank_required_field(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Draft Org")
    draft = _requirement(client, token, project["id"], "Draft")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION]))
    _edit_requirement(client, token, project["id"], draft["id"], name="Renamed draft")
    assert _status(client, token, project["id"], draft["id"]) == "draft"


def test_a_backward_move_is_never_refused(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Backward Org")
    filled = _requirement(client, token, project["id"], "Filled", description="Described")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION]))
    assert _set_status(client, token, project["id"], filled["id"], "under_review").status_code == 200
    _edit_requirement(client, token, project["id"], filled["id"], description="", status="under_review")
    back = _set_status(client, token, project["id"], filled["id"], "draft")
    assert back.status_code == 200, back.text
    assert _status(client, token, project["id"], filled["id"]) == "draft"


def test_a_policy_that_does_not_apply_to_moves_refuses_nothing(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Off Org")
    bare = _requirement(client, token, project["id"], "Bare")
    _set_project(client, token, project["id"], _settings(checks=[FIELDS], fields=[DESCRIPTION], stage=True))
    assert _approve(client, token, project["id"], bare["id"]).status_code == 200


def test_moves_are_not_checked_unless_the_required_fields_check_is_enabled(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Check Org")
    bare = _requirement(client, token, project["id"], "Bare")
    _set_project(client, token, project["id"], _moves(checks=["traceability:traceability_rules"], fields=[DESCRIPTION]))
    assert _approve(client, token, project["id"], bare["id"]).status_code == 200


# --- a field limited to one kind of record --------------------------------------------------------


def test_a_field_limited_to_one_kind_of_record_is_demanded_of_that_kind_only(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Subtype Org")
    limited = _typed_requirement(client, token, project["id"], SAFETY, "Limited")
    other = _typed_requirement(client, token, project["id"], OTHER, "Other")
    _set_project(client, token, project["id"], _moves(fields=[_limited(REASONING, SAFETY)]))

    refused = _approve(client, token, project["id"], limited)
    assert refused.status_code == 409, refused.text
    assert [f["message"] for f in refused.json()["detail"]["failures"]] == ["The field Reasoning is required and is blank."]
    assert _approve(client, token, project["id"], other).status_code == 200


def test_a_whole_type_field_and_a_limited_field_both_apply_to_the_limited_kind(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Both Org")
    limited = _typed_requirement(client, token, project["id"], SAFETY, "Limited")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION, _limited(REASONING, SAFETY)]))
    refused = _approve(client, token, project["id"], limited)
    assert sorted(f["message"] for f in refused.json()["detail"]["failures"]) == [
        "The field Description is required and is blank.", "The field Reasoning is required and is blank.",
    ]


def test_the_effective_policy_names_the_kind_each_field_is_limited_to(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Effective Org")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION, _limited(REASONING, SAFETY)]))
    policy = _policy(client, token, project["id"])
    by_key = {(f["field_key"], f["subtype"]): f for f in policy["required_fields"]}
    assert set(by_key) == {("description", None), ("reasoning", SAFETY)}
    assert all(f["move"] and not f["stage"] and f["subtype_available"] for f in by_key.values())
    assert SAFETY in policy["subtype_options"]["requirement"]
    assert [c["move"] for c in policy["checks"]] == [True]


# --- merging ---------------------------------------------------------------------------------------


def test_the_fields_of_every_source_are_demanded_and_none_relaxes_another(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Union Org")
    profile = _create(client, token, org["id"], "Regulated")
    _set_profile(client, token, org["id"], profile["id"], _moves(fields=[DESCRIPTION]))
    _set_project(client, token, project["id"], _moves(fields=[REASONING]))
    bare = _requirement(client, token, project["id"], "Bare")

    refused = _approve(client, token, project["id"], bare["id"])
    assert sorted(f["message"] for f in refused.json()["detail"]["failures"]) == [
        "The field Description is required and is blank.", "The field Reasoning is required and is blank.",
    ]
    # A project's own policy that checks nothing about moves leaves the profile's field in force.
    _set_project(client, token, project["id"], _settings(checks=[FIELDS], fields=[], stage=True))
    still = _approve(client, token, project["id"], bare["id"])
    assert [f["message"] for f in still.json()["detail"]["failures"]] == ["The field Description is required and is blank."]


# --- stage baselines -------------------------------------------------------------------------------


def test_a_stage_baseline_judges_every_requirement_it_approves_before_approving_the_first(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Stage Org")
    bare = _requirement(client, token, project["id"], "Bare")
    full = _requirement(client, token, project["id"], "Full", description="Described")
    _set_project(client, token, project["id"], _moves(fields=[DESCRIPTION]))

    refused = _lock(client, token, project["id"])
    assert refused.status_code == 409, refused.text
    failures = refused.json()["detail"]["failures"]
    assert [(f["code"], f["message"]) for f in failures] == [(bare["unique_code"], "The field Description is required and is blank.")]
    assert _status(client, token, project["id"], full["id"]) == "draft"
    assert _baseline_count(project["id"]) == 0

    _edit_requirement(client, token, project["id"], bare["id"], description="Now described")
    assert _lock(client, token, project["id"]).status_code == 200
    assert _status(client, token, project["id"], bare["id"]) == "approved"
    assert _baseline_count(project["id"]) == 1


# --- a module's record: the workflow type ----------------------------------------------------------


def test_a_workflow_cannot_be_submitted_without_a_type_when_the_policy_requires_one(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Workflow Org")
    enable_module(client, token, org["id"])
    base = project_base(project["id"])
    _set_project(client, token, project["id"], _moves(fields=[TYPE_FIELD]))
    workflow = built_workflow(client, token, base, "Untyped")[0]
    make_valid(client, token, base, workflow["id"])

    refused = move_to(client, token, base, workflow["id"], "in_review")
    assert refused.status_code == 409, refused.text
    assert [f["message"] for f in refused.json()["detail"]["failures"]] == ["The field Type is required and is blank."]
    assert detail(client, token, base, workflow["id"])["status"] == "draft"

    types = {t["name"]: t["id"] for t in client.get(f"{base}/workflow-types", headers=auth_headers(token)).json()}
    current = detail(client, token, base, workflow["id"])
    saved = client.put(
        f"{base}/workflows/{workflow['id']}",
        json={"row_version": current["row_version"], "workflow_type_id": types["Data flow"]}, headers=auth_headers(token),
    )
    assert saved.status_code == 200, saved.text
    assert move_to(client, token, base, workflow["id"], "in_review").status_code == 200


def test_a_field_can_be_limited_to_one_workflow_type(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Workflow Subtype Org")
    enable_module(client, token, org["id"])
    base = project_base(project["id"])
    types = {t["name"]: t["id"] for t in client.get(f"{base}/workflow-types", headers=auth_headers(token)).json()}
    description = {"artefact_type": "workflow", "field_key": "description", "subtype": None}
    _set_project(client, token, project["id"], _moves(fields=[_limited(description, "Data flow")]))

    def ready(title: str, type_name: str) -> dict:
        workflow = built_workflow(client, token, base, title)[0]
        make_valid(client, token, base, workflow["id"])
        current = detail(client, token, base, workflow["id"])
        saved = client.put(
            f"{base}/workflows/{workflow['id']}",
            json={"row_version": current["row_version"], "workflow_type_id": types[type_name]}, headers=auth_headers(token),
        )
        assert saved.status_code == 200, saved.text
        return workflow

    data_flow, people = ready("Data one", "Data flow"), ready("People one", "People and systems")
    assert move_to(client, token, base, people["id"], "in_review").status_code == 200
    refused = move_to(client, token, base, data_flow["id"], "in_review")
    assert refused.status_code == 409, refused.text
    assert [f["message"] for f in refused.json()["detail"]["failures"]] == ["The field Description is required and is blank."]


# --- validation, naming and audit ------------------------------------------------------------------


def test_a_field_may_be_limited_only_to_a_kind_the_type_offers(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Validation Org")
    profile = _create(client, token, org["id"], "Regulated")
    for owner in ("project", "profile"):
        for field in (_limited(REASONING, "No such kind"), {**TYPE_FIELD, "artefact_type": "no_such_type"}):
            body = _moves(fields=[field])
            if owner == "project":
                _set_project(client, token, project["id"], body, status=422)
            else:
                _set_profile(client, token, org["id"], profile["id"], body, status=422)
    _set_profile(client, token, org["id"], profile["id"], _moves(fields=[_limited(REASONING, SAFETY)]))


def test_a_policy_that_chooses_only_moves_is_valid_and_one_that_chooses_nothing_is_not(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Choice Org")
    _set_project(client, token, project["id"], _moves())
    _set_project(client, token, project["id"], _settings(checks=[FIELDS], stage=False, moves=False), status=422)


def test_a_kind_of_record_a_required_field_names_cannot_be_renamed_or_removed(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Block Org")
    _set_project(client, token, project["id"], _moves(fields=[_limited(REASONING, SAFETY)]))
    project_type = _types(client, token, project["id"])[SAFETY]
    refused = client.put(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"name": "Local name"},
        headers=auth_headers(token),
    )
    assert refused.status_code == 409 and "required fields" in refused.json()["detail"]
    assert client.delete(f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", headers=auth_headers(token)).status_code == 409

    _set_project(client, token, project["id"], _moves(fields=[REASONING]))
    renamed = client.put(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"name": "Local name"},
        headers=auth_headers(token),
    )
    assert renamed.status_code == 200, renamed.text


def test_a_profiles_required_field_blocks_renaming_the_organisations_type(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Profile Block Org")
    profile = _create(client, token, org["id"], "Regulated")
    _set_profile(client, token, org["id"], profile["id"], _moves(fields=[_limited(REASONING, SAFETY)]))
    org_types = client.get(f"/api/v1/orgs/{org['id']}/requirement-types", headers=auth_headers(token)).json()
    org_type = next(t for t in org_types if t["name"] == SAFETY)
    refused = client.patch(
        f"/api/v1/orgs/{org['id']}/requirement-types/{org_type['id']}", json={"name": "Renamed"}, headers=auth_headers(token),
    )
    assert refused.status_code == 409 and "required fields" in refused.json()["detail"]


def test_the_audit_event_records_the_moves_choice_and_the_kind_a_field_is_limited_to(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Audit Org")
    _set_project(client, token, project["id"], _moves(fields=[REASONING, _limited(DESCRIPTION, SAFETY)]))
    events = _audit("governance_baseline_policy", project["id"])
    after = (events[-1].detail or {})["after"]
    assert after["applies_to_moves"] is True
    assert after["required_fields"] == {"requirement": ["reasoning"], f"requirement/{SAFETY}": ["description"]}


# --- bundles ---------------------------------------------------------------------------------------


def test_a_projects_moves_choice_and_limited_fields_travel_in_its_bundle(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Project Bundle Org")
    _set_project(client, token, project["id"], _moves(fields=[REASONING, _limited(DESCRIPTION, SAFETY)]))
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json"))
    entry = data[bundle.BASELINE_POLICY_KEY]
    assert entry["applies_to_moves"] is True
    assert entry["required_fields"] == [
        {"artefact_type": "requirement", "fields": ["reasoning"]},
        {"artefact_type": "requirement", "subtype": SAFETY, "fields": ["description"]},
    ]

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copied = _policy(client, token, imported.json()["project"]["id"])
    assert copied["own"]["applies_to_moves"] is True
    assert sorted((f["field_key"], f["subtype"]) for f in copied["own"]["required_fields"]) == [
        ("description", SAFETY), ("reasoning", None),
    ]


def test_a_profiles_moves_choice_and_limited_fields_travel_in_the_organisation_bundle(client, admin_token):
    org, project, token = _world(client, admin_token, "Moves Profile Bundle Org")
    profile = _create(client, token, org["id"], "Regulated")
    _set_profile(client, token, org["id"], profile["id"], _moves(fields=[REASONING, _limited(DESCRIPTION, SAFETY)]))
    exported = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("org.json"))
    entry = next(e for e in data["governance_profiles"] if e["name"] == "Regulated")
    [row] = entry["contributions"]["traceability:baseline"]
    assert row["applies_to_moves"] is True
    assert {"artefact_type": "requirement", "subtype": SAFETY, "fields": ["description"]} in row["required_fields"]

    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Moves Profile Bundle Imported Org"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    new_org = imported.json().get("id") or imported.json()["organization"]["id"]
    with SessionLocal() as db:
        new_profile = db.scalars(select(GovernanceProfile).where(
            GovernanceProfile.organization_id == uuid.UUID(new_org), GovernanceProfile.name == "Regulated",
        )).one()
        stored = baseline_policy.profile_policy(db, new_profile)
    assert stored.applies_to_moves is True
    assert sorted((f.field_key, f.subtype or "") for f in stored.required_fields) == [("description", SAFETY), ("reasoning", "")]
