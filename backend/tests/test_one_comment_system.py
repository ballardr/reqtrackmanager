"""Tests for the one shared comment system: no record type keeps comment tables of its own, every type's comment routes
include Delete and a reaction, and the migration set carries populated comments, their files and their reactions across,
in both directions, with ids, authors, times and edit stamps intact.

The migration tests run the real Alembic chain: they downgrade the shared test database to revision 0222 (the
last revision with the types' own comment tables), read the rows the downgrade wrote, upgrade back to head and
read the shared rows again. They always upgrade back, even on failure, so the schema other tests expect is restored.
"""
# module-ownership-ok: the comment store is a core mechanism for every record type; a Decision is the sample module record

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import text

from alembic import command
from app.database import Base, engine
from app.main import app
from app.modules.decisions.tests.test_decisions_api import (
    _add_plain_member,
    _base,
    _create_decision,
    _first_decision_type_id,
    _setup,
)
from tests.conftest import (
    auth_headers,
    build_alembic_config,
    create_component_and_category,
    create_project,
)

_SHARED_COMMENT_TABLES = {"record_comments", "record_comment_pins", "record_comment_files", "record_comment_reactions"}


def test_no_record_type_keeps_its_own_comment_table():
    """Every record type's comments live on the shared tables: no other table has comments in its name."""
    import app.modules.registry as registry

    registry.build_registry()
    found = {name for name in Base.metadata.tables if "comment" in name}
    assert found == _SHARED_COMMENT_TABLES


def test_every_comment_route_set_can_delete_and_react():
    """Wherever a record's comments can be added and edited, a comment can be deleted (author or manager) and reacted to."""
    methods: dict[str, set[str]] = {}
    reactions: dict[str, set[str]] = {}
    for route in app.routes:
        path = getattr(route, "path", "")
        if "/comments" not in path or "/files" in path or "/pin" in path:
            continue
        target = reactions if path.endswith("/reaction") else methods
        key = path.removesuffix("/reaction").replace("{comment_id}", "{}")
        target.setdefault(key, set()).update(getattr(route, "methods", set()))
    editable = {p for p, m in methods.items() if "PATCH" in m and p.endswith("/comments/{}")}
    assert len(editable) >= 21
    assert sorted(p for p in editable if "DELETE" not in methods[p]) == []
    assert sorted(p for p in editable if reactions.get(p, set()) != {"PUT", "DELETE"}) == []


@contextmanager
def _downgraded_to_0222():
    """Downgrades the test database to revision 0222 for the block and always upgrades it back to head."""
    command.downgrade(build_alembic_config(), "0222")
    try:
        yield
    finally:
        command.upgrade(build_alembic_config(), "head")


def test_comments_and_their_files_survive_the_migration_in_both_directions(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "One Comment System Migration Co")
    decision = _create_decision(
        client, org_admin_token, project["id"], _first_decision_type_id(client, org_admin_token, project["id"]),
    )
    _uid, member_token = _add_plain_member(client, org_admin_token, org["id"], project["id"], "one_comment_member@example.com")
    base = f"{_base(project['id'])}/{decision['id']}/comments"
    first = client.post(base, json={"body": "First, then edited"}, headers=auth_headers(member_token)).json()
    edited = client.patch(f"{base}/{first['id']}", json={"body": "Edited body"}, headers=auth_headers(member_token)).json()
    second = client.post(base, json={"body": "Second"}, headers=auth_headers(org_admin_token)).json()
    attached = client.post(
        f"{base}/{first['id']}/files", files={"file": ("evidence.txt", b"proof", "text/plain")}, headers=auth_headers(member_token),
    ).json()
    before = {
        c["id"]: (c["body"], c["author_id"], c["created_at"], c["edited_at"])
        for c in client.get(base, headers=auth_headers(org_admin_token)).json()
    }
    assert edited["edited_at"] is not None and set(before) == {first["id"], second["id"]}

    with _downgraded_to_0222():
        with engine.connect() as conn:
            rows = {
                str(r.id): (r.body, str(r.author_id), r.edited_at is not None)
                for r in conn.execute(
                    text("SELECT id, author_id, body, edited_at FROM decision_comments WHERE decision_id = :d"),
                    {"d": decision["id"]},
                )
            }
            files = [str(r.file_id) for r in conn.execute(text("SELECT file_id FROM decision_comment_files ORDER BY file_id"))]
            shared = conn.execute(
                text("SELECT count(*) FROM information_schema.tables WHERE table_name = 'record_comment_files'"),
            ).scalar()
        assert rows == {
            first["id"]: ("Edited body", before[first["id"]][1], True),
            second["id"]: ("Second", before[second["id"]][1], False),
        }
        assert attached["id"] in files and shared == 0

    after = {
        c["id"]: (c["body"], c["author_id"], c["created_at"], c["edited_at"])
        for c in client.get(base, headers=auth_headers(org_admin_token)).json()
    }
    assert after == before
    listed = client.get(base, headers=auth_headers(org_admin_token)).json()
    carried = next(c for c in listed if c["id"] == first["id"])
    assert [a["id"] for a in carried["attachments"]] == [attached["id"]]
    assert client.get(f"/api/v1/files/{attached['id']}", headers=auth_headers(member_token)).status_code == 200


