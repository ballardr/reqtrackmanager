"""The people lookups behind the MCP tools `get_current_user`, `find_assignees` and `list_project_members`: the caller's
identity, the users and groups a record accepts (matched by name, handle or email, never returning an email address),
project roles only where role visibility allows, the member and group directory, and refusals for another organisation
or a token limited to other projects."""

# module-ownership-ok: people lookups are a core mechanism; a Decision is the sample record that accepts users and groups

from __future__ import annotations

from app.modules.decisions.tests.test_decisions_api import _base, _first_decision_type_id, _setup
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    login,
)

PASSWORD = "Password123!"


def _member(client, admin, org_id, project_id, email, role="member") -> tuple[str, str]:
    user_id = create_org_user(client, admin, org_id, email)
    resp = client.post(f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(admin))
    assert resp.status_code == 204, resp.text
    return user_id, login(client, email, PASSWORD)


def _assignees(client, token, project_id, **params):
    resp = client.get(f"/api/v1/projects/{project_id}/people/assignees", params=params, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_the_caller_reads_their_own_identifier_name_and_handle(client, admin_token, org_id):
    user_id = create_org_user(client, admin_token, org_id, "janesmith@example.com")
    token = login(client, "janesmith@example.com", PASSWORD)
    resp = client.get(f"/api/v1/orgs/{org_id}/people/me", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"user_id": user_id, "display_name": "janesmith", "handle": "janesmith", "organization_id": org_id}


def test_a_person_outside_the_organisation_cannot_ask_who_they_are_there(client, admin_token, org_id):
    _org, other_admin = create_org_admin_in(client, admin_token, "Elsewhere Org")
    assert client.get(f"/api/v1/orgs/{org_id}/people/me", headers=auth_headers(other_admin)).status_code == 403


def test_assignees_are_found_by_name_handle_and_email_and_carry_no_email(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Assignees")
    jane_id, viewer = _member(client, admin_token, org_id, project["id"], "janesmith@example.com")
    create_org_user(client, admin_token, org_id, "bobjones@example.com")

    by_name = _assignees(client, viewer, project["id"], q="bob")
    assert [(r["type"], r["display_name"]) for r in by_name] == [("user", "bobjones")]
    assert [r["id"] for r in _assignees(client, viewer, project["id"], q="@janes")] == [jane_id]
    assert [r["display_name"] for r in _assignees(client, viewer, project["id"], q="bobjones@example")] == ["bobjones"]
    assert all("email" not in row for row in _assignees(client, viewer, project["id"]))
    assert "example.com" not in str(_assignees(client, viewer, project["id"], q="bob"))


def test_the_search_treats_wildcards_literally(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Wildcards")
    create_org_user(client, admin_token, org_id, "janesmith@example.com")
    assert _assignees(client, admin_token, project["id"], q="%") == []
    assert _assignees(client, admin_token, project["id"], q="_") == []


def test_groups_are_listed_after_users_and_a_project_group_belongs_to_its_project(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Groups")
    other = create_project(client, admin_token, org_id, "Other Groups")
    org_group = create_org_group(client, admin_token, org_id, "Platform Team")
    project_group = create_project_group(client, admin_token, project["id"], "Reviewers")
    create_project_group(client, admin_token, other["id"], "Elsewhere Reviewers")

    rows = _assignees(client, admin_token, project["id"], q="e")
    kinds = [r["type"] for r in rows]
    assert kinds == sorted(kinds, key=["user", "org_group", "project_group"].index)
    groups = {(r["type"], r["id"]) for r in rows if r["type"] != "user"}
    assert ("org_group", org_group) in groups and ("project_group", project_group) in groups
    assert not any(r["display_name"] == "Elsewhere Reviewers" for r in rows)


def test_an_archived_person_is_not_offered(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Archived")
    person_id = create_org_user(client, admin_token, org_id, "leaver@example.com")
    assert client.post(f"/api/v1/orgs/{org_id}/users/{person_id}/deactivate", headers=auth_headers(admin_token)).status_code in (200, 204)
    assert client.post(f"/api/v1/orgs/{org_id}/users/{person_id}/archive", headers=auth_headers(admin_token)).status_code == 204
    assert _assignees(client, admin_token, project["id"], q="leaver") == []


def test_every_result_is_accepted_as_an_owner(client, admin_token):
    """`find_assignees` offers what the record's own validation accepts."""
    org, project, org_admin = _setup(client, admin_token, "Accepted Org")
    create_org_user(client, org_admin, org["id"], "janesmith@example.com")
    create_org_group(client, org_admin, org["id"], "Platform Team")
    create_project_group(client, org_admin, project["id"], "Reviewers")
    type_id = _first_decision_type_id(client, org_admin, project["id"])
    rows = _assignees(client, org_admin, project["id"])
    assert {r["type"] for r in rows} == {"user", "org_group", "project_group"}
    for row in rows:
        created = client.post(
            _base(project["id"]),
            json={
                "title": f"For {row['display_name']}", "decision_statement": "Statement", "decision_type_id": type_id,
                "owner": {"type": row["type"], "id": row["id"]},
            },
            headers=auth_headers(org_admin),
        )
        assert created.status_code == 201, (row, created.text)


def test_project_roles_follow_the_role_visibility_setting(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Role Visibility")
    stake_id, _stake = _member(client, admin_token, org_id, project["id"], "stake@example.com", "stakeholder")
    _viewer_id, viewer = _member(client, admin_token, org_id, project["id"], "viewer@example.com")
    outsider_id = create_org_user(client, admin_token, org_id, "nobody@example.com")

    hidden = {r["id"]: r for r in _assignees(client, viewer, project["id"])}
    assert hidden[stake_id]["project_roles"] is None and hidden[stake_id]["has_access"] is None

    shown = {r["id"]: r for r in _assignees(client, admin_token, project["id"])}
    assert shown[stake_id]["project_roles"] == ["stakeholder", "member"] and shown[stake_id]["has_access"] is True
    assert shown[outsider_id]["project_roles"] == [] and shown[outsider_id]["has_access"] is False

    assert client.put(
        f"/api/v1/projects/{project['id']}/member-role-visibility", json={"visibility": "members"}, headers=auth_headers(admin_token),
    ).status_code == 200
    assert {r["id"]: r for r in _assignees(client, viewer, project["id"])}[stake_id]["project_roles"] == ["stakeholder", "member"]


def test_the_limit_applies_to_each_kind_and_is_bounded(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Limit")
    for number in range(3):
        create_org_user(client, admin_token, org_id, f"person{number}@example.com")
    assert len(_assignees(client, admin_token, project["id"], q="person", limit=2)) == 2
    too_many = client.get(f"/api/v1/projects/{project['id']}/people/assignees", params={"limit": 101}, headers=auth_headers(admin_token))
    assert too_many.status_code == 422


def test_the_directory_lists_members_with_roles_and_groups_with_members(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Directory")
    stake_id, _stake = _member(client, admin_token, org_id, project["id"], "stake@example.com", "stakeholder")
    org_group = create_org_group(client, admin_token, org_id, "Platform Team")
    group_id = create_project_group(client, admin_token, project["id"], "Reviewers", users=[stake_id])
    assert client.post(
        f"/api/v1/projects/{project['id']}/groups/{group_id}/members", json={"org_group_id": org_group}, headers=auth_headers(admin_token),
    ).status_code == 204

    resp = client.get(f"/api/v1/projects/{project['id']}/people", params={"q": "stake"}, headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["members_withheld"] is False and body["total_members"] == 1
    assert [(m["user_id"], m["roles"]) for m in body["members"]] == [(stake_id, ["stakeholder", "member"])]
    [group] = body["groups"]
    assert group["name"] == "Reviewers" and [m["user_id"] for m in group["members"]] == [stake_id]
    assert group["organization_groups"] == [{"id": org_group, "name": "Platform Team"}]
    assert "example.com" not in resp.text


def test_the_member_list_is_withheld_but_groups_stay_visible_to_a_viewer(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Withheld")
    create_project_group(client, admin_token, project["id"], "Reviewers")
    _viewer_id, viewer = _member(client, admin_token, org_id, project["id"], "viewer@example.com")
    body = client.get(f"/api/v1/projects/{project['id']}/people", headers=auth_headers(viewer)).json()
    assert body["members"] is None and body["members_withheld"] is True and body["total_members"] is None
    assert [g["name"] for g in body["groups"]] == ["Reviewers"]


def test_the_directory_pages_members(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Paging")
    for number in range(3):
        _member(client, admin_token, org_id, project["id"], f"person{number}@example.com")
    first = client.get(f"/api/v1/projects/{project['id']}/people", params={"limit": 2}, headers=auth_headers(admin_token)).json()
    rest = client.get(f"/api/v1/projects/{project['id']}/people", params={"limit": 2, "offset": 2}, headers=auth_headers(admin_token)).json()
    assert len(first["members"]) == 2 and first["total_members"] == rest["total_members"] >= 4
    assert not {m["user_id"] for m in first["members"]} & {m["user_id"] for m in rest["members"]}


def test_a_caller_outside_the_project_and_a_limited_token_are_refused(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Refused")
    other = create_project(client, admin_token, org_id, "Refused Other")
    _org, other_admin = create_org_admin_in(client, admin_token, "Outsider Org")
    for path in ("people", "people/assignees"):
        assert client.get(f"/api/v1/projects/{project['id']}/{path}", headers=auth_headers(other_admin)).status_code == 403
    made = client.post(
        "/api/v1/me/pats", json={"name": "scoped", "allowed_organization_ids": [org_id], "allowed_project_ids": [project["id"]]},
        headers=auth_headers(admin_token),
    )
    assert made.status_code == 201, made.text
    pat = made.json()["token"]
    assert client.get(f"/api/v1/projects/{project['id']}/people/assignees", headers=auth_headers(pat)).status_code == 200
    assert client.get(f"/api/v1/projects/{other['id']}/people/assignees", headers=auth_headers(pat)).status_code == 403
    assert client.get(f"/api/v1/projects/{other['id']}/people", headers=auth_headers(pat)).status_code == 403
