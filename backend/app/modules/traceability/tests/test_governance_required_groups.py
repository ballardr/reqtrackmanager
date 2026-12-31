"""Tests for the groups governance profiles require (`modules.traceability.required_groups`,
`services.managed_grants`): granting and withdrawal as profiles start and stop applying, the locks on what a requirement
owns, defined project groups and their names, module and custom roles of project groups, the guards on deleting a
required group or role, human-only changes, previews and bundles."""

from __future__ import annotations

import uuid as uuid_lib

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.enums import ProjectRole
from app.models.notification import Notification
from app.models.project import ProjectGroup
from app.modules.traceability._shared import REQUIRED_GROUPS, TRACEABILITY_MODULE_KEY
from app.modules.traceability.tests.test_governance_profiles import _choose, _create, _exempt, _setup
from app.services import managed_grants, rbac
from tests.conftest import (
    auth_headers,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    login,
)

BASE = "/api/v1/orgs/{org}/modules/traceability"
PM = {"kind": "project", "key": "project_manager"}
STAKEHOLDER = {"kind": "project", "key": "stakeholder"}
MEMBER = {"kind": "project", "key": "member"}


class World:
    """An organisation with the module on, one project and one organisation group with a member."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.org, self.token = _setup(client, admin_token, name)
        self.org_id = self.org["id"]
        self.headers = auth_headers(self.token)
        self.project = create_project(client, self.token, self.org_id, "Existing")
        self.slug = uuid_lib.uuid4().hex[:8]
        self.user_id = create_org_user(client, self.token, self.org_id, f"safety_{self.slug}@example.com")
        self.user_token = login(client, f"safety_{self.slug}@example.com", "Password123!")
        self.org_group = create_org_group(client, self.token, self.org_id, "Safety", users=[self.user_id])

    def profile(self, name="Regulated", mode="enforced", **kwargs):
        return _create(self.client, self.token, self.org_id, name, mode=mode, **kwargs)

    def url(self, profile_id: str, tail: str = "") -> str:
        return f"{BASE.format(org=self.org_id)}/profiles/{profile_id}{tail}"

    def require(self, profile, *, org_group=None, name=None, roles=(STAKEHOLDER,), status=201, token=None):
        resp = self.client.post(
            self.url(profile["id"], "/required-groups"),
            json={"org_group_id": org_group, "group_name": name, "roles": list(roles)},
            headers=auth_headers(token or self.token),
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def groups(self, project_id: str) -> dict[str, dict]:
        resp = self.client.get(f"/api/v1/projects/{project_id}/groups", headers=self.headers)
        assert resp.status_code == 200, resp.text
        return {g["name"]: g for g in resp.json()}

    def org_group_roles(self, project_id: str) -> dict[str, dict]:
        resp = self.client.get(f"/api/v1/projects/{project_id}/group-roles", headers=self.headers)
        assert resp.status_code == 200, resp.text
        return {g["org_group_name"]: g for g in resp.json()}

    def roles_of(self, user_id: str, project_id: str) -> set[ProjectRole]:
        """The person's effective roles, without the `member` role every other role implies."""
        db = SessionLocal()
        try:
            return rbac.get_effective_project_roles(db, uuid_lib.UUID(user_id), uuid_lib.UUID(project_id)) - {ProjectRole.MEMBER}
        finally:
            db.close()

    def permissions(self, user_id: str, project_id: str) -> set[str]:
        db = SessionLocal()
        try:
            return rbac.get_effective_permissions(db, uuid_lib.UUID(user_id), project_id=uuid_lib.UUID(project_id))
        finally:
            db.close()

    def add_member(self, project_id: str, group_id: str, **member) -> None:
        resp = self.client.post(f"/api/v1/projects/{project_id}/groups/{group_id}/members", json=member, headers=self.headers)
        assert resp.status_code == 204, resp.text

    def targets(self, profile_id: str, target_kind: str, targets=(), status=200, headers=None):
        resp = self.client.put(
            self.url(profile_id, "/targets"), json={"target_kind": target_kind, "targets": list(targets)},
            headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def custom_role(self, permissions=("grant_roles",)) -> str:
        resp = self.client.post(
            f"/api/v1/orgs/{self.org_id}/custom-roles",
            json={"name": f"Role {uuid_lib.uuid4().hex[:6]}", "description": "", "scope": "project", "permissions": list(permissions)},
            headers=self.headers,
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    def token_headers(self) -> dict:
        resp = self.client.post(
            "/api/v1/me/pats", json={"name": "t", "allowed_organization_ids": [self.org_id]}, headers=self.headers,
        )
        assert resp.status_code == 201, resp.text
        return auth_headers(resp.json()["token"])


@pytest.fixture
def world(client, admin_token):
    return World(client, admin_token, f"Required Groups {uuid_lib.uuid4().hex[:8]}")


def _audit(project_id: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == managed_grants.AUDIT_ENTITY_TYPE, AuditEvent.project_id == uuid_lib.UUID(project_id),
        ).order_by(AuditEvent.created_at, AuditEvent.id)))
    finally:
        db.close()


