"""
Tests for the two parts of Decision Management and the roles of each: the switches of Decisions and Options comparisons,
the comparison roles, and the setting that lets a Decision role also carry a comparison role (`services.role_links`).
Through the real HTTP API, with the permission read where no comparison endpoint uses it.
"""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.module_role import OrganizationModuleRoleLink
from app.models.organization import Organization
from app.models.user import User
from app.modules.registry import INSTALLED_MODULES, get_module
from app.services.rbac import module_role_holder_ids, user_holds_module_role, user_satisfies_module_role
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    login,
)
from tests.db_helpers import must_get

MODULE_KEY = "decisions"
LINK_KEY = "decision_roles"


class World:
    """An organisation with Decisions on, one project and helpers over the HTTP API."""

    def __init__(self, client, admin_token, name: str):
        self.client = client
        self.org, self.token = create_org_admin_in(client, admin_token, name)
        self.org_modules = f"/api/v1/orgs/{self.org['id']}/modules/{MODULE_KEY}"
        self.ok(client.put(self.org_modules, json={"enabled": True}, headers=self.headers))
        self.project = create_project(client, self.token, self.org["id"], f"{name} Project", can_be_parent=True)

    @property
    def headers(self) -> dict:
        return auth_headers(self.token)

    @staticmethod
    def ok(resp):
        assert resp.status_code in (200, 201, 204), resp.text
        return resp.json() if resp.content else None

    def switch(self, part: str, enabled: bool, *, project_id: str | None = None) -> None:
        """Switches a part of the module on or off for the organisation, or for one project."""
        base = f"/api/v1/projects/{project_id}/modules/{MODULE_KEY}" if project_id else self.org_modules
        self.ok(self.client.put(f"{base}/subcomponents/{part}", json={"enabled": enabled}, headers=self.headers))

    def member(self, email: str, *roles: str, project_id: str | None = None) -> str:
        """A project member with these module roles; returns the user id."""
        project_id = project_id or self.project["id"]
        user_id = create_org_user(self.client, self.token, self.org["id"], email)
        self.ok(self.client.post(
            f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": "member"}, headers=self.headers,
        ))
        for role in roles:
            self.ok(self.client.post(
                f"/api/v1/projects/{project_id}/members/{user_id}/module-roles",
                json={"module_key": MODULE_KEY, "role_key": role}, headers=self.headers,
            ))
        return user_id

    def link(self, enabled: bool | None, *, project_id: str | None = None, token: str | None = None):
        """Sets the role link for the organisation, or for one project; returns the response."""
        scope = f"projects/{project_id}" if project_id else f"orgs/{self.org['id']}"
        return self.client.put(
            f"/api/v1/{scope}/module-role-links/{MODULE_KEY}/{LINK_KEY}", json={"enabled": enabled},
            headers=auth_headers(token or self.token),
        )

    def links(self, *, project_id: str | None = None) -> list[dict]:
        scope = f"projects/{project_id}" if project_id else f"orgs/{self.org['id']}"
        return self.ok(self.client.get(f"/api/v1/{scope}/module-role-links", headers=self.headers))

    def holds(self, user_id: str, role: str, *, project_id: str | None = None) -> bool:
        """Whether every way of asking agrees that the person holds the role in the project, and the answer."""
        project = uuid.UUID(project_id or self.project["id"])
        organisation = uuid.UUID(self.org["id"])
        db = SessionLocal()
        try:
            user = must_get(db, User, uuid.UUID(user_id))
            answers = {
                user_satisfies_module_role(db, user, MODULE_KEY, role, organization_id=organisation, project_id=project),
                user_holds_module_role(db, user.id, MODULE_KEY, role, organization_id=organisation, project_id=project),
                user.id in module_role_holder_ids(db, project, MODULE_KEY, role),
            }
        finally:
            db.close()
        assert len(answers) == 1, f"the role checks disagree about {role}: {answers}"
        return answers.pop()


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, f"Comparison Roles {uuid.uuid4().hex[:8]}")


# --- The two parts ----------------------------------------------------------------------------------------------------


def _parts(world: World) -> dict[str, bool]:
    rows = world.ok(world.client.get(f"{world.org_modules}/subcomponents", headers=world.headers))
    return {row["subcomponent_key"]: row["enabled"] for row in rows}


def test_an_organisation_with_decisions_gets_both_parts_switched_on(world):
    assert _parts(world) == {"decision": True, "options_comparison": True}


