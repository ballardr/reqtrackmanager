"""Tests for groups as approvers and for approval policies that let only their approvers approve
(`modules.traceability.approval_policy`, `services.approval_policy`): who a group admits, that a restriction holds at every
approval path (requirement approval and edit, change request, stage and component track locks, the review deadline, the
module types), how sources merge, what a restriction naming nobody does and how it is reported, that a personal access
token cannot loosen one, that a named group cannot be deleted, and that both travel in the bundles."""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.notification import Notification
from app.models.project import Project
from app.models.user import User
from app.modules.traceability import bundle
from app.modules.traceability.models import GovernanceApprovalPolicy, GovernanceApprovalPolicyGroup, GovernanceProfile
from app.modules.traceability.tests.test_governance_approval_policy import (
    MEMBER,
    STAKEHOLDER,
    _custom_role,
    _entry,
    _member,
    _policy,
    _profile_url,
    _project_url,
    _stage_id,
    _world,
)
from app.modules.traceability.tests.test_governance_profiles import _create, _exempt, _setup
from app.services import approval_policy as core
from app.services import approval_separation
from app.services.stages import auto_approve_overdue_stage_reviews
from tests.conftest import auth_headers, create_org_group, create_project, create_project_group
from tests.stage_helpers import move_stage
from tests.test_approval_separation import _approve_requirement, _requirement


def _org_group(group_id: str) -> dict:
    return {"kind": "org_group", "id": group_id}


