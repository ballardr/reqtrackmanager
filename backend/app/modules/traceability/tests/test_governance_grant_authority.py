"""Tests for the organisation's check of the right to grant a required group's roles (`modules.traceability.
grant_authority`, `services.managed_grants.grant_authority`): off by default, who may switch it, which changes it
refuses (adding, adding roles, and a mode, target, exemption or project choice that widens), the open-ended reach, the
preview, the audit event and the organisation bundle."""

from __future__ import annotations

import io
import json
import uuid as uuid_lib
import zipfile

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.traceability import grant_authority
from app.modules.traceability._shared import GOVERNANCE_ORG_MANAGER_ROLE, TRACEABILITY_MODULE_KEY
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from app.modules.traceability.tests.test_governance_required_groups import PM, STAKEHOLDER, World
from tests.conftest import auth_headers, create_org_user, create_project, login


class Delegation(World):
    """A required groups world with a delegate: a member holding only Organisation Governance Manager."""

    def __init__(self, client, admin_token, name: str) -> None:
        super().__init__(client, admin_token, name)
        email = f"delegate_{self.slug}@example.com"
        self.delegate_id = create_org_user(client, self.token, self.org_id, email)
        resp = client.post(
            f"/api/v1/orgs/{self.org_id}/users/{self.delegate_id}/module-roles",
            json={"module_key": TRACEABILITY_MODULE_KEY, "role_key": GOVERNANCE_ORG_MANAGER_ROLE}, headers=self.headers,
        )
        assert resp.status_code == 204, resp.text
        self.delegate_token = login(client, email, "Password123!")
        self.delegate = auth_headers(self.delegate_token)

    def authority_url(self) -> str:
        return f"/api/v1/orgs/{self.org_id}/modules/{TRACEABILITY_MODULE_KEY}/required-group-authority"

    def check(self, required: bool, *, status: int = 200, headers=None) -> dict:
        resp = self.client.put(self.authority_url(), json={"required": required}, headers=headers or self.headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    def manages(self, project_id: str) -> None:
        resp = self.client.post(
            f"/api/v1/projects/{project_id}/roles", json={"user_id": self.delegate_id, "role": "project_manager"},
            headers=self.headers,
        )
        assert resp.status_code == 204, resp.text

    def add(self, profile, *, roles=(STAKEHOLDER,), status=201, name="Reviewers"):
        return self.require(profile, name=name, roles=roles, status=status, token=self.delegate_token)


@pytest.fixture
def world(client, admin_token):
    return Delegation(client, admin_token, f"Grant Authority {uuid_lib.uuid4().hex[:8]}")


def _targeted(world, mode="enforced", *projects, include_children=False, name="Regulated"):
    return world.profile(
        name, mode=mode, target_kind="selected_projects",
        targets=[{"project_id": p, "include_children": include_children} for p in projects],
    )


def test_the_check_is_off_by_default_so_a_governance_holder_adds_a_group(world):
    state = world.client.get(world.authority_url(), headers=world.delegate).json()
    assert (state["required"], state["can_change"], state["groups"]) == (False, False, [])
    world.add(_targeted(world, "enforced", world.project["id"]))


def test_only_a_signed_in_organisation_administrator_switches_it_and_the_switch_is_audited(world):
    world.check(True, status=403, headers=world.delegate)
    world.check(True, status=403, headers=world.token_headers())
    assert world.check(True)["required"] is True
    assert world.check(True)["required"] is True
    with SessionLocal() as db:
        events = db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == grant_authority.AUDIT_ENTITY_TYPE, AuditEvent.entity_id == world.org_id,
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all()
        assert [e.detail for e in events] == [{"before": {"required": False}, "after": {"required": True}}]
    assert world.check(False)["required"] is False


def test_switching_it_on_lists_the_groups_in_place_and_withdraws_nothing(world):
    profile = world.profile()
    world.require(profile, org_group=world.org_group)
    state = world.check(True)
    assert [(g["profile_name"], g["group_name"], g["defined"], g["roles"]) for g in state["groups"]] == [
        ("Regulated", "Safety", False, ["Stakeholder"])
    ]
    assert world.org_group_roles(world.project["id"])["Safety"]["required_by"] == ["Regulated"]


def test_adding_a_group_is_refused_naming_the_role_and_project_and_nothing_changes(world):
    other = create_project(world.client, world.token, world.org_id, "Beta")
    world.manages(world.project["id"])
    world.check(True)
    profile = _targeted(world, "enforced", world.project["id"], other["id"])
    refused = world.add(profile, roles=(PM,), status=403)
    assert "Project Manager in Beta" in refused["detail"] and "Existing" not in refused["detail"]
    assert "Reviewers" not in world.groups(world.project["id"]) and "Reviewers" not in world.groups(other["id"])
    preview = world.client.post(
        world.url(profile["id"], "/access-preview"),
        json={"required_group": {"group": {"group_name": "Reviewers", "roles": [PM]}}}, headers=world.delegate,
    )
    assert preview.status_code == 403 and preview.json()["detail"] == refused["detail"]
    # With the right in every project reached, the same change is accepted.
    world.manages(other["id"])
    world.add(profile, roles=(PM,))


def test_a_profile_reaching_later_projects_needs_the_organisation_wide_right(world):
    world.manages(world.project["id"])
    world.check(True)
    everything = world.profile("Everything")
    refused = world.add(everything, status=403)
    assert refused["detail"].count("Stakeholder in projects created later") == 1
    tree = _targeted(world, "default", world.project["id"], include_children=True, name="Tree")
    assert "projects created later" in world.add(tree, status=403)["detail"]
    # An Opt-in profile reaches a later project only when that project chooses it.
    world.add(world.profile("Offered", mode="opt_in"))
    world.add(_targeted(world, "enforced", world.project["id"], name="Only this"))


def test_adding_a_role_is_checked_and_narrowing_is_not(world):
    world.manages(world.project["id"])
    other = create_project(world.client, world.token, world.org_id, "Beta")
    profile = _targeted(world, "enforced", other["id"])
    body = world.require(profile, name="Reviewers")
    group_id = body["groups"][0]["id"]
    world.check(True)
    url = world.url(profile["id"], f"/required-groups/{group_id}")
    wider = world.client.put(url, json={"group_name": "Reviewers", "roles": [STAKEHOLDER, PM]}, headers=world.delegate)
    assert wider.status_code == 403 and "Project Manager in Beta" in wider.json()["detail"]
    assert "Stakeholder" not in wider.json()["detail"]
    renamed = world.client.put(url, json={"group_name": "Checkers", "roles": [STAKEHOLDER]}, headers=world.delegate)
    assert renamed.status_code == 200, renamed.text
    assert world.client.delete(url, headers=world.delegate).status_code == 200


def test_a_mode_target_or_exemption_change_that_widens_is_refused(world):
    world.manages(world.project["id"])
    other = create_project(world.client, world.token, world.org_id, "Beta")
    profile = _targeted(world, "enforced", world.project["id"], other["id"])
    exempt = {"project_id": other["id"], "include_children": False, "reason": ""}
    assert world.client.post(world.url(profile["id"], "/exemptions"), json=exempt, headers=world.headers).status_code == 200
    world.require(profile, name="Reviewers")
    world.check(True)

    lifted = world.client.delete(world.url(profile["id"], f"/exemptions/{other['id']}"), headers=world.delegate)
    assert lifted.status_code == 403 and "Stakeholder in Beta" in lifted.json()["detail"]
    # A Default profile ignores exemptions, so changing the mode would reach the exempt project too.
    moded = world.client.patch(world.url(profile["id"]), json={"mode": "default"}, headers=world.delegate)
    assert moded.status_code == 403 and "Stakeholder in Beta" in moded.json()["detail"]
    everywhere = world.targets(profile["id"], "all_projects", status=403, headers=world.delegate)
    assert "projects created later" in everywhere["detail"]
    # Narrowing stays with the governance permission.
    world.targets(profile["id"], "selected_projects", [{"project_id": other["id"]}], headers=world.delegate)
    assert world.client.delete(world.url(profile["id"]), headers=world.delegate).status_code == 204


def test_a_profile_without_a_required_group_is_never_checked(world):
    world.check(True)
    profile = _targeted(world, "default", world.project["id"])
    assert world.client.patch(world.url(profile["id"]), json={"mode": "enforced"}, headers=world.delegate).status_code == 200
    world.targets(profile["id"], "all_projects", headers=world.delegate)


def test_a_projects_choice_needs_the_right_to_grant_in_that_project(world):
    profile = world.profile("Offered", mode="opt_in")
    world.require(profile, name="Reviewers", roles=(PM,))
    world.check(True)
    base = f"/api/v1/projects/{world.project['id']}/modules/{TRACEABILITY_MODULE_KEY}/profiles/{profile['id']}"
    # Opening the project: the organisation role holds its governance permission, but no right to grant its roles.
    assert world.client.post(
        f"/api/v1/projects/{world.project['id']}/roles", json={"user_id": world.delegate_id, "role": "stakeholder"},
        headers=world.headers,
    ).status_code == 204
    preview = world.client.post(f"{base}/access-preview", json={"opted_in": True}, headers=world.delegate)
    assert preview.status_code == 403, preview.text
    refused = world.client.put(f"{base}/choice", json={"opted_in": True}, headers=world.delegate)
    assert refused.status_code == 403 and "Project Manager in Existing" in refused.json()["detail"]
    world.manages(world.project["id"])
    accepted = world.client.put(f"{base}/choice", json={"opted_in": True}, headers=world.delegate)
    assert accepted.status_code == 200, accepted.text


def test_a_custom_role_needs_the_right_to_grant_the_organisations_roles(world):
    world.manages(world.project["id"])
    role_id = world.custom_role(permissions=["requirement:view:"])
    world.check(True)
    refused = world.add(
        _targeted(world, "enforced", world.project["id"]), roles=({"kind": "custom", "key": role_id},), status=403,
    )
    assert "in Existing" in refused["detail"]


def test_the_organisation_bundle_switches_it_on_and_never_off(client, admin_token):
    org, token = _setup(client, admin_token, f"Authority Bundle {uuid_lib.uuid4().hex[:8]}")
    url = f"/api/v1/orgs/{org['id']}/modules/{TRACEABILITY_MODULE_KEY}/required-group-authority"
    _create(client, token, org["id"], "Regulated")

    def export() -> bytes:
        resp = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
        return resp.content

    def entry(content: bytes):
        return json.loads(zipfile.ZipFile(io.BytesIO(content)).read("org.json"))["governance_grant_authority"]

    off = export()
    assert entry(off) is None
    assert client.put(url, json={"required": True}, headers=auth_headers(token)).status_code == 200
    on = export()
    assert entry(on) == {"required": True}

    imported = client.post(
        "/api/v1/orgs/import", files={"file": ("org.zip", on, "application/zip")},
        data={"name": f"Imported {uuid_lib.uuid4().hex[:8]}"}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    with SessionLocal() as db:
        new_id = uuid_lib.UUID(imported.json()["organization"]["id"])
        assert grant_authority.is_required(db, new_id) is True

    merged = client.post(
        f"/api/v1/orgs/{org['id']}/import/merge", files={"file": ("org.zip", off, "application/zip")},
        headers=auth_headers(token),
    )
    assert merged.status_code == 200, merged.text
    assert client.get(url, headers=auth_headers(token)).json()["required"] is True