# --- an organisation group ----------------------------------------------------------------------


def test_an_organisation_group_gets_its_roles_in_existing_and_new_projects_and_is_locked(world):
    profile = world.profile()
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    body = world.require(profile, org_group=world.org_group)
    assert body["groups"][0]["org_group_name"] == "Safety"
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    later = create_project(world.client, world.token, world.org_id, "Later")
    assert world.roles_of(world.user_id, later["id"]) == {ProjectRole.STAKEHOLDER}
    row = world.org_group_roles(later["id"])["Safety"]
    assert row["required_by"] == ["Regulated"] and row["locked_roles"] == ["stakeholder"]

    detach = world.client.delete(
        f"/api/v1/projects/{later['id']}/group-roles/{world.org_group}/stakeholder", headers=world.headers,
    )
    assert detach.status_code == 409 and "Regulated" in detach.json()["detail"]
    # A role the project grants the same group itself stays the project's.
    extra = world.client.post(
        f"/api/v1/projects/{later['id']}/group-roles", json={"org_group_id": world.org_group, "role": "member"},
        headers=world.headers,
    )
    assert extra.status_code == 204, extra.text
    assert world.client.delete(
        f"/api/v1/projects/{later['id']}/group-roles/{world.org_group}/member", headers=world.headers,
    ).status_code == 204
    assert [e.action for e in _audit(later["id"])] == ["granted"]


def test_exemption_withdraws_and_removing_it_restores(world):
    profile = world.profile()
    world.require(profile, org_group=world.org_group)
    _exempt(world.client, world.token, world.org_id, profile["id"], world.project["id"])
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    assert world.org_group_roles(world.project["id"]) == {}
    assert world.client.delete(
        world.url(profile["id"], f"/exemptions/{world.project['id']}"), headers=world.headers,
    ).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    assert [e.action for e in _audit(world.project["id"])] == ["granted", "withdrawn", "granted"]


def test_a_role_granted_before_the_requirement_is_kept(world):
    grant = world.client.post(
        f"/api/v1/projects/{world.project['id']}/group-roles",
        json={"org_group_id": world.org_group, "role": "stakeholder"}, headers=world.headers,
    )
    assert grant.status_code == 204, grant.text
    profile = world.profile()
    world.require(profile, org_group=world.org_group)
    assert world.client.delete(world.url(profile["id"]), headers=world.headers).status_code == 204
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    # It is the project's own again.
    assert world.client.delete(
        f"/api/v1/projects/{world.project['id']}/group-roles/{world.org_group}/stakeholder", headers=world.headers,
    ).status_code == 204


def test_two_profiles_requiring_one_group_hold_the_role_until_both_stop(world):
    first, second = world.profile("First"), world.profile("Second")
    world.require(first, org_group=world.org_group)
    world.require(second, org_group=world.org_group)
    assert world.org_group_roles(world.project["id"])["Safety"]["required_by"] == ["First", "Second"]
    assert world.client.delete(world.url(first["id"]), headers=world.headers).status_code == 204
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    assert world.client.delete(world.url(second["id"]), headers=world.headers).status_code == 204
    assert world.roles_of(world.user_id, world.project["id"]) == set()


def _sources(world, project_id: str, user_id: str) -> list[tuple]:
    """The person's group-sourced entries: `(kind, group name, role, required by, added directly)`."""
    resp = world.client.get(f"/api/v1/projects/{project_id}/effective-members", headers=world.headers)
    assert resp.status_code == 200, resp.text
    member = next(m for m in resp.json() if m["user_id"] == user_id)
    return [
        (s["kind"], s["via_group_name"], s["role"], s["required_by"], s["added_directly"])
        for s in member["sources"] if s["via_group_name"]
    ]


