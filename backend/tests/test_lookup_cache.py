"""
Module: tests.test_lookup_cache

The request lookup cache (`app.lookup_cache`): what a write request reuses, everything that makes it read again, its
memory limits, and the write paths that rely on it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import delete, event, select, text, update

from app import lookup_cache
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.enums import ProjectRole
from app.models.project import Project, ProjectGroup, ProjectGroupMember, UserProjectRole
from app.models.tag import Tag
from app.models.user import User
from app.services.audit import log_event
from app.services.rbac import get_effective_project_roles, lock_project_for_update
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, create_project_group
from tests.test_scaling_shapes import _enable_every_module


class _Count:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def __call__(self, _conn, _cursor, statement, *_args) -> None:
        if "generated_reports" not in statement:
            self.statements.append(" ".join(statement.split()))

    def reading(self, table: str) -> int:
        return sum(1 for s in self.statements if s.startswith("SELECT") and f"FROM {table}" in s)


@contextmanager
def _counting() -> Iterator[_Count]:
    count = _Count()
    event.listen(engine, "before_cursor_execute", count)
    try:
        yield count
    finally:
        event.remove(engine, "before_cursor_execute", count)


@pytest.fixture
def world(client, admin_token):
    """An organisation with a project, a second user with a role on it and a project group holding that user."""
    org, token = create_org_admin_in(client, admin_token, "Lookup Co")
    project = create_project(client, token, org["id"], "Lookup Project")
    user_id = create_org_user(client, token, org["id"], "lookup.member@example.com")
    group_id = create_project_group(client, token, project["id"], "Lookup Group", users=[user_id])
    resp = client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "stakeholder"}, headers=auth_headers(token),
    )
    assert resp.status_code < 300, resp.text
    return {
        "org": org, "token": token, "project_id": uuid.UUID(project["id"]), "user_id": uuid.UUID(user_id),
        "group_id": uuid.UUID(group_id),
    }


@pytest.fixture
def db() -> Iterator:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _name(db, project_id) -> str:
    return db.scalar(select(Project.name).where(Project.id == project_id))


def test_a_repeated_lookup_is_read_once(world, db):
    with lookup_cache.reuse_lookups() as cache, _counting() as count:
        assert _name(db, world["project_id"]) == _name(db, world["project_id"]) == "Lookup Project"
    assert count.reading("projects") == 1
    assert cache.hits == 1


def test_a_row_read_by_its_key_is_read_once_when_nothing_holds_it(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        for _ in range(3):
            assert db.get(Project, world["project_id"]).name == "Lookup Project"
    assert count.reading("projects") == 1


def test_a_column_named_like_a_table_does_not_stop_a_marked_table_being_reused():
    """Every marked table read as a whole row is recognised as reading that table and other marked tables only."""
    marked = lookup_cache._table_names()[0]
    unmarked = {
        mapper.class_.__name__: sorted(found)
        for mapper in Base.registry.mappers if issubclass(mapper.class_, lookup_cache.RequestCached)
        if (found := lookup_cache._classify(str(select(mapper.class_).compile(engine))).tables - marked)
    }
    assert unmarked == {}


def test_a_different_value_is_a_different_lookup(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        assert _name(db, world["project_id"]) == "Lookup Project"
        assert _name(db, uuid.uuid4()) is None
    assert count.reading("projects") == 2


def test_an_in_list_is_the_same_lookup_whatever_order_it_is_listed_in(world, db):
    ids = [world["project_id"], uuid.uuid4(), uuid.uuid4()]

    def read(wanted) -> list:
        return db.scalars(select(Project.id).where(Project.id.in_(wanted)).order_by(Project.id)).all()

    with lookup_cache.reuse_lookups() as cache, _counting() as count:
        assert read(ids) == read(list(reversed(ids))) == read(set(ids)) == [world["project_id"]]
        assert read(ids[:2]) == [world["project_id"]]
    assert count.reading("projects") == 2
    assert cache.hits == 2


def test_nothing_is_reused_outside_a_block(world, db):
    with _counting() as count:
        _name(db, world["project_id"])
        _name(db, world["project_id"])
    assert count.reading("projects") == 2


def test_a_record_table_is_never_reused(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        for _ in range(2):
            db.scalars(select(AuditEvent.id).order_by(AuditEvent.id)).all()
    assert count.reading("audit_events") == 2


def test_a_join_with_a_record_table_is_never_reused(world, db):
    query = select(Project.name).join(AuditEvent, AuditEvent.project_id == Project.id).order_by(AuditEvent.id)
    with lookup_cache.reuse_lookups(), _counting() as count:
        db.scalars(query).all()
        db.scalars(query).all()
    assert count.reading("projects") == 2


def test_an_update_of_a_read_table_makes_the_next_lookup_read_again(world, db):
    with lookup_cache.reuse_lookups():
        assert _name(db, world["project_id"]) == "Lookup Project"
        db.execute(update(Project).where(Project.id == world["project_id"]).values(name="Renamed"))
        assert _name(db, world["project_id"]) == "Renamed"


def test_an_orm_flush_makes_the_next_lookup_read_again(world, db):
    with lookup_cache.reuse_lookups():
        project = db.get(Project, world["project_id"])
        assert _name(db, world["project_id"]) == "Lookup Project"
        project.name = "Flushed"
        db.flush()
        assert _name(db, world["project_id"]) == "Flushed"


def test_a_write_to_another_table_keeps_the_lookup(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        _name(db, world["project_id"])
        log_event(db, entity_type="project", entity_id=world["project_id"], action="seen", actor_id=None)
        db.flush()
        _name(db, world["project_id"])
    assert count.reading("projects") == 1


def test_a_write_through_another_session_makes_the_next_lookup_read_again(world, db):
    with lookup_cache.reuse_lookups():
        assert _name(db, world["project_id"]) == "Lookup Project"
        with SessionLocal() as other:
            other.execute(update(Project).where(Project.id == world["project_id"]).values(name="Elsewhere"))
            other.commit()
        assert _name(db, world["project_id"]) == "Elsewhere"


def test_a_raw_statement_that_writes_makes_the_next_lookup_read_again(world, db):
    with lookup_cache.reuse_lookups():
        _name(db, world["project_id"])
        db.execute(text("UPDATE projects SET name = 'Raw' WHERE id = :id"), {"id": world["project_id"]})
        assert _name(db, world["project_id"]) == "Raw"


def test_a_delete_drops_what_its_cascade_reaches(world, db):
    members = select(ProjectGroupMember.id).where(ProjectGroupMember.project_group_id == world["group_id"]).order_by(ProjectGroupMember.id)
    with lookup_cache.reuse_lookups():
        assert db.scalars(members).all()
        db.execute(delete(ProjectGroup).where(ProjectGroup.id == world["group_id"]))
        assert db.scalars(members).all() == []


def test_a_delete_keeps_what_it_cannot_reach(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        _name(db, world["project_id"])
        db.execute(delete(AuditEvent).where(AuditEvent.id == uuid.uuid4()))
        _name(db, world["project_id"])
    assert count.reading("projects") == 1


def test_the_declared_cascades_are_those_of_the_database():
    """A delete invalidates by the models' cascading foreign keys, so those must be the database's."""
    kinds = {"c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT child.relname, parent.relname, c.confdeltype, c.confupdtype FROM pg_constraint c "
            "JOIN pg_class child ON child.oid = c.conrelid JOIN pg_class parent ON parent.oid = c.confrelid "
            "WHERE c.contype = 'f' ORDER BY child.relname, c.conname"
        )).all()
    database = {(parent, child) for child, parent, on_delete, _ in rows if on_delete in kinds}
    declared = {
        (key.column.table.name, table.name)
        for table in Base.metadata.tables.values()
        for key in table.foreign_keys
        if (key.ondelete or "").upper() in kinds.values()
    }
    assert database - declared == set(), "a foreign key cascades or clears in the database but not in its model"
    assert [row for row in rows if row[3] != "a"] == [], "an ON UPDATE action would change a table no statement names"


def test_the_database_has_no_trigger_that_writes_unseen():
    with engine.connect() as conn:
        triggers = conn.execute(text(
            "SELECT tgname, c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid WHERE NOT tgisinternal ORDER BY tgname"
        )).all()
    assert all(table == "audit_events" for _, table in triggers), triggers


@pytest.mark.parametrize("lock", ["project", "row", "advisory"])
def test_a_lock_makes_the_next_lookup_read_again(world, db, lock):
    with lookup_cache.reuse_lookups(), _counting() as count:
        _name(db, world["project_id"])
        if lock == "project":
            lock_project_for_update(db, world["project_id"])
        elif lock == "row":
            db.scalar(select(Tag).where(Tag.id == uuid.uuid4()).with_for_update())
        else:
            db.execute(text("SELECT pg_advisory_xact_lock(1)"))
        _name(db, world["project_id"])
    assert sum(1 for s in count.statements if s.startswith("SELECT projects.name")) == 2


def test_a_counter_lock_keeps_the_lookups(world, db):
    with lookup_cache.reuse_lookups(), _counting() as count:
        _name(db, world["project_id"])
        lock_project_for_update(db, world["project_id"], for_counter=True)
        _name(db, world["project_id"])
    assert sum(1 for s in count.statements if s.startswith("SELECT projects.name")) == 1


@pytest.mark.parametrize("end", ["commit", "rollback"])
def test_the_end_of_a_transaction_drops_everything(world, db, end):
    with lookup_cache.reuse_lookups(), _counting() as count:
        _name(db, world["project_id"])
        getattr(db, end)()
        _name(db, world["project_id"])
    assert count.reading("projects") == 2


def test_a_savepoint_rollback_drops_everything(world, db):
    with lookup_cache.reuse_lookups():
        _name(db, world["project_id"])
        savepoint = db.begin_nested()
        db.execute(update(Project).where(Project.id == world["project_id"]).values(name="Undone"))
        assert _name(db, world["project_id"]) == "Undone"
        savepoint.rollback()
        assert _name(db, world["project_id"]) == "Lookup Project"


def test_a_mutable_value_is_never_kept(world, db):
    query = select(Project.terminology).where(Project.id == world["project_id"])
    db.execute(update(Project).where(Project.id == world["project_id"]).values(terminology={"requirement": "Need"}))
    db.commit()
    with lookup_cache.reuse_lookups(), _counting() as count:
        db.scalar(query)["requirement"] = "changed by the caller"
        assert db.scalar(query) == {"requirement": "Need"}
    assert count.reading("projects") == 2


def test_a_revoked_role_is_seen_by_the_same_request(world, db):
    """The authorisation answer follows the request's own change of a membership table."""
    with lookup_cache.reuse_lookups():
        assert ProjectRole.STAKEHOLDER in get_effective_project_roles(db, world["user_id"], world["project_id"])
        db.execute(delete(UserProjectRole).where(UserProjectRole.user_id == world["user_id"]))
        assert ProjectRole.STAKEHOLDER not in get_effective_project_roles(db, world["user_id"], world["project_id"])