def _set(client, headers, url, *, roles=(), groups=(), only=False, covers=True, status=200):
    resp = client.put(
        url, json={"roles": list(roles), "groups": list(groups), "only_these_may_approve": only,
                   "covers_change_requests": covers},
        headers=headers,
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _set_project(client, token, project_id, artefact_type, **policy):
    return _set(client, auth_headers(token), _project_url(project_id, f"/{artefact_type}"), **policy)


def _set_profile(client, token, org_id, profile_id, artefact_type, **policy):
    return _set(client, auth_headers(token), _profile_url(org_id, profile_id, f"/{artefact_type}"), **policy)


def _approvers(client, admin_token, name):
    """`_world` plus an organisation group holding the stakeholder."""
    org, project, token, user_id, stakeholder = _world(client, admin_token, name)
    group = create_org_group(client, token, org["id"], f"{name} approvers", users=[user_id])
    return org, project, token, group, stakeholder


def _status(client, token, project_id, artefact_type, record_id) -> dict:
    resp = client.get(
        f"/api/v1/projects/{project_id}/approval-separation/status/{artefact_type}/{record_id}", headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _change_request(client, token, project_id, requirement_id) -> str:
    cr = client.post(
        f"/api/v1/projects/{project_id}/change-requests",
        json={
            "kind": "modify_requirement", "requirement_id": requirement_id, "changed_fields": ["name"],
            "proposed_name": "Renamed", "reason": "Reason",
        },
        headers=auth_headers(token),
    )
    assert cr.status_code == 201, cr.text
    submitted = client.post(f"/api/v1/projects/{project_id}/change-requests/{cr.json()['id']}/submit", headers=auth_headers(token))
    assert submitted.status_code == 200, submitted.text
    return cr.json()["id"]


def _decide(client, token, project_id, cr_id, approve=True):
    return client.post(
        f"/api/v1/projects/{project_id}/change-requests/{cr_id}/decide", json={"approve": approve, "note": "ok"},
        headers=auth_headers(token),
    )


# --- groups as additional approvers --------------------------------------------------------------


def test_an_organisation_group_admits_its_members_through_nested_groups(client, admin_token):
    org, project, token, user_id, stakeholder = _world(client, admin_token, "Group Nested Org")
    inner = create_org_group(client, token, org["id"], "Inner team", users=[user_id])
    outer = create_org_group(client, token, org["id"], "Outer board", nested=[inner])
    requirement = _requirement(client, token, project["id"])
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 403

    _set_project(client, token, project["id"], "requirement", groups=[_org_group(outer)])
    status = _status(client, stakeholder, project["id"], "requirement", requirement)
    assert (status["restricted"], status["policy_approver"], status["restriction"]) == (False, True, None)
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200


def test_a_project_group_admits_its_members(client, admin_token):
    _, project, token, user_id, stakeholder = _world(client, admin_token, "Group Project Org")
    group = create_project_group(client, token, project["id"], "Reviewers", users=[user_id])
    requirement = _requirement(client, token, project["id"])
    _set_project(client, token, project["id"], "requirement", groups=[{"kind": "project_group", "id": group}])
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200


def test_a_policy_names_only_groups_its_owner_can_name(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Group Validation Org")
    other_org, other_token = _setup(client, admin_token, "Group Validation Other Org")
    foreign = create_org_group(client, other_token, other_org["id"], "Foreign team")
    sibling = create_project(client, token, org["id"], "Sibling")
    sibling_group = create_project_group(client, token, sibling["id"], "Sibling group")
    profile = _create(client, token, org["id"], "Regulated")
    url = _project_url(project["id"], "/requirement")
    headers = auth_headers(token)
    for ref in (_org_group(foreign), {"kind": "project_group", "id": sibling_group}, {"kind": "required_group", "id": group}):
        _set(client, headers, url, groups=[ref], status=422)
    _set(client, headers, _profile_url(org["id"], profile["id"], "/requirement"),
         groups=[{"kind": "project_group", "id": sibling_group}], status=422)
    # A restriction naming nobody would leave the type with no approver.
    _set(client, headers, url, only=True, status=422)


# --- only these may approve ----------------------------------------------------------------------


def test_only_the_named_group_may_approve_a_requirement_and_the_manager_may_not(client, admin_token):
    _, project, token, group, stakeholder = _approvers(client, admin_token, "Only Requirement Org")
    requirement = _requirement(client, token, project["id"])
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True)

    refused = _approve_requirement(client, token, project["id"], requirement)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "The approval policy allows only these to approve: Only Requirement Org approvers."
    status = _status(client, token, project["id"], "requirement", requirement)
    assert status["restricted"] and not status["policy_approver"] and status["restriction"] == refused.json()["detail"]
    edited = client.get(f"/api/v1/projects/{project['id']}/requirements/{requirement}", headers=auth_headers(token)).json()
    by_edit = client.put(
        f"/api/v1/projects/{project['id']}/requirements/{requirement}",
        json={
            "name": edited["name"], "reasoning": edited["reasoning"], "component_id": edited["component_id"],
            "category_id": edited["category_id"], "owner": edited["owner"], "status": "approved",
        },
        headers=auth_headers(token),
    )
    assert by_edit.status_code == 403, by_edit.text
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200


def test_a_restriction_binds_the_stage_lock(client, admin_token):
    _, project, token, group, stakeholder = _approvers(client, admin_token, "Only Stage Org")
    stage = _stage_id(client, token, project["id"])
    requirement = _requirement(client, token, project["id"])
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True)

    stages = f"/api/v1/projects/{project['id']}/stages"
    assert client.get(stages, headers=auth_headers(token)).json()[0]["can_lock"] is False
    refused = move_stage(client, project["id"], stage, "approved", headers=auth_headers(token))
    assert refused.status_code == 403 and "allows only these to approve" in refused.json()["detail"], refused.text
    assert move_stage(client, project["id"], stage, "approved", headers=auth_headers(stakeholder)).status_code == 200
    assert client.get(
        f"/api/v1/projects/{project['id']}/requirements/{requirement}", headers=auth_headers(token),
    ).json()["status"] == "approved"
    # Leaving the locked phase is also theirs.
    assert move_stage(client, project["id"], stage, "scoping", headers=auth_headers(token)).status_code == 403


def test_a_restriction_binds_a_component_tracks_owner(client, admin_token):
    from tests.test_component_stages import _move, _turn_on, _workflow
    from tests.test_component_stages import _world as track_world

    org, token = _setup(client, admin_token, "Only Track Org")
    project, first, _second, stage_one, _stage_two, _reqs = track_world(client, token, org["id"])
    _turn_on(client, token, project["id"])
    standard = _workflow(client, token, project["id"])
    owner_id, owner = _member(client, token, org["id"], project["id"])
    named_id, named = _member(client, token, org["id"], project["id"])
    owned = client.patch(
        f"/api/v1/projects/{project['id']}/components/{first['id']}/stages/{stage_one['id']}/track",
        json={"owner": {"type": "user", "id": owner_id}}, headers=auth_headers(token),
    )
    assert owned.status_code == 200, owned.text
    group = create_org_group(client, token, org["id"], "Track approvers", users=[named_id])
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True)

    assert _move(client, owner, project["id"], first["id"], stage_one["id"], standard, "Approved").status_code == 403
    assert _move(client, token, project["id"], first["id"], stage_one["id"], standard, "Approved").status_code == 403
    # The owner keeps the moves that approve nothing.
    assert _move(client, owner, project["id"], first["id"], stage_one["id"], standard, "Review").status_code == 200
    assert _move(client, named, project["id"], first["id"], stage_one["id"], standard, "Approved").status_code == 200