# --- why a group, or a person through one, has access -------------------------------------------


def test_a_required_organisation_group_is_added_directly_only_with_a_role_of_its_own(world):
    world.require(world.profile(), org_group=world.org_group)
    project_id = world.project["id"]
    assert world.org_group_roles(project_id)["Safety"]["added_directly"] is False
    assert _sources(world, project_id, world.user_id) == [("direct_org_group_role", "Safety", "stakeholder", ["Regulated"], False)]

    extra = world.client.post(
        f"/api/v1/projects/{project_id}/group-roles", json={"org_group_id": world.org_group, "role": "member"}, headers=world.headers,
    )
    assert extra.status_code == 204, extra.text
    assert world.org_group_roles(project_id)["Safety"]["added_directly"] is True
    assert _sources(world, project_id, world.user_id) == [
        ("direct_org_group_role", "Safety", "member", [], True),
        ("direct_org_group_role", "Safety", "stakeholder", ["Regulated"], False),
    ]


def test_a_role_held_before_the_requirement_is_both_direct_and_required(world):
    project_id = world.project["id"]
    grant = world.client.post(
        f"/api/v1/projects/{project_id}/group-roles", json={"org_group_id": world.org_group, "role": "stakeholder"},
        headers=world.headers,
    )
    assert grant.status_code == 204, grant.text
    row = world.org_group_roles(project_id)["Safety"]
    assert row["required_by"] == [] and row["added_directly"] is True
    world.require(world.profile(), org_group=world.org_group)
    row = world.org_group_roles(project_id)["Safety"]
    assert row["required_by"] == ["Regulated"] and row["added_directly"] is True
    assert _sources(world, project_id, world.user_id) == [("direct_org_group_role", "Safety", "stakeholder", ["Regulated"], True)]


def test_membership_through_a_defined_group_names_the_requirement(world):
    project_id = world.project["id"]
    world.require(world.profile(), name="Safety team", roles=[STAKEHOLDER])
    group = world.groups(project_id)["Safety team"]
    assert group["added_directly"] is False
    world.add_member(project_id, group["id"], user_id=world.user_id)
    assert _sources(world, project_id, world.user_id) == [("direct_group", "Safety team", "stakeholder", ["Regulated"], False)]

    # The same person reaching it through an organisation group nested in the required group.
    other = create_org_user(world.client, world.token, world.org_id, f"nested_{world.slug}@example.com")
    nested = create_org_group(world.client, world.token, world.org_id, "Nested crew", users=[other])
    world.add_member(project_id, group["id"], org_group_id=nested)
    assert _sources(world, project_id, other) == [("direct_org_group", "Nested crew", "stakeholder", ["Regulated"], False)]


def test_membership_through_a_project_reference_in_a_required_group_names_the_requirement(world):
    project_id = world.project["id"]
    source = create_project(world.client, world.token, world.org_id, "Source")
    other = create_org_user(world.client, world.token, world.org_id, f"referenced_{world.slug}@example.com")
    assigned = world.client.post(
        f"/api/v1/projects/{source['id']}/roles", json={"user_id": other, "role": "member"}, headers=world.headers,
    )
    assert assigned.status_code in (200, 201, 204), assigned.text
    world.require(world.profile(), name="Safety team", roles=[STAKEHOLDER])
    group = world.groups(project_id)["Safety team"]
    world.add_member(project_id, group["id"], source_project_id=source["id"])
    assert _sources(world, project_id, other) == [("direct_project_ref", "Safety team", "stakeholder", ["Regulated"], False)]


def test_a_group_nothing_requires_is_added_directly_and_groups_sort_by_source(world):
    project_id = world.project["id"]
    create_project_group(world.client, world.token, project_id, "Alpha own", users=[world.user_id])
    world.require(world.profile(), name="Zulu required", roles=[STAKEHOLDER])
    groups = world.groups(project_id)
    assert groups["Alpha own"]["added_directly"] is True and groups["Alpha own"]["required_by"] == []

    def names(order: str) -> list[str]:
        resp = world.client.get(f"/api/v1/projects/{project_id}/groups?sort=source&order={order}", headers=world.headers)
        assert resp.status_code == 200, resp.text
        return [g["name"] for g in resp.json() if g["name"] in ("Alpha own", "Zulu required")]

    assert names("asc") == ["Zulu required", "Alpha own"]  # "By policy" before "Direct"
    assert names("desc") == ["Alpha own", "Zulu required"]


