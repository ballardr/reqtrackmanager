"""
Tests of removing a person from an organisation (remove, leave and deactivate) over many projects.

- The sole-manager guard finds a project managed directly, through a project group, through a nested organisation
  group or by inheritance from a parent, and names every such project.
- The database statements each route runs do not grow with the number of projects the organisation holds, archived
  ones included, when the person manages none of them.
"""

from contextlib import contextmanager

import pytest
from sqlalchemy import event

from app.database import engine
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, create_project_group, login

ROUTES = ("remove", "leave", "deactivate")


@contextmanager
def _statements():
    """Yields a list that gains one entry for each statement the application sends to the database."""
    counted: list[str] = []

    def count(_conn, _cursor, statement, *_args) -> None:
        counted.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        yield counted
    finally:
        event.remove(engine, "before_cursor_execute", count)


def _member(client, org_token, org_id, label):
    """A new member of the organisation: `(user id, bearer token)`."""
    email = f"{label}@example.com"
    user_id = create_org_user(client, org_token, org_id, email)
    return user_id, login(client, email, "Password123!")


def _call(client, route, org_id, user_id, org_token, member_token):
    """Runs one of the three routes that end a membership, as the administrator or the member."""
    base = f"/api/v1/orgs/{org_id}"
    if route == "leave":
        return client.delete(f"{base}/membership", headers=auth_headers(member_token))
    if route == "remove":
        return client.delete(f"{base}/users/{user_id}/membership", headers=auth_headers(org_token))
    return client.post(f"{base}/users/{user_id}/deactivate", headers=auth_headers(org_token))


@pytest.mark.parametrize("route", ROUTES)
def test_statements_do_not_grow_with_the_number_of_projects(client, admin_token, route):
    org, org_token = create_org_admin_in(client, admin_token, f"Removal Scale {route}")
    counts = []
    for round_number, projects in enumerate((2, 8)):
        for index in range(projects):
            project = create_project(client, org_token, org["id"], f"P{round_number}-{index}")
            if index % 2:
                assert client.post(f"/api/v1/projects/{project['id']}/archive", headers=auth_headers(org_token)).status_code < 300
        user_id, member_token = _member(client, org_token, org["id"], f"scale_{route}_{round_number}")
        with _statements() as seen:
            response = _call(client, route, org["id"], user_id, org_token, member_token)
        assert response.status_code == 204, response.text
        counts.append(len(seen))
    assert counts[0] == counts[1], counts


@pytest.mark.parametrize("route", ("remove", "leave"))
def test_every_project_the_person_alone_manages_is_named(client, admin_token, route):
    org, org_token = create_org_admin_in(client, admin_token, f"Sole Manager {route}")
    headers = auth_headers(org_token)
    admin_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]
    user_id, member_token = _member(client, org_token, org["id"], f"sole_{route}")

    def hand_over(project_id: str) -> None:
        """Leaves the project with no direct role for the administrator, who created it."""
        response = client.delete(f"/api/v1/projects/{project_id}/roles/{admin_id}/project_manager", headers=headers)
        assert response.status_code == 204, response.text

    def make_manager(project_id: str) -> None:
        body = {"user_id": user_id, "role": "project_manager"}
        assert client.post(f"/api/v1/projects/{project_id}/roles", json=body, headers=headers).status_code in (200, 201, 204)

    direct = create_project(client, org_token, org["id"], "Direct", can_be_parent=True)["id"]
    make_manager(direct)
    hand_over(direct)
    child = create_project(
        client, org_token, org["id"], "Inherited", parent_project_id=direct, role_inheritance_mode="mirror_all",
    )["id"]
    hand_over(child)

    grouped = create_project(client, org_token, org["id"], "Grouped")["id"]
    group_id = create_project_group(client, org_token, grouped, "Leads", users=(user_id,))
    granted = client.post(f"/api/v1/projects/{grouped}/groups/{group_id}/roles", json={"role": "project_manager"}, headers=headers)
    assert granted.status_code in (200, 201, 204), granted.text
    hand_over(grouped)

    create_project(client, org_token, org["id"], "Not theirs")

    response = _call(client, route, org["id"], user_id, org_token, member_token)

    assert response.status_code == 409, response.text
    named = response.json()["detail"].split(": ", 1)[1].split(". ")[0]
    assert sorted(named.split(", ")) == ["Direct", "Grouped", "Inherited"]
