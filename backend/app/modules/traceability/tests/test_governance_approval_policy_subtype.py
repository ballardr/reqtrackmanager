"""Tests for approval policies limited to one kind of record (`GovernanceApprovalPolicy.subtype`): that the row for a
kind of record is used for it and the whole-type row for the rest, that the most specific row wins within one source while
no source relaxes another, that approval, the edit path, the change request decision and the baseline check each read the
record's own type, that a type a policy names cannot be renamed or removed, that a token cannot loosen a restriction by
removing a type's row, the audit events, the screens' data and the bundles."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.traceability import bundle
from app.modules.traceability.models import GovernanceApprovalPolicy
from app.modules.traceability.tests.test_governance_approval_policy import (
    MEMBER,
    STAKEHOLDER,
    _create,
    _custom_role,
    _enable,
    _entry,
    _member,
    _policy,
    _profile_url,
    _project_url,
    _world,
)
from tests.conftest import auth_headers, create_component_and_category
from tests.test_approval_separation import _SCOPES, _approve_requirement, _status

SAFETY = "Business Requirement"
OTHER = "Project Requirement"


def _types(client, token, project_id) -> dict[str, str]:
    resp = client.get(f"/api/v1/projects/{project_id}/requirement-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {t["name"]: t["id"] for t in resp.json()}


def _typed_requirement(client, token, project_id, type_name, name="Boot fast") -> str:
    if project_id not in _SCOPES:
        _SCOPES[project_id] = create_component_and_category(client, token, project_id)
    component_id, category_id = _SCOPES[project_id]
    resp = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={
            "name": name, "component_id": component_id, "category_id": category_id,
            "type_id": _types(client, token, project_id)[type_name],
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _put(client, token, project_id, artefact_type, subtype, roles, *, only=False, status=200):
    body = {"subtype": subtype, "roles": roles, "only_these_may_approve": only}
    resp = client.put(_project_url(project_id, f"/{artefact_type}"), json=body, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return resp.json()


def _subtype_entry(payload: dict, artefact_type: str, subtype: str) -> dict:
    return next(s for s in _entry(payload, artefact_type)["subtypes"] if s["subtype"] == subtype)


# --- which row applies ---------------------------------------------------------------------------


def test_a_policy_limited_to_one_type_admits_approvers_of_that_type_only(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Approval Org")
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    _put(client, token, project["id"], "requirement", SAFETY, [STAKEHOLDER])

    assert _approve_requirement(client, stakeholder, project["id"], other).status_code == 403
    approved = _approve_requirement(client, stakeholder, project["id"], limited)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"


def test_the_row_for_a_type_wins_over_the_whole_type_row_within_one_source(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Specific Org")
    _, member = _member(client, token, org["id"], project["id"], "member")
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    _put(client, token, project["id"], "requirement", None, [STAKEHOLDER], only=True)
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER], only=True)

    # The type's row (members) decides for that type; the whole-type row (stakeholders) still decides for the rest.
    assert _approve_requirement(client, member, project["id"], other).status_code == 403
    assert _approve_requirement(client, member, project["id"], limited).status_code == 200
    assert _approve_requirement(client, stakeholder, project["id"], other).status_code == 200


def test_a_type_row_that_names_nobody_means_no_extra_approvers_for_that_type_only(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Empty Org")
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    _put(client, token, project["id"], "requirement", None, [STAKEHOLDER])
    _put(client, token, project["id"], "requirement", SAFETY, [])

    assert _approve_requirement(client, stakeholder, project["id"], limited).status_code == 403
    assert _approve_requirement(client, stakeholder, project["id"], other).status_code == 200


def test_a_projects_row_for_a_type_never_relaxes_a_profiles_restriction(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Profile Org")
    _, member = _member(client, token, org["id"], project["id"], "member")
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"),
        json={"roles": [STAKEHOLDER], "only_these_may_approve": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    requirement = _typed_requirement(client, token, project["id"], SAFETY)
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER])  # tries to add and relax

    assert _approve_requirement(client, member, project["id"], requirement).status_code == 403
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200


def test_a_profile_row_for_a_type_applies_beside_the_projects_whole_type_row(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Profile Row Org")
    _, member = _member(client, token, org["id"], project["id"], "member")
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"),
        json={"subtype": SAFETY, "roles": [MEMBER]}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    _put(client, token, project["id"], "requirement", None, [STAKEHOLDER])

    assert _approve_requirement(client, member, project["id"], limited).status_code == 200
    assert _approve_requirement(client, member, project["id"], other).status_code == 403
    assert _approve_requirement(client, stakeholder, project["id"], other).status_code == 200


def test_changing_the_type_in_the_approving_edit_is_judged_under_both_types(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Edit Org")
    restricted = _typed_requirement(client, token, project["id"], SAFETY)
    _put(client, token, project["id"], "requirement", SAFETY, [], only=False)
    _put(client, token, project["id"], "requirement", OTHER, [STAKEHOLDER])
    # The stakeholder may approve OTHER, not SAFETY: moving a SAFETY requirement to OTHER in the approving edit is refused.
    requirement = client.get(f"/api/v1/projects/{project['id']}/requirements/{restricted}", headers=auth_headers(token)).json()
    body = {
        "name": requirement["name"], "component_id": requirement["component_id"], "category_id": requirement["category_id"],
        "owner": {"type": "user", "id": requirement["owner"]["id"]}, "status": "approved",
        "type_id": _types(client, token, project["id"])[OTHER],
    }
    refused = client.put(f"/api/v1/projects/{project['id']}/requirements/{restricted}", json=body, headers=auth_headers(stakeholder))
    assert refused.status_code == 403, refused.text


# --- validation and what the screens read --------------------------------------------------------


def test_a_policy_names_only_a_kind_the_list_offers(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Validation Org")
    _put(client, token, project["id"], "requirement", "No such type", [STAKEHOLDER], status=422)
    _put(client, token, project["id"], "requirement", "  ", [STAKEHOLDER], status=422)
    _put(client, token, project["id"], "change_request", SAFETY, [STAKEHOLDER], status=422)  # a type with no kinds
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"), json={"subtype": "No such type", "roles": [STAKEHOLDER]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422, resp.text


def test_the_screens_list_each_limited_policy_with_its_options(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Screen Org")
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"), json={"subtype": SAFETY, "roles": [STAKEHOLDER]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    profile_entry = _entry(resp.json(), "requirement")
    assert profile_entry["policy"] is None
    assert [s["subtype"] for s in profile_entry["subtypes"]] == [SAFETY]
    assert SAFETY in profile_entry["subtype_options"] and _entry(resp.json(), "change_request")["subtype_options"] == []

    _put(client, token, project["id"], "requirement", OTHER, [MEMBER], only=True)
    payload = _policy(client, token, project["id"])
    entry = _entry(payload, "requirement")
    assert {s["subtype"] for s in entry["subtypes"]} == {SAFETY, OTHER}
    own = _subtype_entry(payload, "requirement", OTHER)
    assert own["own"]["only_these_may_approve"] is True and own["available"] is True
    assert [e["sources"] for e in own["effective"]] == [["project"]]
    inherited = _subtype_entry(payload, "requirement", SAFETY)
    assert inherited["own"] is None and [e["sources"] for e in inherited["effective"]] == [["Regulated"]]
    assert entry["own"] is None  # the whole type is untouched


def test_removing_a_types_row_restores_the_whole_type_row_for_it(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Remove Org")
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER])
    cleared = client.put(
        _project_url(project["id"], "/requirement"), json={"subtype": SAFETY, "roles": None}, headers=auth_headers(token),
    )
    assert cleared.status_code == 200, cleared.text
    assert _entry(cleared.json(), "requirement")["subtypes"] == []
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.subtype.is_not(None)).order_by(GovernanceApprovalPolicy.id)
        ).all()
        assert rows == []
    finally:
        db.close()


def test_a_change_to_a_types_row_is_one_audit_event_naming_the_type(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Audit Org")
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER])
    db = SessionLocal()
    try:
        events = list(db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "governance_approval_policy", AuditEvent.entity_id == project["id"],
        ).order_by(AuditEvent.created_at, AuditEvent.id)))
    finally:
        db.close()
    assert len(events) == 1
    detail = events[0].detail or {}
    assert detail["artefact_type"] == "requirement" and detail["subtype"] == SAFETY
    assert detail["before"] is None and detail["after"]["roles"][0]["role"] == "project:member"


# --- a type a policy names cannot be renamed or removed ------------------------------------------


def test_a_requirement_type_a_policy_names_cannot_be_renamed_hidden_or_deleted(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Block Org")
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER])
    org_types = client.get(f"/api/v1/orgs/{org['id']}/requirement-types", headers=auth_headers(token)).json()
    org_type = next(t for t in org_types if t["name"] == SAFETY)
    refused = client.patch(
        f"/api/v1/orgs/{org['id']}/requirement-types/{org_type['id']}", json={"name": "Renamed"}, headers=auth_headers(token),
    )
    assert refused.status_code == 409 and "approval policy" in refused.json()["detail"]
    assert client.delete(
        f"/api/v1/orgs/{org['id']}/requirement-types/{org_type['id']}", headers=auth_headers(token),
    ).status_code == 409

    project_type = _types(client, token, project["id"])[SAFETY]
    assert client.put(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"name": "Local name"},
        headers=auth_headers(token),
    ).status_code == 409
    assert client.delete(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", headers=auth_headers(token),
    ).status_code == 409
    assert client.put(  # disabling keeps the name, so it is allowed
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"is_enabled": False},
        headers=auth_headers(token),
    ).status_code == 200
    assert client.put(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"is_enabled": True},
        headers=auth_headers(token),
    ).status_code == 200

    cleared = client.put(
        _project_url(project["id"], "/requirement"), json={"subtype": SAFETY, "roles": None}, headers=auth_headers(token),
    )
    assert cleared.status_code == 200, cleared.text
    renamed = client.put(
        f"/api/v1/projects/{project['id']}/requirement-types/{project_type}", json={"name": "Local name"},
        headers=auth_headers(token),
    )
    assert renamed.status_code == 200, renamed.text


def test_a_profiles_policy_blocks_renaming_the_organisations_type(client, admin_token):
    org, _, token, _, _ = _world(client, admin_token, "Subtype Profile Block Org")
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"), json={"subtype": SAFETY, "roles": [STAKEHOLDER]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    org_types = client.get(f"/api/v1/orgs/{org['id']}/requirement-types", headers=auth_headers(token)).json()
    org_type = next(t for t in org_types if t["name"] == SAFETY)
    blocked = client.patch(
        f"/api/v1/orgs/{org['id']}/requirement-types/{org_type['id']}", json={"name": "Renamed"}, headers=auth_headers(token),
    )
    assert blocked.status_code == 409 and "the Regulated profile" in blocked.json()["detail"]
    assert client.patch(
        f"/api/v1/orgs/{org['id']}/requirement-types/{org_type['id']}", json={"is_active": False}, headers=auth_headers(token),
    ).status_code == 200


# --- a token cannot loosen a restriction by removing a type's row ---------------------------------


def _pat(client, token, org_id) -> dict:
    resp = client.post("/api/v1/me/pats", json={"name": "t", "allowed_organization_ids": [org_id]}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return auth_headers(resp.json()["token"])


def test_a_token_cannot_loosen_a_restriction_on_one_type(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Token Org")
    pat = _pat(client, token, org["id"])
    url = _project_url(project["id"], "/requirement")
    assert client.put(
        url, json={"subtype": SAFETY, "roles": [STAKEHOLDER], "only_these_may_approve": True}, headers=pat,
    ).status_code == 200
    for loosening in (
        {"subtype": SAFETY, "roles": [STAKEHOLDER, MEMBER], "only_these_may_approve": True},
        {"subtype": SAFETY, "roles": [STAKEHOLDER]},
        {"subtype": SAFETY, "roles": None},
    ):
        assert client.put(url, json=loosening, headers=pat).status_code == 403, loosening
    # Narrowing the same restriction, or restricting the whole type as much, is not a loosening.
    assert client.put(url, json={"roles": [STAKEHOLDER], "only_these_may_approve": True}, headers=pat).status_code == 200
    assert client.put(url, json={"subtype": SAFETY, "roles": None}, headers=pat).status_code == 200
    assert client.put(url, json={"roles": [STAKEHOLDER, MEMBER]}, headers=pat).status_code == 403


# --- the bundles ---------------------------------------------------------------------------------


def test_a_projects_rows_for_a_type_travel_in_its_bundle(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Bundle Org")
    _put(client, token, project["id"], "requirement", None, [STAKEHOLDER])
    _put(client, token, project["id"], "requirement", SAFETY, [MEMBER], only=True)
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json"))
    rows = data[bundle.APPROVAL_POLICIES_KEY]
    exported_keys = sorted(((r["artefact_type"], r["subtype"]) for r in rows), key=lambda row: row[1] or "")
    assert exported_keys == [("requirement", None), ("requirement", SAFETY)]

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copied = _policy(client, token, imported.json()["project"]["id"])
    entry = _entry(copied, "requirement")
    assert [r["role"]["key"] for r in entry["effective"]] == ["stakeholder"]
    limited = _subtype_entry(copied, "requirement", SAFETY)
    assert limited["own"]["only_these_may_approve"] is True and limited["own"]["roles"][0]["key"] == "member"


def test_a_profiles_rows_for_a_type_travel_in_the_organisation_bundle_file(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Profile Bundle Org")
    profile = _create(client, token, org["id"], "Regulated")
    resp = client.put(
        _profile_url(org["id"], profile["id"], "/requirement"), json={"subtype": SAFETY, "roles": [STAKEHOLDER]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    db = SessionLocal()
    try:
        exported = bundle.approval_policy.export_rows(db, uuid.UUID(profile["id"]))
    finally:
        db.close()
    assert [(r["artefact_type"], r["subtype"]) for r in exported] == [("requirement", SAFETY)]
    assert bundle.approval_policy.row_key(exported[0]) == f"requirement/{SAFETY}"


# --- the change request, the status route, decisions and workflows --------------------------------


def _change_request(client, token, project_id, requirement_id) -> str:
    cr = client.post(
        f"/api/v1/projects/{project_id}/change-requests",
        json={
            "kind": "modify_requirement", "requirement_id": requirement_id, "changed_fields": ["name"],
            "proposed_name": "Renamed", "reason": "Reason",
        },
        headers=auth_headers(token),
    ).json()
    client.post(f"/api/v1/projects/{project_id}/change-requests/{cr['id']}/submit", headers=auth_headers(token))
    return cr["id"]


def test_a_change_request_is_judged_under_the_type_of_the_requirement_it_changes(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Change Request Org")
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    for requirement in (limited, other):
        assert _approve_requirement(client, token, project["id"], requirement).status_code == 200
    first = _change_request(client, token, project["id"], limited)
    second = _change_request(client, token, project["id"], other)
    custom = _custom_role(client, token, org["id"])
    _put(client, token, project["id"], "requirement", SAFETY, [{"kind": "custom", "key": custom}], only=True)

    def decide(cr_id):
        return client.post(
            f"/api/v1/projects/{project['id']}/change-requests/{cr_id}/decide", json={"approve": True, "note": "ok"},
            headers=auth_headers(token),
        )

    # The row limited to the type restricts the requests that change a requirement of that type, not the others.
    assert decide(first).status_code == 403
    assert "approver of requirements" in decide(first).json()["detail"]
    assert decide(second).status_code == 200


def test_the_status_route_reads_the_records_own_type(client, admin_token):
    org, project, token, _, stakeholder = _world(client, admin_token, "Subtype Status Org")
    _, member = _member(client, token, org["id"], project["id"], "member")
    limited = _typed_requirement(client, token, project["id"], SAFETY)
    other = _typed_requirement(client, token, project["id"], OTHER, "Second")
    _put(client, token, project["id"], "requirement", SAFETY, [STAKEHOLDER], only=True)

    first = _status(client, stakeholder, project["id"], "requirement", limited)
    second = _status(client, stakeholder, project["id"], "requirement", other)
    assert (first["restricted"], first["policy_approver"]) == (True, True)
    assert (second["restricted"], second["policy_approver"]) == (False, False)
    refused = _status(client, member, project["id"], "requirement", limited)
    assert (refused["restricted"], refused["policy_approver"]) == (True, False) and refused["restriction"] is not None


def test_a_policy_limited_to_one_decision_type_is_offered_and_blocks_that_types_removal(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Subtype Decision Org")
    _enable(client, token, org["id"], "decisions")
    base = f"/api/v1/projects/{project['id']}/modules/decisions/decision-types"
    types = client.get(base, headers=auth_headers(token)).json()
    named = types[0]
    options = _entry(_policy(client, token, project["id"]), "decision")["subtype_options"]
    assert named["name"] in options

    _put(client, token, project["id"], "decision", named["name"], [MEMBER])
    assert client.patch(f"{base}/{named['id']}", json={"name": "Renamed"}, headers=auth_headers(token)).status_code == 409
    assert client.delete(f"{base}/{named['id']}", headers=auth_headers(token)).status_code == 409
    _put(client, token, project["id"], "decision", named["name"], None)
    assert client.patch(f"{base}/{named['id']}", json={"name": "Renamed"}, headers=auth_headers(token)).status_code == 200


def test_a_policy_limited_to_one_workflow_type_is_offered_and_blocks_that_types_removal(client, admin_token):
    from app.modules.workflow_capture.tests._helpers import project_base, setup

    org, project, token = setup(client, admin_token, "Subtype Workflow Org")
    _enable(client, token, org["id"], "traceability")
    base = project_base(project["id"])
    types = client.get(f"{base}/workflow-types", headers=auth_headers(token)).json()
    named = next(t for t in types if t["name"] == "Data flow")
    options = _entry(_policy(client, token, project["id"]), "workflow")["subtype_options"]
    assert "Data flow" in options

    _put(client, token, project["id"], "workflow", "Data flow", [MEMBER])
    assert client.delete(f"{base}/workflow-types/{named['id']}", headers=auth_headers(token)).status_code == 409
    _put(client, token, project["id"], "workflow", "Data flow", None)
    assert client.delete(f"{base}/workflow-types/{named['id']}", headers=auth_headers(token)).status_code != 409
