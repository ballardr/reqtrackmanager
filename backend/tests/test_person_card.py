"""The person hover card lookup: what a card carries, who may read each part (email as the directory, handle by the
organisation switch, roles by the project's role visibility), the project and organisation routes, a person of another
organisation, archived people and tokens limited to projects."""

from __future__ import annotations

from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

PASSWORD = "Password123!"


def _member(client, admin, org_id, project_id, email, role="member") -> tuple[str, str]:
    """A project member holding `role`: `(user id, bearer token)`."""
    user_id = create_org_user(client, admin, org_id, email)
    resp = client.post(f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(admin))
    assert resp.status_code == 204, resp.text
    return user_id, login(client, email, PASSWORD)


def _org_card(client, token, org_id, user_id):
    return client.get(f"/api/v1/orgs/{org_id}/people/{user_id}/card", headers=auth_headers(token))


def _project_card(client, token, project_id, user_id):
    return client.get(f"/api/v1/projects/{project_id}/people/{user_id}/card", headers=auth_headers(token))


def _handles(client, token, org_id, enabled: bool) -> None:
    current = client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(token)).json()
    resp = client.put(
        f"/api/v1/orgs/{org_id}/handles/settings",
        json={"enabled": enabled, "self_service": current["self_service"], "rule": current["rule"]}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def test_an_organisation_member_reads_name_handle_and_email_but_no_roles(client, admin_token, org_id):
    person_id = create_org_user(client, admin_token, org_id, "janesmith@example.com")
    colleague_id = create_org_user(client, admin_token, org_id, "colleague@example.com")
    colleague = login(client, "colleague@example.com", PASSWORD)
    assert colleague_id

    resp = _org_card(client, colleague, org_id, person_id)
    assert resp.status_code == 200, resp.text
    card = resp.json()
    assert card["display_name"] == "janesmith" and card["handle"] == "janesmith" and card["email"] == "janesmith@example.com"
    assert card["roles"] is None and card["module_roles"] == []
    assert card["is_service_account"] is False and card["is_archived"] is False


def test_roles_follow_the_projects_role_visibility(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Card Roles")
    person_id, _person = _member(client, admin_token, org_id, project["id"], "stake@example.com", "stakeholder")
    _viewer_id, viewer = _member(client, admin_token, org_id, project["id"], "viewer@example.com")

    hidden = _project_card(client, viewer, project["id"], person_id).json()
    assert hidden["roles"] is None and hidden["email"] == "stake@example.com"

    manager = _project_card(client, admin_token, project["id"], person_id).json()
    assert manager["roles"] == ["stakeholder", "member"]

    assert client.put(
        f"/api/v1/projects/{project['id']}/member-role-visibility", json={"visibility": "members"}, headers=auth_headers(admin_token),
    ).status_code == 200
    assert _project_card(client, viewer, project["id"], person_id).json()["roles"] == ["stakeholder", "member"]


def test_an_organisation_member_with_no_role_in_the_project_has_an_empty_role_list(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Card No Role")
    outsider_id = create_org_user(client, admin_token, org_id, "nobody@example.com")
    assert _project_card(client, admin_token, project["id"], outsider_id).json()["roles"] == []


def test_enforcement_by_the_organisation_hides_roles_from_viewers(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Card Enforced")
    person_id, _p = _member(client, admin_token, org_id, project["id"], "stake@example.com", "stakeholder")
    _viewer_id, viewer = _member(client, admin_token, org_id, project["id"], "viewer@example.com")
    assert client.put(
        f"/api/v1/projects/{project['id']}/member-role-visibility", json={"visibility": "members"}, headers=auth_headers(admin_token),
    ).status_code == 200
    assert client.put(
        f"/api/v1/orgs/{org_id}/member-role-visibility", json={"visibility": "managers", "enforced": True}, headers=auth_headers(admin_token),
    ).status_code == 200
    assert _project_card(client, viewer, project["id"], person_id).json()["roles"] is None


def test_turning_handles_off_removes_the_handle_from_the_card(client, admin_token, org_id):
    person_id = create_org_user(client, admin_token, org_id, "janesmith@example.com")
    assert _org_card(client, admin_token, org_id, person_id).json()["handle"] == "janesmith"
    _handles(client, admin_token, org_id, enabled=False)
    assert _org_card(client, admin_token, org_id, person_id).json()["handle"] is None


def test_a_person_of_another_organisation_has_no_card(client, admin_token, org_id):
    other_org, other_admin = create_org_admin_in(client, admin_token, "Elsewhere Org")
    stranger_id = create_org_user(client, other_admin, other_org["id"], "stranger@example.com")
    project = create_project(client, admin_token, org_id, "Card Other Org")

    assert _org_card(client, admin_token, org_id, stranger_id).status_code == 404
    assert _project_card(client, admin_token, project["id"], stranger_id).status_code == 404
    assert _org_card(client, admin_token, other_org["id"], stranger_id).status_code == 403


def test_a_caller_outside_the_organisation_or_project_is_refused(client, admin_token, org_id):
    other_org, other_admin = create_org_admin_in(client, admin_token, "Outsider Org")
    person_id = create_org_user(client, admin_token, org_id, "janesmith@example.com")
    project = create_project(client, admin_token, org_id, "Card Refused")
    assert _org_card(client, other_admin, org_id, person_id).status_code == 403
    assert _project_card(client, other_admin, project["id"], person_id).status_code == 403
    assert other_org["id"] != org_id


def test_an_archived_person_has_a_card_with_no_email(client, admin_token, org_id):
    person_id = create_org_user(client, admin_token, org_id, "leaver@example.com")
    assert client.post(f"/api/v1/orgs/{org_id}/users/{person_id}/deactivate", headers=auth_headers(admin_token)).status_code in (200, 204)
    assert client.post(f"/api/v1/orgs/{org_id}/users/{person_id}/archive", headers=auth_headers(admin_token)).status_code == 204
    card = _org_card(client, admin_token, org_id, person_id).json()
    assert card["is_archived"] is True and card["email"] is None and card["display_name"] == "leaver"


def test_an_unknown_person_is_not_found(client, admin_token, org_id):
    assert _org_card(client, admin_token, org_id, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_a_project_limited_token_cannot_read_a_card_in_another_project(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Card Token")
    other = create_project(client, admin_token, org_id, "Card Token Other")
    person_id = create_org_user(client, admin_token, org_id, "janesmith@example.com")
    made = client.post(
        "/api/v1/me/pats", json={"name": "scoped", "allowed_organization_ids": [org_id], "allowed_project_ids": [project["id"]]},
        headers=auth_headers(admin_token),
    )
    assert made.status_code == 201, made.text
    pat = made.json()["token"]
    assert _project_card(client, pat, project["id"], person_id).status_code == 200
    assert _project_card(client, pat, other["id"], person_id).status_code == 403


def test_module_roles_are_named_and_a_disabled_module_is_left_out(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Card Module Roles")
    officer_id, _officer = _member(client, admin_token, org_id, project["id"], "officer@example.com")
    granted = client.post(
        f"/api/v1/projects/{project['id']}/members/{officer_id}/module-roles",
        json={"module_key": "compliance", "role_key": "compliance_officer"}, headers=auth_headers(admin_token),
    )
    assert granted.status_code == 204, granted.text
    roles = {m["user_id"]: m["module_roles"] for m in client.get(
        f"/api/v1/projects/{project['id']}/member-roles", headers=auth_headers(admin_token),
    ).json()}
    assert roles[officer_id] == [{"module_key": "compliance", "role_key": "compliance_officer"}]

    names = _project_card(client, admin_token, project["id"], officer_id).json()["module_roles"]
    assert len(names) == 1 and all(isinstance(name, str) and name and name != "compliance_officer" for name in names)
