"""
Module: test_server_admin_isolation

The server administrator role gives no access to data within an organisation (I-M-05).

Responsibilities:
- Walk every organisation- and project-scoped route twice, as a person with the server administrator flag and without
  it, and require the same answer except on the listed tenancy, provisioning and role-granting routes. Done for a person
  who belongs to neither and for one who is an ordinary member of the project.
- Pin the two sides of the exceptions: a flagged ordinary member gains no approval, and a flagged outsider can still
  grant a role.

Design decisions:
- Comparing the two answers isolates what the flag does, whatever each route otherwise requires of the caller.
- A check made inside a handler, which a walk with unknown record ids cannot reach, is guarded by the list of files that
  may read the flag in `test_server_subscription_roles.py`.

Dependencies: the application's OpenAPI description, `tests.conftest`.
"""

from __future__ import annotations

import re
import uuid

import pytest

from app.database import SessionLocal
from app.main import app
from app.models.user import User
from app.modules import registry
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

#: Routes the flag may answer differently, each with why. A method and the path as the OpenAPI description writes it.
_FLAG_ROUTES: dict[str, str] = {
    "DELETE /api/v1/orgs/{organization_id}": "delete an organisation",
    "GET /api/v1/orgs/{organization_id}": "the directory record of an organisation (name and logo)",
    "POST /api/v1/orgs/{organization_id}/disable": "suspend an organisation",
    "POST /api/v1/orgs/{organization_id}/enable": "lift a suspension",
    "POST /api/v1/orgs/{organization_id}/join-as-admin": "add oneself as an organisation administrator (audited)",
    "DELETE /api/v1/orgs/{organization_id}/membership": "leave an organisation",
    "POST /api/v1/orgs/{organization_id}/users": "create a user (I-M-05)",
    "GET /api/v1/orgs/{organization_id}/storage": "storage rules and byte counts",
    "PUT /api/v1/orgs/{organization_id}/storage": "set the storage rules",
    "GET /api/v1/orgs/{organization_id}/work-limit": "the limit on large operations and counts of them",
    "PUT /api/v1/orgs/{organization_id}/work-limit": "set the limit on large operations",
    "GET /api/v1/system/orgs/{organization_id}/module-entitlements": "module entitlements",
    "PUT /api/v1/system/orgs/{organization_id}/module-entitlements/{module_key}": "module entitlements",
    "POST /api/v1/system/orgs/{organization_id}/module-entitlements/{module_key}/preview": "module entitlements",
    "POST /api/v1/orgs/{organization_id}/users/{user_id}/roles": "grant a role",
    "DELETE /api/v1/orgs/{organization_id}/users/{user_id}/roles/{role}": "revoke a role",
    "POST /api/v1/orgs/{organization_id}/users/{user_id}/module-roles": "grant a module role",
    "DELETE /api/v1/orgs/{organization_id}/users/{user_id}/module-roles/{module_key}/{role_key}": "revoke a module role",
    "POST /api/v1/orgs/{organization_id}/custom-roles/{role_id}/users/{user_id}": "grant a custom role",
    "DELETE /api/v1/orgs/{organization_id}/custom-roles/{role_id}/users/{user_id}": "revoke a custom role",
    "POST /api/v1/orgs/{organization_id}/custom-roles/{role_id}/groups/{org_group_id}": "grant a custom role",
    "DELETE /api/v1/orgs/{organization_id}/custom-roles/{role_id}/groups/{org_group_id}": "revoke a custom role",
}

def _set_server_admin(email: str, value: bool) -> None:
    db = SessionLocal()
    try:
        db.query(User).filter(User.email == email).update({User.is_server_admin: value})
        db.commit()
    finally:
        db.close()


def _walk(client, token: str, organization_id: str, project_id: str) -> dict[str, int]:
    """Every scoped route's status for the caller. Records named in a path do not exist, so nothing is changed by a
    route that needs one."""
    statuses: dict[str, int] = {}
    unknown = str(uuid.uuid4())
    for path, operations in sorted(app.openapi()["paths"].items()):
        if "{organization_id}" not in path and "{project_id}" not in path:
            continue
        url = path.replace("{organization_id}", organization_id).replace("{project_id}", project_id)
        url = re.sub(r"\{[^}]+\}", unknown, url)
        for method in sorted(operations):
            key = f"{method.upper()} {path}"
            if key in _FLAG_ROUTES:
                continue
            body = {"json": {}} if method in ("post", "put", "patch") else {}
            statuses[key] = client.request(method.upper(), url, headers=auth_headers(token), **body).status_code
    return statuses


