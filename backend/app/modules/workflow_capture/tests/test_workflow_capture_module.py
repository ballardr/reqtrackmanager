"""Tests for Workflow Capture's registration: its definition, the author and approver roles at both scopes (granted
and revoked through the shared module-role endpoints), the sub-components and the organisation module list, which
shows the module as unavailable while it stores no records."""

from __future__ import annotations

from app.modules.registry import get_module_registry
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_APPROVER_ROLE,
    ORG_WORKFLOW_AUTHOR_ROLE,
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_AUTHOR_ROLE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project


def _enable(client, token, org_id) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{WORKFLOW_CAPTURE_MODULE_KEY}", json={"enabled": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _definition():
    return get_module_registry()[WORKFLOW_CAPTURE_MODULE_KEY]


def test_the_module_is_registered_off_by_default_and_not_yet_implemented():
    definition = _definition()
    assert definition.key == "workflow_capture"
    assert definition.name == "Workflow Capture"
    assert definition.default_enabled is False
    assert definition.implemented is False


def test_the_module_registers_no_artefact_type_data_or_navigation_yet():
    definition = _definition()
    assert definition.artefact_types == ()
    assert definition.frontend_manifest is None
    assert definition.models_import_path is None
    assert definition.migrations_dir is None
    assert definition.project_bundle_hooks is None and definition.no_project_bundle
    assert definition.org_bundle_hooks is None and definition.no_org_bundle


def test_each_role_has_a_scope_and_the_approver_roles_carry_only_the_approve_atom():
    roles = {role.role_key: role for role in _definition().roles}
    assert {key: role.scope for key, role in roles.items()} == {
        WORKFLOW_AUTHOR_ROLE: "project", WORKFLOW_APPROVER_ROLE: "project",
        ORG_WORKFLOW_AUTHOR_ROLE: "org", ORG_WORKFLOW_APPROVER_ROLE: "org",
    }
    for key in (WORKFLOW_APPROVER_ROLE, ORG_WORKFLOW_APPROVER_ROLE):
        assert roles[key].permissions == ("workflow:approve_baseline:",)
    for key in (WORKFLOW_AUTHOR_ROLE, ORG_WORKFLOW_AUTHOR_ROLE):
        assert roles[key].permissions == ("workflow:manage:", "workflow_step:manage:")


def test_the_author_and_approver_permissions_never_overlap():
    """Segregation of duties: no role holds both the edit and the approve atom."""
    for role in _definition().roles:
        held = set(role.permissions)
        assert not ({"workflow:manage:", "workflow:approve_baseline:"} <= held)


def test_the_sub_components_separate_the_project_and_organisation_surfaces():
    by_key = {sub.key: sub for sub in _definition().sub_components}
    assert set(by_key) == {WORKFLOW_SUBCOMPONENT_KEY, ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY}
    assert by_key[ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY].organization_only is True
    assert by_key[WORKFLOW_SUBCOMPONENT_KEY].organization_only is False
    assert all(sub.default_enabled for sub in by_key.values())


def test_an_organisation_administrator_sees_the_module_listed_as_not_implemented(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Workflow Capture Listing Co")
    resp = client.get(f"/api/v1/orgs/{org['id']}/modules", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    entry = next(item for item in resp.json() if item["module_key"] == WORKFLOW_CAPTURE_MODULE_KEY)
    assert entry["name"] == "Workflow Capture"
    assert entry["implemented"] is False
    assert entry["default_enabled"] is False
    assert entry["frontend_manifest"] is None


def test_project_and_organisation_roles_are_granted_and_revoked(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Workflow Capture Roles Co")
    _enable(client, token, org["id"])
    project = create_project(client, token, org["id"], "Workflow Capture Roles Project")
    user_id = create_org_user(client, token, org["id"], "workflow.roles@example.com")

    for role in (WORKFLOW_AUTHOR_ROLE, WORKFLOW_APPROVER_ROLE):
        resp = client.post(
            f"/api/v1/projects/{project['id']}/members/{user_id}/module-roles",
            json={"module_key": WORKFLOW_CAPTURE_MODULE_KEY, "role_key": role}, headers=auth_headers(token),
        )
        assert resp.status_code == 204, resp.text
    for role in (ORG_WORKFLOW_AUTHOR_ROLE, ORG_WORKFLOW_APPROVER_ROLE):
        resp = client.post(
            f"/api/v1/orgs/{org['id']}/users/{user_id}/module-roles",
            json={"module_key": WORKFLOW_CAPTURE_MODULE_KEY, "role_key": role}, headers=auth_headers(token),
        )
        assert resp.status_code == 204, resp.text

    revoke = client.delete(
        f"/api/v1/orgs/{org['id']}/users/{user_id}/module-roles/{WORKFLOW_CAPTURE_MODULE_KEY}/{ORG_WORKFLOW_APPROVER_ROLE}",
        headers=auth_headers(token),
    )
    assert revoke.status_code == 204, revoke.text


def test_a_project_role_cannot_be_granted_at_organisation_scope(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Workflow Capture Scope Co")
    _enable(client, token, org["id"])
    user_id = create_org_user(client, token, org["id"], "workflow.scope@example.com")
    resp = client.post(
        f"/api/v1/orgs/{org['id']}/users/{user_id}/module-roles",
        json={"module_key": WORKFLOW_CAPTURE_MODULE_KEY, "role_key": WORKFLOW_AUTHOR_ROLE}, headers=auth_headers(token),
    )
    assert resp.status_code == 400, resp.text