def _requirement(client, token, project_id) -> dict:
    """A requirement in a new component and category of the project."""
    component_id, category_id = create_component_and_category(client, token, project_id)
    created = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": "Comment target", "component_id": component_id, "category_id": category_id},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    return created.json()


def test_requirement_comments_reactions_and_files_survive_the_migration_in_both_directions(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id)
    requirement = _requirement(client, admin_token, project["id"])
    base = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    headers = auth_headers(admin_token)
    first = client.post(base, json={"body": "First"}, headers=headers).json()
    client.patch(f"{base}/{first['id']}", json={"body": "First, edited"}, headers=headers)
    assert client.put(f"{base}/{first['id']}/reaction", headers=headers).status_code == 204
    attached = client.post(
        f"{base}/{first['id']}/files", files={"file": ("note.txt", b"proof", "text/plain")}, headers=headers,
    ).json()
    before = client.get(base, headers=headers).json()

    with _downgraded_to_0222():
        with engine.connect() as conn:
            rows = [
                (str(r.id), r.target_type, r.body, r.edited_at is not None)
                for r in conn.execute(
                    text("SELECT id, target_type, body, edited_at FROM review_comments WHERE target_id = :r ORDER BY id"),
                    {"r": requirement["id"]},
                )
            ]
            reactions = conn.execute(text("SELECT count(*) FROM comment_reactions")).scalar()
            files = [str(r.file_id) for r in conn.execute(text("SELECT file_id FROM comment_files ORDER BY file_id"))]
        assert rows == [(first["id"], "requirement", "First, edited", True)]
        assert reactions >= 1 and attached["id"] in files

    after = client.get(base, headers=headers).json()
    assert after == before
    assert after[0]["reaction_count"] == 1 and after[0]["reacted_by_me"] is True
    assert [a["id"] for a in after[0]["attachments"]] == [attached["id"]]


def test_a_module_record_comment_is_reacted_to_once_per_person_and_only_on_its_own_record(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "One Comment System Reactions Co")
    type_id = _first_decision_type_id(client, org_admin_token, project["id"])
    decision = _create_decision(client, org_admin_token, project["id"], type_id)
    other = _create_decision(client, org_admin_token, project["id"], type_id)
    _uid, member_token = _add_plain_member(client, org_admin_token, org["id"], project["id"], "one_comment_reactor@example.com")
    base = f"{_base(project['id'])}/{decision['id']}/comments"
    comment = client.post(base, json={"body": "Worth a like"}, headers=auth_headers(org_admin_token)).json()

    for token in (org_admin_token, member_token, member_token):
        assert client.put(f"{base}/{comment['id']}/reaction", headers=auth_headers(token)).status_code == 204
    seen_by_member = client.get(base, headers=auth_headers(member_token)).json()[0]
    seen_by_other = client.get(base, headers=auth_headers(org_admin_token)).json()[0]
    assert (seen_by_member["reaction_count"], seen_by_member["reacted_by_me"]) == (2, True)
    assert (seen_by_other["reaction_count"], seen_by_other["reacted_by_me"]) == (2, True)

    assert client.delete(f"{base}/{comment['id']}/reaction", headers=auth_headers(member_token)).status_code == 204
    assert client.get(base, headers=auth_headers(org_admin_token)).json()[0]["reaction_count"] == 1
    # A comment is never reachable through another record.
    elsewhere = f"{_base(project['id'])}/{other['id']}/comments/{comment['id']}/reaction"
    assert client.put(elsewhere, headers=auth_headers(member_token)).status_code == 404


def test_a_requirement_comment_is_deleted_by_its_author_or_a_project_manager(client, admin_token):
    org, project, manager_token = _setup(client, admin_token, "One Comment System Delete Co")
    requirement = _requirement(client, manager_token, project["id"])
    base = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    _uid, member_token = _add_plain_member(client, manager_token, org["id"], project["id"], "one_comment_author@example.com")
    mine = client.post(base, json={"body": "Mine"}, headers=auth_headers(member_token))
    assert mine.status_code == 201, mine.text
    mine = mine.json()
    others = client.post(base, json={"body": "Manager's"}, headers=auth_headers(manager_token)).json()

    as_manager = {c["id"]: c["can_delete"] for c in client.get(base, headers=auth_headers(manager_token)).json()}
    as_author = {c["id"]: c["can_delete"] for c in client.get(base, headers=auth_headers(member_token)).json()}
    assert as_manager == {mine["id"]: True, others["id"]: True}
    assert as_author == {mine["id"]: True, others["id"]: False}

    assert client.delete(f"{base}/{others['id']}", headers=auth_headers(member_token)).status_code == 403
    assert client.delete(f"{base}/{mine['id']}", headers=auth_headers(manager_token)).status_code == 204
    assert [c["id"] for c in client.get(base, headers=auth_headers(manager_token)).json()] == [others["id"]]