def test_a_granted_role_is_seen_by_the_same_request(world, db):
    with lookup_cache.reuse_lookups():
        assert ProjectRole.PROJECT_MANAGER not in get_effective_project_roles(db, world["user_id"], world["project_id"])
        db.add(UserProjectRole(user_id=world["user_id"], project_id=world["project_id"], role=ProjectRole.PROJECT_MANAGER))
        db.flush()
        assert ProjectRole.PROJECT_MANAGER in get_effective_project_roles(db, world["user_id"], world["project_id"])


def _answer(db, world, calls):
    def compute():
        calls.append(1)
        return _name(db, world["project_id"])

    return lookup_cache.memoized(db, ("test", world["project_id"]), compute)


def test_a_function_answer_is_reused_until_a_lookup_table_changes(world, db):
    calls: list[int] = []
    with lookup_cache.reuse_lookups():
        _answer(db, world, calls)
        log_event(db, entity_type="project", entity_id=world["project_id"], action="seen", actor_id=None)
        db.flush()
        _answer(db, world, calls)
        assert len(calls) == 1
        db.execute(update(Tag).where(Tag.id == uuid.uuid4()).values(name="x"))
        _answer(db, world, calls)
    assert len(calls) == 2


def test_a_function_answer_is_not_used_while_a_lookup_object_has_an_unsaved_change(world, db):
    calls: list[int] = []
    with lookup_cache.reuse_lookups():
        project = db.get(Project, world["project_id"])
        _answer(db, world, calls)
        project.name = "Not yet written"
        _answer(db, world, calls)
        _answer(db, world, calls)
    assert len(calls) == 3