# --- a defined project group --------------------------------------------------------------------


def test_a_defined_group_is_created_locked_and_its_members_stay_the_projects(world):
    profile = world.profile()
    world.require(profile, name="Safety team", roles=[STAKEHOLDER])
    group = world.groups(world.project["id"])["Safety team"]
    assert group["roles"] == ["stakeholder"] and group["required_by"] == ["Regulated"]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}

    base = f"/api/v1/projects/{world.project['id']}/groups/{group['id']}"
    assert world.client.delete(base, headers=world.headers).status_code == 409
    assert world.client.delete(f"{base}/roles/stakeholder", headers=world.headers).status_code == 409
    assert world.client.post(f"{base}/roles", json={"role": "member"}, headers=world.headers).status_code == 409
    module_role = {"module_key": TRACEABILITY_MODULE_KEY, "role_key": "governance_manager"}
    assert world.client.post(f"{base}/module-roles", json=module_role, headers=world.headers).status_code == 409
    removed = world.client.delete(f"{base}/members/{world.user_id}", headers=world.headers)
    assert removed.status_code == 204, removed.text


def test_a_taken_name_gets_a_second_group_and_the_first_is_untouched(world):
    own = create_project_group(world.client, world.token, world.project["id"], "Safety team", users=[world.user_id])
    profile = world.profile()
    world.require(profile, name="Safety team", roles=[PM])
    groups = world.groups(world.project["id"])
    assert groups["Safety team"]["id"] == own and groups["Safety team"]["roles"] == []
    assert groups["Safety team (Regulated)"]["roles"] == ["project_manager"]
    assert world.roles_of(world.user_id, world.project["id"]) == set()


def test_withdrawal_keeps_the_group_and_its_members_and_finds_it_again(world):
    profile = world.profile(mode="default")
    world.require(profile, name="Safety team")
    group = world.groups(world.project["id"])["Safety team"]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    _choose(world.client, world.token, world.project["id"], profile["id"], False)
    kept = world.groups(world.project["id"])["Safety team"]
    assert kept["id"] == group["id"] and kept["roles"] == [] and kept["required_by"] == []
    assert kept["member_user_ids"] == [world.user_id]
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    _choose(world.client, world.token, world.project["id"], profile["id"], None)
    restored = world.groups(world.project["id"])["Safety team"]
    assert restored["id"] == group["id"] and restored["roles"] == ["stakeholder"]
    assert list(world.groups(world.project["id"])) == ["Safety team"]


def test_renaming_renames_and_removing_then_adding_the_same_name_reuses_the_group(world):
    profile = world.profile()
    body = world.require(profile, name="Safety team")
    group_id = world.groups(world.project["id"])["Safety team"]["id"]
    required_id = body["groups"][0]["id"]
    renamed = world.client.put(
        world.url(profile["id"], f"/required-groups/{required_id}"),
        json={"group_name": "Assurance team", "roles": [MEMBER]}, headers=world.headers,
    )
    assert renamed.status_code == 200, renamed.text
    group = world.groups(world.project["id"])["Assurance team"]
    assert group["id"] == group_id and group["roles"] == ["member"]

    assert world.client.delete(world.url(profile["id"], f"/required-groups/{required_id}"), headers=world.headers).status_code == 200
    assert world.groups(world.project["id"])["Assurance team"]["required_by"] == []
    world.require(profile, name="Assurance team")
    assert world.groups(world.project["id"])["Assurance team"]["id"] == group_id
    assert len(world.groups(world.project["id"])) == 1


def test_the_last_manager_role_is_kept_as_an_ordinary_grant(world):
    profile = world.profile()
    world.require(profile, name="Leads", roles=[PM, STAKEHOLDER])
    group = world.groups(world.project["id"])["Leads"]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    me = world.client.get("/api/v1/auth/me", headers=world.headers).json()["id"]
    removed = world.client.delete(
        f"/api/v1/projects/{world.project['id']}/roles/{me}/project_manager", headers=world.headers,
    )
    assert removed.status_code == 204, removed.text
    assert world.client.delete(world.url(profile["id"]), headers=world.headers).status_code == 204
    kept = world.groups(world.project["id"])["Leads"]
    assert kept["roles"] == ["project_manager"] and kept["required_by"] == []
    assert ProjectRole.PROJECT_MANAGER in world.roles_of(world.user_id, world.project["id"])
    assert "manager_role_kept" in [e.action for e in _audit(world.project["id"])]