def test_an_organisation_without_decisions_is_shown_neither_part_nor_role(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Comparison No Decisions Org")
    project = create_project(client, token, org["id"], "Comparison No Decisions")
    headers = auth_headers(token)
    assert client.get(f"/api/v1/orgs/{org['id']}/module-role-links", headers=headers).json() == []
    assert client.get(f"/api/v1/projects/{project['id']}/module-role-links", headers=headers).json() == []
    roles = client.get(f"/api/v1/projects/{project['id']}/module-roles", headers=headers).json()
    assert not [r for r in roles if r["module_key"] == MODULE_KEY]
    resp = client.put(f"/api/v1/orgs/{org['id']}/module-role-links/{MODULE_KEY}/{LINK_KEY}", json={"enabled": False}, headers=headers)
    assert resp.status_code == 404


def test_switching_decisions_off_closes_its_api_and_keeps_options_comparisons(world):
    decisions = f"/api/v1/projects/{world.project['id']}/modules/{MODULE_KEY}"
    assert world.client.get(decisions, headers=world.headers).status_code == 200
    world.switch("decision", False)
    assert world.client.get(decisions, headers=world.headers).status_code == 404
    assert world.client.get(f"{world.org_modules}/decision-types", headers=world.headers).status_code == 404
    assert _parts(world) == {"decision": False, "options_comparison": True}
    assert _offered(world) == {"comparison_lead", "comparison_approver"}


def test_switching_options_comparisons_off_leaves_decisions_as_they_were(world):
    world.switch("options_comparison", False)
    assert world.client.get(f"/api/v1/projects/{world.project['id']}/modules/{MODULE_KEY}", headers=world.headers).status_code == 200
    assert _offered(world) == {"decision_owner", "decision_approver"}
    assert world.links() == []


def _offered(world: World) -> set[str]:
    rows = world.ok(world.client.get(f"/api/v1/projects/{world.project['id']}/module-roles", headers=world.headers))
    return {r["role_key"] for r in rows if r["module_key"] == MODULE_KEY}


# --- Roles and their link ---------------------------------------------------------------------------------------------


def test_a_decision_role_also_carries_the_matching_comparison_role_by_default(world):
    owner = world.member("mca-owner@example.com", "decision_owner")
    approver = world.member("mca-approver@example.com", "decision_approver")
    assert world.holds(owner, "comparison_lead") and not world.holds(owner, "comparison_approver")
    assert world.holds(approver, "comparison_approver") and not world.holds(approver, "comparison_lead")


def test_a_comparison_role_gives_nothing_on_decisions(world):
    lead = world.member("mca-lead@example.com", "comparison_lead", "comparison_approver")
    assert world.holds(lead, "comparison_lead")
    assert not world.holds(lead, "decision_owner") and not world.holds(lead, "decision_approver")
    headers = auth_headers(login(world.client, "mca-lead@example.com", "Password123!"))
    decisions = f"/api/v1/projects/{world.project['id']}/modules/{MODULE_KEY}"
    decision_type = world.client.get(f"{decisions}/decision-types", headers=headers).json()[0]["id"]
    decision = world.ok(world.client.post(
        decisions, json={"title": "Not theirs", "decision_statement": "x", "decision_type_id": decision_type}, headers=world.headers,
    ))
    resp = world.client.put(f"{decisions}/{decision['id']}", json={**decision, "title": "Changed"}, headers=headers)
    assert resp.status_code == 403


def test_switching_the_link_off_leaves_only_directly_granted_roles(world):
    owner = world.member("mca-off-owner@example.com", "decision_owner")
    lead = world.member("mca-off-lead@example.com", "comparison_lead")
    assert world.ok(world.link(False))["enabled"] is False
    assert not world.holds(owner, "comparison_lead") and world.holds(owner, "decision_owner")
    assert world.holds(lead, "comparison_lead")
    world.ok(world.link(True))
    assert world.holds(owner, "comparison_lead")


def test_a_project_follows_itself_then_its_nearest_ancestor_then_the_organisation(world):
    child = create_project(world.client, world.token, world.org["id"], "Comparison Child", parent_project_id=world.project["id"])
    owner = world.member("mca-child-owner@example.com", "decision_owner", project_id=child["id"])

    def state() -> tuple[bool, str]:
        (row,) = world.links(project_id=child["id"])
        assert world.holds(owner, "comparison_lead", project_id=child["id"]) is row["enabled"]
        return row["enabled"], row["source"]

    assert state() == (True, "default")
    world.ok(world.link(False))
    assert state() == (False, "organization")
    world.ok(world.link(True, project_id=world.project["id"]))
    assert state() == (True, "parent_project")
    world.ok(world.link(False, project_id=child["id"]))
    assert state() == (False, "project")
    world.ok(world.link(None, project_id=child["id"]))
    assert state() == (True, "parent_project")


def test_a_group_carries_the_linked_role_to_its_members_and_shows_it(world):
    member = world.member("mca-group-member@example.com")
    group_id = create_project_group(world.client, world.token, world.project["id"], "Deciders", users=[member])
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/groups/{group_id}/module-roles",
        json={"module_key": MODULE_KEY, "role_key": "decision_owner"}, headers=world.headers,
    ))
    assert world.holds(member, "comparison_lead")
    groups = world.ok(world.client.get(f"/api/v1/projects/{world.project['id']}/groups", headers=world.headers))
    held = next(g for g in groups if g["id"] == group_id)["module_roles"]
    assert held == [
        {"module_key": MODULE_KEY, "role_key": "decision_owner", "through": None},
        {"module_key": MODULE_KEY, "role_key": "comparison_lead", "through": "Decision roles"},
    ]