def test_a_function_that_reads_a_record_table_is_not_kept(world, db):
    calls: list[int] = []

    def compute():
        calls.append(1)
        return db.scalar(select(User.id).where(User.id == world["user_id"]))

    with lookup_cache.reuse_lookups():
        lookup_cache.memoized(db, ("user",), compute)
        lookup_cache.memoized(db, ("user",), compute)
    assert len(calls) == 2


@pytest.fixture
def limits(monkeypatch):
    def set_limits(entries: int, rows: int) -> None:
        monkeypatch.setattr(get_settings(), "lookup_cache_max_entries", entries)
        monkeypatch.setattr(get_settings(), "lookup_cache_max_rows", rows)

    return set_limits


def _tags(db, world, count: int) -> None:
    organization_id = uuid.UUID(world["org"]["id"])
    db.add_all([
        Tag(organization_id=organization_id, project_id=world["project_id"], name=f"t{n}", name_key=f"t{n}")
        for n in range(count)
    ])
    db.commit()


def test_the_least_recently_used_result_is_dropped_at_the_entry_limit(world, db, limits):
    limits(2, 100)
    _tags(db, world, 3)
    one = [select(Tag.id).where(Tag.name_key == f"t{n}") for n in range(3)]
    with lookup_cache.reuse_lookups() as cache, _counting() as count:
        db.scalar(one[0])
        db.scalar(one[1])
        db.scalar(one[0])
        db.scalar(one[2])
        assert len(cache.entries) == 2
        db.scalar(one[0])
        db.scalar(one[1])
    assert count.reading("tags") == 4