# --- targets, module switches and moves ---------------------------------------------------------


def test_targets_and_moving_a_project_under_a_targeted_parent(world):
    parent = create_project(world.client, world.token, world.org_id, "Parent", can_be_parent=True)
    profile = world.profile(
        target_kind="selected_projects", targets=[{"project_id": parent["id"], "include_children": True}],
    )
    world.require(profile, org_group=world.org_group)
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    assert world.roles_of(world.user_id, parent["id"]) == {ProjectRole.STAKEHOLDER}
    move = world.client.patch(
        f"/api/v1/projects/{world.project['id']}", json={"parent_project_id": parent["id"]}, headers=world.headers,
    )
    assert move.status_code == 200, move.text
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    detach = world.client.delete(f"/api/v1/projects/{parent['id']}/children/{world.project['id']}", headers=world.headers)
    assert detach.status_code == 204, detach.text
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    world.targets(profile["id"], "all_projects")
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}


def test_switching_the_module_or_the_part_off_withdraws_and_on_restores(world):
    # A Default profile follows the project's switches; an Enforced one locks them (test_governance_enforced_hold).
    profile = world.profile(mode="default")
    world.require(profile, org_group=world.org_group)
    project_url = f"/api/v1/projects/{world.project['id']}/modules/{TRACEABILITY_MODULE_KEY}"
    off = world.client.put(f"{project_url}/enablement", json={"enabled": False}, headers=world.headers)
    assert off.status_code == 200, off.text
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    assert world.client.put(f"{project_url}/enablement", json={"enabled": True}, headers=world.headers).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}

    part = f"{project_url}/subcomponents/{REQUIRED_GROUPS}"
    assert world.client.put(part, json={"enabled": False}, headers=world.headers).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    assert world.client.put(part, json={"enabled": True}, headers=world.headers).status_code == 200

    org_part = f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/subcomponents/{REQUIRED_GROUPS}"
    assert world.client.put(org_part, json={"enabled": False}, headers=world.headers).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == set()
    assert world.client.put(org_part, json={"enabled": True}, headers=world.headers).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}


# --- module and custom roles --------------------------------------------------------------------


def test_a_required_group_holds_module_and_custom_roles(world):
    role_id = world.custom_role(("grant_roles",))
    profile = world.profile()
    world.require(
        profile, name="Assurance",
        roles=[MEMBER, {"kind": "module", "key": "traceability:governance_manager"}, {"kind": "custom", "key": role_id}],
    )
    group = world.groups(world.project["id"])["Assurance"]
    assert group["module_roles"] == [{"module_key": "traceability", "role_key": "governance_manager", "through": None}]
    assert [c["id"] for c in group["custom_roles"]] == [role_id]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    held = world.permissions(world.user_id, world.project["id"])
    assert {"manage_project_governance", "grant_roles"} <= held

    blocked = world.client.delete(f"/api/v1/orgs/{world.org_id}/custom-roles/{role_id}", headers=world.headers)
    assert blocked.status_code == 409 and "Regulated" in blocked.json()["detail"]
    assert world.client.delete(world.url(profile["id"]), headers=world.headers).status_code == 204
    assert not {"manage_project_governance", "grant_roles"} & world.permissions(world.user_id, world.project["id"])
    assert world.client.delete(f"/api/v1/orgs/{world.org_id}/custom-roles/{role_id}", headers=world.headers).status_code == 204


def test_an_organisation_groups_required_module_role_is_locked(world):
    profile = world.profile()
    role_id = world.custom_role()
    world.require(profile, org_group=world.org_group, roles=[{"kind": "custom", "key": role_id}])
    row = world.org_group_roles(world.project["id"])["Safety"]
    assert row["roles"] == [] and [c["id"] for c in row["custom_roles"]] == [role_id]
    refused = world.client.delete(
        f"/api/v1/orgs/{world.org_id}/custom-roles/{role_id}/groups/{world.org_group}",
        params={"project_id": world.project["id"]}, headers=world.headers,
    )
    assert refused.status_code == 409, refused.text