def test_an_organisation_group_carries_the_linked_role(world):
    member = world.member("mca-org-group-member@example.com")
    group_id = create_org_group(world.client, world.token, world.org["id"], "Board", users=[member])
    project_group = create_project_group(world.client, world.token, world.project["id"], "Board here")
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/groups/{project_group}/members",
        json={"org_group_id": group_id}, headers=world.headers,
    ))
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/groups/{project_group}/module-roles",
        json={"module_key": MODULE_KEY, "role_key": "decision_approver"}, headers=world.headers,
    ))
    assert world.holds(member, "comparison_approver")


def test_the_member_list_names_where_a_carried_role_comes_from(world):
    owner = world.member("mca-listed@example.com", "decision_owner")
    both = world.member("mca-listed-both@example.com", "decision_owner", "comparison_lead")
    members = world.ok(world.client.get(f"/api/v1/projects/{world.project['id']}/effective-members", headers=world.headers))
    held = {m["user_id"]: {r["role_key"]: r["through"] for r in m["module_roles"]} for m in members}
    assert held[owner] == {"decision_owner": None, "comparison_lead": "Decision roles"}
    assert held[both] == {"decision_owner": None, "comparison_lead": None}


def test_the_link_counts_only_while_both_parts_are_in_effect(world):
    owner = world.member("mca-parts@example.com", "decision_owner")
    world.switch("decision", False, project_id=world.project["id"])
    assert not world.holds(owner, "comparison_lead")
    assert world.links(project_id=world.project["id"]) == [] and len(world.links()) == 1
    world.switch("decision", True, project_id=world.project["id"])
    assert world.holds(owner, "comparison_lead")


def test_only_an_administrator_or_the_projects_manager_sets_the_link_and_no_token_does(world):
    world.member("mca-plain@example.com", "decision_owner")
    plain = login(world.client, "mca-plain@example.com", "Password123!")
    assert world.link(False, token=plain).status_code == 403
    assert world.link(False, project_id=world.project["id"], token=plain).status_code == 403
    pat = world.ok(world.client.post(
        "/api/v1/me/pats", json={"name": "link", "allowed_organization_ids": [world.org["id"]]}, headers=world.headers,
    ))["token"]
    assert world.link(False, token=pat).status_code == 403
    refused = world.link(False, project_id=world.project["id"], token=pat)
    assert refused.status_code == 403 and "token" in refused.json()["detail"].lower()


def test_another_organisations_administrator_cannot_read_or_set_the_link(client, admin_token, world):
    _org, stranger = create_org_admin_in(client, admin_token, f"Comparison Stranger {uuid.uuid4().hex[:8]}")
    for scope in (f"orgs/{world.org['id']}", f"projects/{world.project['id']}"):
        assert client.get(f"/api/v1/{scope}/module-role-links", headers=auth_headers(stranger)).status_code in (403, 404)
    assert world.link(False, token=stranger).status_code in (403, 404)
    assert world.link(False, project_id=world.project["id"], token=stranger).status_code in (403, 404)