@pytest.mark.parametrize("covers", [True, False])
def test_a_change_request_needs_a_requirement_approver_unless_the_policy_says_otherwise(client, admin_token, covers):
    _, project, token, group, _ = _approvers(client, admin_token, f"Only CR {covers} Org")
    requirement = _requirement(client, token, project["id"])
    assert _approve_requirement(client, token, project["id"], requirement).status_code == 200
    cr = _change_request(client, token, project["id"], requirement)
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True, covers=covers)

    status = _status(client, token, project["id"], "change_request", cr)
    decided = _decide(client, token, project["id"], cr)
    if covers:
        assert decided.status_code == 403 and "needs an approver of requirements" in decided.json()["detail"], decided.text
        assert status["restriction"] == decided.json()["detail"]
        # Rejecting changes nothing approved, so it stays with whoever decides change requests.
        assert _decide(client, token, project["id"], cr, approve=False).status_code == 200
    else:
        assert status["restriction"] is None
        assert decided.status_code == 200, decided.text


def test_the_review_deadline_does_not_approve_a_restricted_stage(client, admin_token):
    _, project, token, group, _ = _approvers(client, admin_token, "Only Deadline Org")
    stage = _stage_id(client, token, project["id"])
    requirement = _requirement(client, token, project["id"])
    assert move_stage(client, project["id"], stage, "review", headers=auth_headers(token)).status_code == 200
    deadline = client.post(
        f"/api/v1/projects/{project['id']}/stages/{stage}/review-deadline",
        json={"review_deadline": (datetime.now(UTC) - timedelta(days=1)).isoformat()}, headers=auth_headers(token),
    )
    assert deadline.status_code == 200, deadline.text
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True)

    db = SessionLocal()
    try:
        auto_approve_overdue_stage_reviews(db)
        auto_approve_overdue_stage_reviews(db)
        told = db.scalars(select(Notification).where(Notification.entity_id == stage).order_by(Notification.created_at, Notification.id)).all()
        bodies = [n.body for n in told if n.title.endswith("awaits an approver")]
    finally:
        db.close()
    assert len(bodies) == len(set(n.user_id for n in told if n.title.endswith("awaits an approver")))
    assert bodies and "Only Deadline Org approvers" in bodies[0]
    current = client.get(f"/api/v1/projects/{project['id']}/stages", headers=auth_headers(token)).json()[0]
    assert current["phase_kind"] == "review"
    assert client.get(
        f"/api/v1/projects/{project['id']}/requirements/{requirement}", headers=auth_headers(token),
    ).json()["status"] != "approved"


