"""Member role visibility: who may read the member list with effective roles, the project and organisation settings that
decide it, inheritance through nested projects, enforcement by the organisation, what the list discloses, the bundles and
template projects, and the audit trail."""

from __future__ import annotations

import io
import json
import zipfile

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.project import Project
from tests.conftest import auth_headers, create_org_user, create_project, login

PASSWORD = "Password123!"


def _person(client, admin, org_id, project_id, email, role="member") -> tuple[str, str]:
    """A project member holding `role`: `(user id, bearer token)`."""
    user_id = create_org_user(client, admin, org_id, email)
    resp = client.post(f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(admin))
    assert resp.status_code == 204, resp.text
    return user_id, login(client, email, PASSWORD)


def _list(client, token, project_id, **params):
    return client.get(f"/api/v1/projects/{project_id}/member-roles", params=params, headers=auth_headers(token))


def _set(client, token, project_id, value):
    return client.put(f"/api/v1/projects/{project_id}/member-role-visibility", json={"visibility": value}, headers=auth_headers(token))


def _org(client, token, org_id, visibility, enforced=False):
    return client.put(
        f"/api/v1/orgs/{org_id}/member-role-visibility", json={"visibility": visibility, "enforced": enforced}, headers=auth_headers(token),
    )


def _settings(client, token, project_id) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}/member-role-visibility", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- who may read the list ------------------------------------------------------------------------------------


