"""The access and module-state lookups behind every project page cost a fixed number of statements.

Module state is read whole (one statement for each tier, whatever the number of modules), and the people with access to a
project are resolved together (`services.rbac._direct_roles_by_kind`), so neither the number of modules nor the number of
members adds a statement. The bulk resolver must give each person exactly what the single-person one gives.
"""

from __future__ import annotations

import uuid
from collections import Counter

from sqlalchemy import event

from app.database import SessionLocal, engine
from app.services import rbac
from tests.conftest import auth_headers, create_org_user, create_project


class _Statements:
    """Collects the SQL statements executed while active."""

    def __enter__(self) -> list[str]:
        self.seen: list[str] = []
        event.listen(engine, "before_cursor_execute", self._add)
        return self.seen

    def _add(self, _conn, _cursor, statement, *_args, **_kwargs) -> None:
        self.seen.append(statement)

    def __exit__(self, *_exc) -> None:
        event.remove(engine, "before_cursor_execute", self._add)


def _statements_of(client, token, path) -> list[str]:
    """The statements one GET of `path` runs."""
    with _Statements() as seen:
        response = client.get(path, headers=auth_headers(token))
    assert response.status_code == 200, response.text
    return list(seen)


def _grant(client, token, project_id, user_id, role="member") -> None:
    """Gives a person a role on the project itself."""
    made = client.post(f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(token))
    assert made.status_code == 204, made.text


def test_effective_members_and_the_member_list_cost_the_same_for_any_number_of_members(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Scale Members")
    path = f"/api/v1/projects/{project['id']}/effective-members"

    def add(count: int) -> None:
        for _ in range(count):
            _grant(client, admin_token, project["id"], create_org_user(client, admin_token, org_id, f"{uuid.uuid4().hex}@example.com"))

    add(2)
    few = len(_statements_of(client, admin_token, path))
    add(8)
    assert len(_statements_of(client, admin_token, path)) == few


def test_the_module_state_tables_are_read_once_each(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Scale Modules")
    reads = Counter(
        table for statement in _statements_of(client, admin_token, f"/api/v1/projects/{project['id']}/enabled-modules")
        for table in (
            "organization_module_entitlements", "organization_modules", "server_module_defaults", "project_module_enablements",
        ) if f"FROM {table}" in statement.replace("\n", "")
    )
    assert reads and set(reads.values()) == {1}, reads


def test_the_bulk_resolver_gives_each_person_what_the_single_one_gives(client, admin_token, org_id):
    """People who reach a project through every direct source, beside one who reaches it through none."""
    h = auth_headers(admin_token)
    project = create_project(client, admin_token, org_id, "Bulk Roles")["id"]
    source = create_project(client, admin_token, org_id, "Bulk Roles Source")["id"]
    people = {name: create_org_user(client, admin_token, org_id, f"{name}-{uuid.uuid4().hex}@example.com")
              for name in ("direct", "grouped", "nested", "referenced", "org_role", "none")}

    def post(path: str, body: dict) -> dict:
        response = client.post(path, json=body, headers=h)
        assert response.status_code in (200, 201, 204), response.text
        return response.json() if response.content else {}

    _grant(client, admin_token, project, people["direct"], "project_manager")
    _grant(client, admin_token, source, people["referenced"])
    inner, outer, holder = (
        post(f"/api/v1/orgs/{org_id}/groups", {"name": f"{name} {uuid.uuid4().hex}"})["id"] for name in ("Inner", "Outer", "Holder")
    )
    post(f"/api/v1/orgs/{org_id}/groups/{inner}/members", {"user_id": people["nested"]})
    post(f"/api/v1/orgs/{org_id}/groups/{outer}/members", {"member_org_group_id": inner})
    post(f"/api/v1/orgs/{org_id}/groups/{holder}/members", {"user_id": people["org_role"]})
    post(f"/api/v1/projects/{project}/group-roles", {"org_group_id": holder, "role": "stakeholder"})
    group = post(f"/api/v1/projects/{project}/groups", {"name": "Reviewers"})["id"]
    for role in ("stakeholder", "member"):
        post(f"/api/v1/projects/{project}/groups/{group}/roles", {"role": role})
    for member in ({"user_id": people["grouped"]}, {"org_group_id": outer}, {"source_project_id": source}):
        post(f"/api/v1/projects/{project}/groups/{group}/members", member)

    users = [uuid.UUID(user_id) for user_id in people.values()]
    projects = [uuid.UUID(project), uuid.UUID(source)]
    with SessionLocal() as db:
        together = rbac._direct_roles_by_kind(db, users, projects)
        alone = {(u, p): rbac._direct_roles_by_kind(db, [u], [p])[(u, p)] for u in users for p in projects}
    assert together == alone
    reached = {name: {kind for kind, held in together[(uuid.UUID(user_id), projects[0])].items() if held} - {"direct_org_wide"}
               for name, user_id in people.items()}
    assert reached == {
        "direct": {"direct_role"}, "grouped": {"direct_group"}, "nested": {"direct_org_group"},
        "referenced": {"direct_project_ref"}, "org_role": {"direct_org_group_role"}, "none": set(),
    }