@pytest.mark.parametrize("membership", ["none", "project_member"])
def test_the_server_admin_flag_opens_nothing_inside_an_organisation(client, admin_token, membership):
    org, owner = create_org_admin_in(client, admin_token, f"Isolation {membership}")
    for key in registry.get_module_registry():
        client.put(f"/api/v1/orgs/{org['id']}/modules/{key}", json={"enabled": True}, headers=auth_headers(owner))
    project = create_project(client, owner, org["id"], "Isolation project")
    email = f"isolation_{membership}@example.com"
    if membership == "none":
        other, other_owner = create_org_admin_in(client, admin_token, "Isolation elsewhere")
        create_org_user(client, other_owner, other["id"], email)
    else:
        user_id = create_org_user(client, owner, org["id"], email)
        assert client.post(
            f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"}, headers=auth_headers(owner),
        ).status_code == 204
    token = login(client, email, "Password123!")

    ordinary = _walk(client, token, org["id"], project["id"])
    _set_server_admin(email, True)
    flagged = _walk(client, token, org["id"], project["id"])

    differences = {key: (ordinary[key], flagged[key]) for key in ordinary if ordinary[key] != flagged[key]}
    assert differences == {}, "The server administrator flag changed these answers (without, with)"


def test_a_server_administrator_who_is_a_member_gains_no_approval_right(client, admin_token):
    from app.modules.decisions.models import Decision
    from app.modules.decisions.service import submit_decision_for_review
    from app.modules.decisions.tests.test_decisions_api import _base
    from app.modules.decisions.tests.test_decisions_workflow import (
        _create_decision,
        _current_user_id,
        _first_decision_type_id,
    )

    org, owner = create_org_admin_in(client, admin_token, "Isolation approval")
    client.put(f"/api/v1/orgs/{org['id']}/modules/decisions", json={"enabled": True}, headers=auth_headers(owner))
    project = create_project(client, owner, org["id"], "Isolation approval project")
    email = "isolation_approval@example.com"
    user_id = create_org_user(client, owner, org["id"], email)
    assert client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"}, headers=auth_headers(owner),
    ).status_code == 204
    _set_server_admin(email, True)
    owner_id = _current_user_id(client, owner)
    decision_id = _create_decision(
        project_id=uuid.UUID(project["id"]), decision_type_id=_first_decision_type_id(uuid.UUID(project["id"])),
        user_id=owner_id, code="DEC-001",
    )
    db = SessionLocal()
    try:
        decision = db.get(Decision, decision_id)
        assert decision is not None
        submit_decision_for_review(db, decision, owner_id)
        db.commit()
    finally:
        db.close()
    refused = client.post(
        f"{_base(project['id'])}/{decision_id}/approve", json={"comment": "Fine."},
        headers=auth_headers(login(client, email, "Password123!")),
    )
    assert refused.status_code == 403, refused.text


def test_a_server_administrator_may_still_grant_roles_without_a_membership(client, admin_token):
    org, owner = create_org_admin_in(client, admin_token, "Isolation grants")
    client.put(f"/api/v1/orgs/{org['id']}/modules/compliance", json={"enabled": True}, headers=auth_headers(owner))
    user_id = create_org_user(client, owner, org["id"], "isolation_grantee@example.com")
    role = client.post(
        f"/api/v1/orgs/{org['id']}/users/{user_id}/roles", json={"user_id": user_id, "role": "org_admin"},
        headers=auth_headers(admin_token),
    )
    assert role.status_code == 204, role.text
    standard = client.post(
        f"/api/v1/orgs/{org['id']}/modules/compliance/standards",
        json={"reference": "ISO-1", "name": "Standard", "initial_version_label": "1.0"}, headers=auth_headers(owner),
    ).json()
    members = f"/api/v1/orgs/{org['id']}/modules/compliance/standards/{standard['id']}/members"
    granted = client.post(
        f"{members}/{user_id}/roles", json={"role_key": "standards_contributor"}, headers=auth_headers(admin_token),
    )
    assert granted.status_code == 204, granted.text
    # Granting is all it opens: the content stays closed.
    assert client.get(members, headers=auth_headers(admin_token)).status_code in (403, 404)