def test_by_default_only_managers_read_the_list(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Default Visibility")
    _viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    _stakeholder_id, stakeholder = _person(client, admin_token, org_id, project["id"], "stakeholder@example.com", "stakeholder")
    _admin_id, project_admin = _person(client, admin_token, org_id, project["id"], "padmin@example.com", "project_administrator")

    assert _list(client, viewer, project["id"]).status_code == 403
    assert _list(client, stakeholder, project["id"]).status_code == 403
    assert _list(client, project_admin, project["id"]).status_code == 200
    assert _list(client, admin_token, project["id"]).status_code == 200
    settings = _settings(client, viewer, project["id"])
    assert (settings["visibility"], settings["source"], settings["can_manage"], settings["can_see_roles"]) == (
        "managers", "organization", False, False,
    )
    assert _settings(client, project_admin, project["id"])["can_see_roles"] is True


def test_an_organisation_admin_with_no_project_role_reads_the_list(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Org Admin Project")
    create_org_user(client, admin_token, org_id, "orgadmin@example.com", role="org_admin")
    org_admin = login(client, "orgadmin@example.com", PASSWORD)
    assert _list(client, org_admin, project["id"]).status_code == 200
    assert _settings(client, org_admin, project["id"])["can_manage"] is True


def test_widening_a_project_lets_every_viewer_read_it(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Widened")
    viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert _list(client, viewer, project["id"]).status_code == 403

    assert _set(client, admin_token, project["id"], "members").status_code == 200
    resp = _list(client, viewer, project["id"])
    assert resp.status_code == 200, resp.text
    by_id = {m["user_id"]: m for m in resp.json()}
    assert by_id[viewer_id]["roles"] == ["member"] and by_id[viewer_id]["effective_role"] == "member"
    assert _settings(client, viewer, project["id"])["can_see_roles"] is True

    assert _set(client, admin_token, project["id"], "managers").status_code == 200
    assert _list(client, viewer, project["id"]).status_code == 403


def test_a_non_member_never_reads_the_list_whatever_the_setting(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Closed")
    other = create_project(client, admin_token, org_id, "Elsewhere")
    _outsider_id, outsider = _person(client, admin_token, org_id, other["id"], "outsider@example.com")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    assert _list(client, outsider, project["id"]).status_code == 403
    assert client.get(f"/api/v1/projects/{project['id']}/member-role-visibility", headers=auth_headers(outsider)).status_code == 403


def test_only_a_manager_changes_the_project_setting(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Who Sets It")
    _viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert _set(client, viewer, project["id"], "members").status_code == 403
    assert _set(client, admin_token, project["id"], "sometimes").status_code == 422


# --- what the list discloses ----------------------------------------------------------------------------------


def test_the_list_carries_names_handles_and_roles_but_no_email_or_provenance(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Disclosure")
    _manager_id, _manager = _person(client, admin_token, org_id, project["id"], "boss.manager@example.com", "project_manager")
    viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": viewer_id, "role": "stakeholder"}, headers=auth_headers(admin_token),
    ).status_code == 204
    assert _set(client, admin_token, project["id"], "members").status_code == 200

    resp = _list(client, viewer, project["id"])
    rows = {m["display_name"]: m for m in resp.json()}
    assert set(rows["viewer"]) == {"user_id", "display_name", "handle", "is_service_account", "effective_role", "roles", "module_roles"}
    assert rows["viewer"]["roles"] == ["stakeholder", "member"]
    assert rows["viewer"]["effective_role"] == "stakeholder"
    assert rows["viewer"]["handle"]
    assert "@example.com" not in resp.text
    assert "sources" not in resp.text


def test_the_handle_is_withheld_while_the_organisation_hides_handles(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "No Handles")
    _viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    current = client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(admin_token)).json()
    off = client.put(
        f"/api/v1/orgs/{org_id}/handles/settings",
        json={"enabled": False, "self_service": current["self_service"], "rule": current["rule"]}, headers=auth_headers(admin_token),
    )
    assert off.status_code == 200, off.text
    assert all(m["handle"] is None for m in _list(client, viewer, project["id"]).json())


def test_module_roles_match_the_managers_view_and_search_and_paging_work(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Module Roles")
    officer_id, _officer = _person(client, admin_token, org_id, project["id"], "officer@example.com")
    _person(client, admin_token, org_id, project["id"], "zed@example.com")
    _person(client, admin_token, org_id, project["id"], "amy@example.com")
    granted = client.post(
        f"/api/v1/projects/{project['id']}/members/{officer_id}/module-roles",
        json={"module_key": "compliance", "role_key": "compliance_officer"}, headers=auth_headers(admin_token),
    )
    assert granted.status_code == 204, granted.text

    manager_view = client.get(f"/api/v1/projects/{project['id']}/effective-members", headers=auth_headers(admin_token)).json()
    expected = {m["user_id"]: m["module_roles"] for m in manager_view}
    resp = _list(client, admin_token, project["id"])
    assert {m["user_id"]: m["module_roles"] for m in resp.json()} == expected
    assert expected[officer_id] == [{"module_key": "compliance", "role_key": "compliance_officer"}]

    names = [m["display_name"] for m in resp.json()]
    assert names == sorted(names, key=str.lower)
    page = _list(client, admin_token, project["id"], limit=2, offset=1)
    assert page.headers["X-Total-Count"] == str(len(names))
    assert [m["display_name"] for m in page.json()] == names[1:3]
    found = _list(client, admin_token, project["id"], search="@AM")
    assert [m["display_name"] for m in found.json()] == ["amy"]


# --- inheritance and enforcement ------------------------------------------------------------------------------


def test_a_project_follows_its_ancestor_then_the_organisation(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Visibility Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Visibility Child", parent_project_id=parent["id"])
    assert _settings(client, admin_token, child["id"])["source"] == "organization"

    assert _org(client, admin_token, org_id, "members").status_code == 200
    assert (_settings(client, admin_token, child["id"])["visibility"], _settings(client, admin_token, child["id"])["source"]) == (
        "members", "organization",
    )

    assert _set(client, admin_token, parent["id"], "managers").status_code == 200
    inherited = _settings(client, admin_token, child["id"])
    assert (inherited["visibility"], inherited["source"], inherited["own_visibility"], inherited["has_parent"]) == (
        "managers", "parent_project", None, True,
    )

    assert _set(client, admin_token, child["id"], "members").status_code == 200
    own = _settings(client, admin_token, child["id"])
    assert (own["visibility"], own["source"], own["own_visibility"]) == ("members", "project", "members")

    assert _set(client, admin_token, child["id"], None).status_code == 200
    assert _settings(client, admin_token, child["id"])["source"] == "parent_project"


def test_enforcement_overrides_every_project_value_and_lifting_it_restores_them(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Enforced")
    _viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    assert _list(client, viewer, project["id"]).status_code == 200

    assert _org(client, admin_token, org_id, "managers", enforced=True).status_code == 200
    settings = _settings(client, viewer, project["id"])
    assert (settings["visibility"], settings["enforced"], settings["own_visibility"]) == ("managers", True, "members")
    assert _list(client, viewer, project["id"]).status_code == 403
    assert _set(client, admin_token, project["id"], "members").status_code == 409
    assert _set(client, admin_token, project["id"], "managers").status_code == 200

    assert _set(client, admin_token, project["id"], None).status_code == 200
    assert _org(client, admin_token, org_id, "managers", enforced=False).status_code == 200
    assert _settings(client, admin_token, project["id"])["enforced"] is False


def test_only_managers_only_can_be_enforced_and_only_an_organisation_admin_sets_it(client, admin_token, org_id):
    assert _org(client, admin_token, org_id, "members", enforced=True).status_code == 422
    assert _org(client, admin_token, org_id, "sometimes").status_code == 422
    project = create_project(client, admin_token, org_id, "Org Setting")
    _viewer_id, viewer = _person(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert _org(client, viewer, org_id, "members").status_code == 403
    read = client.get(f"/api/v1/orgs/{org_id}/member-role-visibility", headers=auth_headers(viewer))
    assert read.status_code == 200 and read.json() == {"visibility": "managers", "enforced": False}


def test_a_token_cannot_change_the_setting_and_a_project_limited_token_cannot_read_another_project(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Token Project")
    other = create_project(client, admin_token, org_id, "Token Other")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    assert _set(client, admin_token, other["id"], "members").status_code == 200
    made = client.post(
        "/api/v1/me/pats", json={"name": "scoped", "allowed_organization_ids": [org_id], "allowed_project_ids": [project["id"]]},
        headers=auth_headers(admin_token),
    )
    assert made.status_code == 201, made.text
    pat = made.json()["token"]
    assert _list(client, pat, project["id"]).status_code == 200
    assert _list(client, pat, other["id"]).status_code == 403
    assert _set(client, pat, project["id"], "managers").status_code == 403
    assert _org(client, pat, org_id, "managers").status_code == 403


# --- bundles, templates and the audit trail -------------------------------------------------------------------


def test_the_project_bundle_and_a_template_carry_the_setting(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Bundle Source")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(admin_token))
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": "Bundle Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    assert _settings(client, admin_token, imported.json()["project"]["id"])["own_visibility"] == "members"

    patched = client.patch(f"/api/v1/projects/{project['id']}", json={"is_template": True}, headers=auth_headers(admin_token))
    assert patched.status_code == 200, patched.text
    made = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "From Template", "summary": "", "template_project_id": project["id"]},
        headers=auth_headers(admin_token),
    )
    assert made.status_code == 201, made.text
    assert _settings(client, admin_token, made.json()["id"])["own_visibility"] == "members"


def test_an_unknown_bundle_value_follows_the_organisation(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Tampered")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(admin_token)).content
    source = zipfile.ZipFile(io.BytesIO(exported))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "project.json":
                body = json.loads(data)
                body["member_role_visibility"] = "everyone"
                data = json.dumps(body).encode()
            target.writestr(item, data)
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": "Tampered Copy"},
        files={"file": ("bundle.zip", out.getvalue(), "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    settings = _settings(client, admin_token, imported.json()["project"]["id"])
    assert (settings["own_visibility"], settings["visibility"]) == (None, "managers")


def test_the_organisation_bundle_carries_both_settings(client, admin_token, org_id):
    assert _org(client, admin_token, org_id, "managers", enforced=True).status_code == 200
    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(admin_token))
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Visibility Copy"}, files={"file": ("bundle.zip", exported.content, "application/zip")},
        headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    copy_id = imported.json()["organization"]["id"]
    read = client.get(f"/api/v1/orgs/{copy_id}/member-role-visibility", headers=auth_headers(admin_token))
    assert read.json() == {"visibility": "managers", "enforced": True}


def test_every_change_is_audited_with_before_and_after(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Audited")
    assert _set(client, admin_token, project["id"], "members").status_code == 200
    assert _org(client, admin_token, org_id, "members").status_code == 200
    with SessionLocal() as db:
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.entity_type == "member_role_visibility_settings")
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ).all()
        project_row = db.get(Project, project["id"])
        assert project_row is not None and project_row.member_role_visibility == "members"
    assert [e.detail for e in events] == [
        {"member_role_visibility": {"before": None, "after": "members"}},
        {
            "before": {"member_role_visibility": "managers", "enforced": False},
            "after": {"member_role_visibility": "members", "enforced": False},
        },
    ]
    assert events[0].project_id is not None and events[1].project_id is None