def test_any_project_group_takes_module_and_custom_roles_by_hand(world):
    group_id = create_project_group(world.client, world.token, world.project["id"], "Own", users=[world.user_id])
    base = f"/api/v1/projects/{world.project['id']}/groups/{group_id}"
    role_id = world.custom_role(("grant_roles",))
    module_role = {"module_key": TRACEABILITY_MODULE_KEY, "role_key": "traceability_manager"}
    assert world.client.post(f"{base}/module-roles", json=module_role, headers=world.headers).status_code == 204
    assert world.client.post(f"{base}/custom-roles/{role_id}", headers=world.headers).status_code == 204
    assert {"manage_project_traceability", "grant_roles"} <= world.permissions(world.user_id, world.project["id"])
    options = world.client.get(f"/api/v1/projects/{world.project['id']}/group-role-options", headers=world.headers).json()
    assert options["may_grant_custom_roles"] and {"custom", "module"} == {o["kind"] for o in options["options"]}

    # A project manager without the right to grant custom roles may grant the module role only.
    other = create_org_user(world.client, world.token, world.org_id, f"pm_{world.slug}@example.com")
    world.client.post(
        f"/api/v1/projects/{world.project['id']}/roles", json={"user_id": other, "role": "project_manager"},
        headers=world.headers,
    )
    manager = auth_headers(login(world.client, f"pm_{world.slug}@example.com", "Password123!"))
    assert world.client.post(f"{base}/custom-roles/{role_id}", headers=manager).status_code == 403
    assert world.client.delete(f"{base}/module-roles/traceability/traceability_manager", headers=manager).status_code == 204
    assert world.client.delete(f"{base}/custom-roles/{role_id}", headers=world.headers).status_code == 204
    assert not {"manage_project_traceability", "grant_roles"} & world.permissions(world.user_id, world.project["id"])
    assert world.client.post(
        f"{base}/module-roles", json={"module_key": "traceability", "role_key": "nope"}, headers=world.headers,
    ).status_code == 400


# --- guards ---------------------------------------------------------------------------------------


def test_a_required_organisation_group_cannot_be_deleted(world):
    profile = world.profile()
    world.require(profile, org_group=world.org_group)
    refused = world.client.delete(f"/api/v1/orgs/{world.org_id}/groups/{world.org_group}", headers=world.headers)
    assert refused.status_code == 409 and "Regulated" in refused.json()["detail"]
    token = world.client.post(f"/api/v1/orgs/{world.org_id}/scim-token", headers=world.headers).json()["token"]
    scim = world.client.delete(f"/scim/v2/Groups/{world.org_group}", headers=auth_headers(token))
    assert scim.status_code == 409, scim.text
    assert world.client.delete(world.url(profile["id"]), headers=world.headers).status_code == 204
    assert world.client.delete(f"/api/v1/orgs/{world.org_id}/groups/{world.org_group}", headers=world.headers).status_code == 204


def test_validation_of_a_required_group(world, client, admin_token):
    profile = world.profile()
    other, other_token = _setup(client, admin_token, f"Other {world.slug}")
    foreign = create_org_group(client, other_token, other["id"], "Foreign")
    world.require(profile, org_group=foreign, status=422)
    world.require(profile, name="  ", status=422)
    world.require(profile, status=422)
    world.require(profile, org_group=world.org_group, name="Both", status=422)
    world.require(profile, name="No roles", roles=[], status=422)
    world.require(profile, name="Org role", roles=[{"kind": "module", "key": "traceability:governance_org_manager"}], status=422)
    world.require(profile, name="Team")
    world.require(profile, name="team", status=409)
    world.require(profile, org_group=world.org_group)
    world.require(profile, org_group=world.org_group, status=409)