def test_a_change_of_the_link_is_audited_once(world):
    world.ok(world.link(False))
    world.ok(world.link(False))
    world.ok(world.link(True, project_id=world.project["id"]))
    db = SessionLocal()
    try:
        events = db.query(AuditEvent).filter(
            AuditEvent.entity_type == "module_role_link_settings", AuditEvent.organization_id == uuid.UUID(world.org["id"]),
        ).order_by(AuditEvent.created_at, AuditEvent.id).all()
        changes = [e.detail or {} for e in events]
        assert [(c["before"], c["after"], e.project_id is not None) for c, e in zip(changes, events, strict=True)] == [
            (None, False, False), (None, True, True),
        ]
    finally:
        db.close()


def test_the_projects_choice_travels_in_its_bundle_and_from_a_template(world):
    import io
    import json
    import zipfile

    project_id = world.project["id"]
    world.ok(world.link(False, project_id=project_id))
    exported = world.client.get(f"/api/v1/projects/{project_id}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    with zipfile.ZipFile(io.BytesIO(exported.content)) as bundle:
        name = next(n for n in bundle.namelist() if n.endswith("project.json"))
        data = json.loads(bundle.read(name))
    assert data["module_role_links"] == [{"module_key": MODULE_KEY, "link_key": LINK_KEY, "enabled": False}]

    imported = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": "Imported copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=world.headers,
    )
    new_id = world.ok(imported)["project"]["id"]
    (row,) = world.links(project_id=new_id)
    assert (row["enabled"], row["source"], row["own_enabled"]) == (False, "project", False)

    world.ok(world.client.patch(f"/api/v1/projects/{project_id}", json={"is_template": True}, headers=world.headers))
    copied = world.ok(world.client.post("/api/v1/projects", json={
        "organization_id": world.org["id"], "name": "From template", "summary": "", "template_project_id": project_id,
    }, headers=world.headers))
    assert [r["own_enabled"] for r in world.links(project_id=copied["id"])] == [False]


def test_the_organisations_choice_travels_in_its_bundle(world, admin_token):
    world.ok(world.link(False))
    exported = world.client.get(f"/api/v1/orgs/{world.org['id']}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    imported = world.client.post(
        "/api/v1/orgs/import", data={"name": f"{world.org['name']} copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    db = SessionLocal()
    try:
        copy = db.query(OrganizationModuleRoleLink).join(Organization, Organization.id == OrganizationModuleRoleLink.organization_id)
        assert [r.enabled for r in copy.filter(Organization.name == f"{world.org['name']} copy")] == [False]
    finally:
        db.close()


# --- Registration -----------------------------------------------------------------------------------------------------


def test_every_link_is_one_step_and_between_registered_project_roles():
    linked = {(m.key, role) for m in INSTALLED_MODULES for link in m.role_links for role, _source in link.roles}
    for module in INSTALLED_MODULES:
        for link in module.role_links:
            source_module = get_module(link.source_module_key)
            assert source_module is not None
            scopes = {r.role_key: r.scope for r in source_module.roles}
            for role_key, source_role_key in link.roles:
                assert scopes[source_role_key] == "project"
                assert (link.source_module_key, source_role_key) != (module.key, role_key)
    assert (MODULE_KEY, "comparison_lead") in linked


def test_a_carried_role_carries_nothing_further(world, monkeypatch):
    """A second link from the comparison roles gives nothing to a person who holds them only through a Decision role."""
    from dataclasses import replace

    from app.modules import registry
    from app.modules.registry import ModuleRoleDefinition, ModuleRoleLinkDefinition

    decisions = get_module(MODULE_KEY)
    assert decisions is not None
    further = replace(
        decisions,
        roles=(*decisions.roles, ModuleRoleDefinition(role_key="further", name="Further", description="x", scope="project")),
        role_links=(*decisions.role_links, ModuleRoleLinkDefinition(
            key="further", name="Further", description="x", source_module_key=MODULE_KEY, source_label="Comparison roles",
            roles=(("further", "comparison_lead"),),
        )),
    )
    monkeypatch.setitem(registry.get_module_registry(), MODULE_KEY, further)
    owner = world.member("mca-two-steps@example.com", "decision_owner")
    lead = world.member("mca-one-step@example.com", "comparison_lead")
    assert world.holds(owner, "comparison_lead") and not world.holds(owner, "further")
    assert world.holds(lead, "further")