def test_every_gated_type_refuses_a_project_manager_who_is_not_named(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Only Every Gate Org")
    for key in ("context_strategy", "decisions", "risk_management", "compliance", "workflow_capture"):
        client.put(f"/api/v1/orgs/{org['id']}/modules/{key}", json={"enabled": True}, headers=auth_headers(token))
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()["id"]
    types = [t["artefact_type"] for t in _policy(client, token, project["id"])["types"]]
    assert set(types) == {"*", *approval_separation.approval_gates()}
    for artefact_type in types:
        _set_project(client, token, project["id"], artefact_type, groups=[_org_group(group)], only=True)
    db = SessionLocal()
    try:
        manager = db.get(User, uuid.UUID(me))
        row = db.get(Project, uuid.UUID(project["id"]))
        assert manager is not None and row is not None
        for artefact_type in types:
            assert not core.may_approve(
                db, manager, artefact_type=artefact_type, organization_id=row.organization_id, project_id=row.id,
                default=True,
            ), artefact_type
    finally:
        db.close()


def test_any_restriction_wins_over_every_source_that_only_adds(client, admin_token):
    org, project, token, group, stakeholder = _approvers(client, admin_token, "Only Merge Org")
    profile = _create(client, token, org["id"], "Safety rules")
    _set_profile(client, token, org["id"], profile["id"], "requirement", groups=[_org_group(group)], only=True)
    _set_project(client, token, project["id"], "requirement", roles=[MEMBER, STAKEHOLDER])

    entry = _entry(_policy(client, token, project["id"]), "requirement")
    assert entry["only_these_may_approve"] and entry["restricted_by"] == ["Safety rules"]
    assert [(e["group"] is not None, e["applies"]) for e in entry["effective"]].count((True, True)) == 1
    assert all(not e["applies"] for e in entry["effective"] if e["role"] is not None)
    _, member = _member(client, token, org["id"], project["id"], "member")
    requirement = _requirement(client, token, project["id"])
    assert _approve_requirement(client, member, project["id"], requirement).status_code == 403
    # The stakeholder is in the group, so the restriction names them.
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200

    # A second restriction joins the first: the approvers are the union of the restricting sources.
    _set_project(client, token, project["id"], "requirement", roles=[MEMBER], only=True)
    other = _requirement(client, token, project["id"], "Second")
    assert _approve_requirement(client, member, project["id"], other).status_code == 200


def test_a_restriction_that_loses_its_last_approver_lets_nobody_approve_and_says_so(client, admin_token):
    org, project, token, _, _ = _world(client, admin_token, "Only Nobody Org")
    custom = _custom_role(client, token, org["id"])
    _set_project(client, token, project["id"], "requirement", roles=[{"kind": "custom", "key": custom}], only=True)
    entry = _entry(_policy(client, token, project["id"]), "requirement")
    assert entry["no_approver"], "nobody holds the role"
    health = client.get(f"/api/v1/projects/{project['id']}/modules/traceability/health", headers=auth_headers(token))
    assert [w["artefact_type"] for w in health.json()["approval_warnings"]] == ["requirement"]

    assert client.delete(f"/api/v1/orgs/{org['id']}/custom-roles/{custom}", headers=auth_headers(token)).status_code == 204
    requirement = _requirement(client, token, project["id"])
    refused = _approve_requirement(client, token, project["id"], requirement)
    assert refused.status_code == 403 and refused.json()["detail"].startswith("Nobody may approve this")


def test_an_empty_group_is_named_in_the_refusal_and_clears_the_warning_once_filled(client, admin_token):
    org, project, token, user_id, stakeholder = _world(client, admin_token, "Only Empty Org")
    group = create_org_group(client, token, org["id"], "Empty board")
    _set_project(client, token, project["id"], "requirement", groups=[_org_group(group)], only=True)
    assert _entry(_policy(client, token, project["id"]), "requirement")["no_approver"]
    requirement = _requirement(client, token, project["id"])
    assert "Empty board" in _approve_requirement(client, stakeholder, project["id"], requirement).json()["detail"]
    client.post(f"/api/v1/orgs/{org['id']}/groups/{group}/members", json={"user_id": user_id}, headers=auth_headers(token))
    assert not _entry(_policy(client, token, project["id"]), "requirement")["no_approver"]
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200


# --- what loosens a restriction needs a signed-in person ------------------------------------------


def _pat(client, token, org_id) -> dict:
    resp = client.post("/api/v1/me/pats", json={"name": "t", "allowed_organization_ids": [org_id]}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return auth_headers(resp.json()["token"])


def test_a_token_may_tighten_a_restriction_but_not_loosen_it(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Only Token Org")
    pat = _pat(client, token, org["id"])
    url = _project_url(project["id"], "/requirement")
    _set(client, pat, url, groups=[_org_group(group)], roles=[STAKEHOLDER], only=True, covers=False)
    for loosening in (
        {"groups": [_org_group(group)], "roles": [STAKEHOLDER]},
        {"groups": [_org_group(group)], "roles": [STAKEHOLDER, MEMBER], "only": True, "covers": False},
    ):
        _set(client, pat, url, status=403, **loosening)
    assert client.put(url, json={"roles": None}, headers=pat).status_code == 403
    _set(client, pat, url, groups=[_org_group(group)], only=True, covers=True)  # fewer approvers, change requests too
    _set(client, pat, url, groups=[_org_group(group)], only=True, covers=False, status=403)
    _set(client, auth_headers(token), url, roles=[STAKEHOLDER])  # a signed-in person may


def test_a_token_may_not_lift_a_profiles_restriction_by_mode_exemption_or_deletion(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Only Token Profile Org")
    profile = _create(client, token, org["id"], "Safety rules")
    _set_profile(client, token, org["id"], profile["id"], "requirement", groups=[_org_group(group)], only=True)
    pat = _pat(client, token, org["id"])
    base = f"/api/v1/orgs/{org['id']}/modules/traceability/profiles/{profile['id']}"
    assert client.patch(base, json={"mode": "opt_in"}, headers=pat).status_code == 403
    assert client.post(
        f"{base}/exemptions", json={"project_id": project["id"], "include_children": False, "reason": "Pilot"}, headers=pat,
    ).status_code == 403
    assert client.delete(base, headers=pat).status_code == 403
    _set(client, pat, _profile_url(org["id"], profile["id"], "/requirement"), status=403)
    _exempt(client, token, org["id"], profile["id"], project["id"], reason="Pilot")


# --- named groups cannot be removed ---------------------------------------------------------------


def test_a_named_group_cannot_be_deleted(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Only Delete Org")
    local = create_project_group(client, token, project["id"], "Local approvers")
    profile = _create(client, token, org["id"], "Safety rules")
    _set_profile(client, token, org["id"], profile["id"], "risk", groups=[_org_group(group)])
    _set_project(client, token, project["id"], "requirement", groups=[{"kind": "project_group", "id": local}])

    org_refused = client.delete(f"/api/v1/orgs/{org['id']}/groups/{group}", headers=auth_headers(token))
    assert org_refused.status_code == 400 and "the Safety rules profile" in org_refused.json()["detail"], org_refused.text
    refused = client.delete(f"/api/v1/projects/{project['id']}/groups/{local}", headers=auth_headers(token))
    assert refused.status_code == 409 and "named as an approver" in refused.json()["detail"], refused.text


def test_a_required_group_admits_its_members_and_cannot_be_removed_while_named(client, admin_token):
    org, project, token, user_id, stakeholder = _world(client, admin_token, "Only Required Org")
    profile = _create(client, token, org["id"], "Safety rules")
    base = f"/api/v1/orgs/{org['id']}/modules/traceability/profiles/{profile['id']}"
    added = client.post(
        f"{base}/required-groups",
        json={"org_group_id": None, "group_name": "Safety team", "roles": [MEMBER]}, headers=auth_headers(token),
    )
    assert added.status_code == 201, added.text
    required_id = added.json()["groups"][0]["id"]
    options = client.get(f"{base}/approval", headers=auth_headers(token)).json()["group_options"]
    assert {"kind": "required_group", "id": required_id, "name": "Safety team", "member_count": None} in options
    _set_profile(client, token, org["id"], profile["id"], "requirement",
                 groups=[{"kind": "required_group", "id": required_id}], only=True)

    groups = client.get(f"/api/v1/projects/{project['id']}/groups", headers=auth_headers(token)).json()
    team = next(g for g in groups if g["name"] == "Safety team")
    client.post(f"/api/v1/projects/{project['id']}/groups/{team['id']}/members", json={"user_id": user_id}, headers=auth_headers(token))
    entry = _entry(_policy(client, token, project["id"]), "requirement")
    assert [e["group"]["name"] for e in entry["effective"]] == ["Safety team"] and not entry["no_approver"]
    requirement = _requirement(client, token, project["id"])
    assert _approve_requirement(client, token, project["id"], requirement).status_code == 403
    assert _approve_requirement(client, stakeholder, project["id"], requirement).status_code == 200

    removal = client.delete(f"{base}/required-groups/{required_id}", headers=auth_headers(token))
    assert removal.status_code == 409 and "Requirement" in removal.json()["detail"], removal.text


# --- bundles -------------------------------------------------------------------------------------


def test_a_projects_groups_and_restriction_travel_in_its_bundle(client, admin_token):
    org, project, token, group, _ = _approvers(client, admin_token, "Only Bundle Org")
    local = create_project_group(client, token, project["id"], "Local approvers")
    _set_project(client, token, project["id"], "requirement",
                 groups=[_org_group(group), {"kind": "project_group", "id": local}], only=True, covers=False)
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    row = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json"))[bundle.APPROVAL_POLICIES_KEY][0]
    assert row["only_these_may_approve"] is True and row["covers_change_requests"] is False
    assert {(g["kind"], g["name"]) for g in row["groups"]} == {
        ("org_group", "Only Bundle Org approvers"), ("project_group", "Local approvers"),
    }
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copied = _entry(_policy(client, token, imported.json()["project"]["id"]), "requirement")
    assert copied["only_these_may_approve"] and not copied["covers_change_requests"]
    assert sorted(g["name"] for g in copied["own"]["groups"]) == ["Local approvers", "Only Bundle Org approvers"]


def test_an_import_that_finds_no_approver_keeps_the_restriction(client, admin_token):
    from app.modules.traceability import approval_policy

    _, project, _, _, _ = _world(client, admin_token, "Only Import Org")
    warnings: list[str] = []
    db = SessionLocal()
    try:
        row = db.get(Project, uuid.UUID(project["id"]))
        assert row is not None
        approval_policy.import_project_rows(
            db, row,
            [{"artefact_type": "requirement", "groups": [{"kind": "org_group", "name": "Gone"}], "only_these_may_approve": True}],
            warnings.append,
        )
        policy = db.scalars(select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.project_id == row.id)).one()
        assert policy.only_approvers and any("nobody can approve" in w for w in warnings)
    finally:
        db.rollback()
        db.close()


def test_a_profiles_groups_travel_in_the_organisation_bundle(client, admin_token):
    org, _, token, group, _ = _approvers(client, admin_token, "Only Org Bundle Org")
    profile = _create(client, token, org["id"], "Safety rules")
    base = f"/api/v1/orgs/{org['id']}/modules/traceability/profiles/{profile['id']}"
    added = client.post(
        f"{base}/required-groups",
        json={"org_group_id": None, "group_name": "Safety team", "roles": [MEMBER]}, headers=auth_headers(token),
    )
    required_id = added.json()["groups"][0]["id"]
    _set_profile(client, token, org["id"], profile["id"], "requirement",
                 groups=[_org_group(group), {"kind": "required_group", "id": required_id}], only=True)
    exported = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Only Org Bundle Imported Org"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    new_org = uuid.UUID(imported.json().get("id") or imported.json()["organization"]["id"])
    db = SessionLocal()
    try:
        new_profile = db.scalars(select(GovernanceProfile).where(
            GovernanceProfile.organization_id == new_org, GovernanceProfile.name == "Safety rules",
        )).one()
        policy = db.scalars(select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.profile_id == new_profile.id)).one()
        named = db.scalars(select(GovernanceApprovalPolicyGroup).where(GovernanceApprovalPolicyGroup.policy_id == policy.id)).all()
        assert policy.only_approvers
        assert sorted((g.org_group_id is not None, g.required_group_id is not None) for g in named) == [(False, True), (True, False)]
    finally:
        db.close()