def test_only_a_signed_in_holder_of_the_organisation_atom_changes_access(world):
    profile = world.profile()
    world.require(profile, name="Team", token=world.user_token, status=403)
    token_headers = world.token_headers()
    refused = world.client.post(
        world.url(profile["id"], "/required-groups"), json={"group_name": "Team", "roles": [MEMBER]}, headers=token_headers,
    )
    assert refused.status_code == 403
    # A profile change that touches no required group is a token's to make.
    world.targets(profile["id"], "all_projects", headers=token_headers)
    world.require(profile, org_group=world.org_group)
    narrowed = world.client.put(
        world.url(profile["id"], "/targets"), json={"target_kind": "selected_projects", "targets": []}, headers=token_headers,
    )
    assert narrowed.status_code == 403 and "required groups" in narrowed.json()["detail"]
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    listed = world.client.get(world.url(profile["id"], "/required-groups"), headers=token_headers)
    assert listed.status_code == 200 and listed.json()["groups"][0]["org_group_name"] == "Safety"


def test_a_projects_managers_are_told_only_when_the_change_is_made(world):
    """A refused token change and a preview leave no notification; a made change by someone who is not a manager does."""
    manager_id = create_org_user(world.client, world.token, world.org_id, f"told_{world.slug}@example.com")
    granted = world.client.post(
        f"/api/v1/projects/{world.project['id']}/roles", json={"user_id": manager_id, "role": "project_manager"},
        headers=world.headers,
    )
    assert granted.status_code == 204, granted.text
    # The organisation administrator who made the project steps back, so their changes are an outsider's.
    me = world.client.get("/api/v1/auth/me", headers=world.headers).json()["id"]
    assert world.client.delete(f"/api/v1/projects/{world.project['id']}/roles/{me}/project_manager", headers=world.headers).status_code == 204
    profile = world.profile()
    world.require(profile, org_group=world.org_group)

    def told() -> int:
        db = SessionLocal()
        try:
            return db.query(Notification).filter(
                Notification.user_id == uuid_lib.UUID(manager_id), Notification.type == "project_members_changed_by_org",
                Notification.body.contains("required by"),
            ).count()
        finally:
            db.close()

    assert told() == 1
    before = told()
    refused = world.client.delete(world.url(profile["id"]), headers=world.token_headers())
    assert refused.status_code == 403, refused.text
    assert world.client.post(world.url(profile["id"], "/access-preview"), json={"delete": True}, headers=world.headers).status_code == 200
    assert told() == before


def test_a_preview_reports_without_changing(world):
    profile = world.profile()
    preview = world.client.post(
        world.url(profile["id"], "/access-preview"),
        json={"required_group": {"group": {"group_name": "Team", "roles": [PM]}}}, headers=world.headers,
    )
    assert preview.status_code == 200, preview.text
    [project] = preview.json()["projects"]
    assert project["created_groups"] == ["Team"] and project["added"][0]["role_label"] == "Project Manager"
    assert world.groups(world.project["id"]) == {}
    assert _audit(world.project["id"]) == []
    world.require(profile, org_group=world.org_group)
    gone = world.client.post(world.url(profile["id"], "/access-preview"), json={"delete": True}, headers=world.headers)
    assert gone.json()["projects"][0]["removed"][0]["group_name"] == "Safety"
    assert world.client.get(world.url(profile["id"]), headers=world.headers).status_code == 200
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
    assert world.client.post(
        world.url(profile["id"], "/access-preview"), json={"delete": True, "mode": "default"}, headers=world.headers,
    ).status_code == 422


def test_a_projects_preview_and_view_of_a_required_group(world):
    profile = world.profile(mode="opt_in")
    world.require(profile, name="Team", roles=[MEMBER])
    url = f"/api/v1/projects/{world.project['id']}/modules/{TRACEABILITY_MODULE_KEY}/profiles"
    [seen] = world.client.get(url, headers=world.headers).json()["profiles"]
    assert seen["required_groups"] == [{"name": "Team", "defined": True, "roles": ["Member"]}]
    preview = world.client.post(f"{url}/{profile['id']}/access-preview", json={"opted_in": True}, headers=world.headers)
    assert preview.status_code == 200, preview.text
    assert preview.json()["projects"][0]["created_groups"] == ["Team"]
    assert world.groups(world.project["id"]) == {}


# --- bundles and templates ------------------------------------------------------------------------


def test_a_project_copy_keeps_the_group_without_a_second_one(world):
    profile = world.profile()
    world.require(profile, name="Team")
    group = world.groups(world.project["id"])["Team"]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    exported = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    imported = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org_id, "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=world.headers,
    )
    assert imported.status_code == 201, imported.text
    copy_id = imported.json()["project"]["id"]
    groups = world.groups(copy_id)
    assert list(groups) == ["Team"]
    assert groups["Team"]["roles"] == ["stakeholder"] and groups["Team"]["required_by"] == ["Regulated"]