def test_the_rows_kept_never_exceed_the_row_limit(world, db, limits):
    limits(100, 20)
    _tags(db, world, 40)
    with lookup_cache.reuse_lookups() as cache:
        for start in range(0, 40, 4):
            db.scalars(select(Tag.id).where(Tag.name_key.in_([f"t{n}" for n in range(start, start + 4)])).order_by(Tag.id)).all()
            assert cache.rows <= 20
        assert cache.rows == 20


def test_a_large_result_is_never_kept(world, db, limits):
    limits(100, 20)
    _tags(db, world, 5)
    with lookup_cache.reuse_lookups() as cache:
        assert len(db.scalars(select(Tag.id).order_by(Tag.id)).all()) == 5
        assert cache.rows == 0


def test_zero_entries_switches_reuse_off(world, db, limits):
    limits(0, 500)
    calls: list[int] = []
    with lookup_cache.reuse_lookups(), _counting() as count:
        _answer(db, world, calls)
        _answer(db, world, calls)
    assert len(calls) == 2
    assert count.reading("projects") == 2


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_every_http_request_reuses_lookups(method):
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    def endpoint(_request):
        return JSONResponse(lookup_cache.active_cache() is not None)

    app = Starlette(routes=[Route("/", endpoint, methods=[method])])
    app.add_middleware(lookup_cache.LookupReuseMiddleware)
    assert TestClient(app).request(method, "/").json() is True


def test_the_decision_write_steps_reuse_their_lookups(client, admin_token, limits):
    """Submit for review and approve with reuse run at least a quarter fewer statements than without it, and store the same
    audit events."""
    org, token = create_org_admin_in(client, admin_token, "Decision Reuse Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Decision Reuse")["id"]
    headers = auth_headers(token)
    base = f"/api/v1/projects/{project_id}/modules/decisions"
    type_id = client.get(f"{base}/decision-types", headers=headers).json()[0]["id"]

    def walk(entries: int) -> tuple[dict[str, int], list[str]]:
        limits(entries, 500)
        created = client.post(
            base, json={"title": "D", "decision_statement": "We will.", "decision_type_id": type_id}, headers=headers,
        ).json()
        counts = {}
        for step, body in (("submit-for-review", None), ("approve", {"comment": "ok"})):
            with _counting() as count:
                resp = client.post(f"{base}/{created['id']}/{step}", json=body, headers=headers)
            assert resp.status_code == 200, resp.text
            counts[step] = len(count.statements)
        with SessionLocal() as session:
            actions = session.scalars(
                select(AuditEvent.action).where(AuditEvent.entity_id == created["id"]).order_by(AuditEvent.created_at, AuditEvent.id)
            ).all()
        return counts, list(actions)

    walk(128)  # warms the process-wide caches
    without, audit_without = walk(0)
    with_reuse, audit_with = walk(128)
    assert audit_with == audit_without
    for step, count in with_reuse.items():
        assert count <= 0.75 * without[step], f"{step}: {count} statements with reuse, {without[step]} without"