def test_a_project_made_from_a_template_has_one_required_group_with_its_members(world):
    profile = world.profile()
    world.require(profile, name="Team")
    group = world.groups(world.project["id"])["Team"]
    world.add_member(world.project["id"], group["id"], user_id=world.user_id)
    marked = world.client.patch(f"/api/v1/projects/{world.project['id']}", json={"is_template": True}, headers=world.headers)
    assert marked.status_code == 200, marked.text
    made = world.client.post(
        "/api/v1/projects",
        json={"organization_id": world.org_id, "name": "From template", "template_project_id": world.project["id"]},
        headers=world.headers,
    )
    assert made.status_code == 201, made.text
    groups = world.groups(made.json()["id"])
    assert list(groups) == ["Team"]
    assert groups["Team"]["member_user_ids"] == [world.user_id] and groups["Team"]["required_by"] == ["Regulated"]


def test_the_organisation_bundle_carries_requirements_and_their_roles(world, admin_token):
    profile = world.profile()
    role_id = world.custom_role()
    world.require(profile, org_group=world.org_group, roles=[STAKEHOLDER, {"kind": "custom", "key": role_id}])
    world.require(profile, name="Team", roles=[MEMBER])
    exported = world.client.get(f"/api/v1/orgs/{world.org_id}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    imported = world.client.post(
        "/api/v1/orgs/import", data={"name": f"Imported {world.slug}"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    org_id = imported.json().get("id") or imported.json()["organization"]["id"]
    admin = auth_headers(admin_token)
    assert world.client.post(f"/api/v1/orgs/{org_id}/join-as-admin", headers=admin).status_code in (200, 201, 204)
    # The new organisation has the module off, so nothing is required until it is switched on.
    enabled = world.client.put(
        f"/api/v1/orgs/{org_id}/modules/{TRACEABILITY_MODULE_KEY}",
        json={"enabled": True, "default_project_enabled": True}, headers=admin,
    )
    assert enabled.status_code == 200, enabled.text
    db = SessionLocal()
    try:
        from app.models.project import OrgGroupProjectRole, Project
        from app.modules.traceability import required_groups
        from app.modules.traceability.models import GovernanceProfile

        # query-order-ok: the rows built from these ids are compared sorted
        profile_ids = list(db.scalars(select(GovernanceProfile.id).where(GovernanceProfile.organization_id == uuid_lib.UUID(org_id))))
        rows = required_groups.rows_of(db, profile_ids)
        assert sorted((r.org_group_name or r.row.group_name, len(r.roles)) for r in rows) == [("Safety", 2), ("Team", 1)]
        project = db.scalar(select(Project).where(Project.organization_id == uuid_lib.UUID(org_id)))
        assert project is not None
        names = [
            g.name for g in db.scalars(select(ProjectGroup).where(ProjectGroup.project_id == project.id).order_by(ProjectGroup.name, ProjectGroup.id))
        ]
        assert names == ["Team"]
        granted = db.scalars(select(OrgGroupProjectRole.role).where(OrgGroupProjectRole.project_id == project.id)).all()
        assert granted == [ProjectRole.STAKEHOLDER]
    finally:
        db.close()


def test_the_scheduled_reconciliation_converges(world):
    profile = world.profile()
    world.require(profile, org_group=world.org_group)
    db = SessionLocal()
    try:
        from app.models.managed_grant import ManagedGrant
        from app.models.project import OrgGroupProjectRole

        roles = db.query(OrgGroupProjectRole).filter(OrgGroupProjectRole.project_id == uuid_lib.UUID(world.project["id"]))
        roles.delete()
        db.commit()
        managed_grants.reconcile_all(db)  # the record remains, the role row does not: it is granted again
        assert roles.count() == 1
        roles.delete()
        db.query(ManagedGrant).filter(ManagedGrant.project_id == uuid_lib.UUID(world.project["id"])).delete()
        db.commit()
        managed_grants.reconcile_all(db)  # neither remains
    finally:
        db.close()
    assert world.roles_of(world.user_id, world.project["id"]) == {ProjectRole.STAKEHOLDER}
