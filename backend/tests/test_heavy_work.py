"""Tests for the limit on each organisation's heavy work (`services.heavy_work`): the value that applies, that it is read when
work starts, counting across processes, a place given back after a crash, isolation between organisations, background jobs
that wait, who may read and change it, and that every heavy route takes a place. Each test builds its own organisations.
"""

from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import delete, event, func, select

from app.config import get_settings
from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.enums import ServerRole
from app.models.heavy_work import HeavyOperation, HeavyWorkRefusal
from app.models.organization import Organization, ServerSettings
from app.models.server_role import UserServerRole
from app.models.user import User
from app.services import heavy_work, module_defaults, report_run_jobs
from tests.conftest import auth_headers, create_org_user, login
from tests.link_world import World


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Limited Org")


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    """A request at the limit is answered at once, unless a test sets a wait."""
    monkeypatch.setattr(get_settings(), "heavy_work_wait_seconds", 0)


def org_id(world: World) -> uuid.UUID:
    return uuid.UUID(world.org["id"])


def server_admin(world: World) -> dict[str, str]:
    """The platform operator's headers (the bootstrapped administrator)."""
    return auth_headers(login(world.client, "admin@example.com", "ChangeMe123!"))


def set_limit(world: World, value: int | None, *, unlimited: bool = False):
    answer = world.client.put(
        f"/api/v1/orgs/{world.org['id']}/work-limit", headers=server_admin(world),
        json={"work_limit": value, "work_limit_unlimited": unlimited},
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


def occupy(db, organization_id: uuid.UUID, count: int = 1, *, age: timedelta = timedelta()) -> None:
    """Places held by some other process, last renewed `age` ago."""
    for _ in range(count):
        db.add(HeavyOperation(id=uuid.uuid4(), organization_id=organization_id, kind="report", heartbeat_at=datetime.now(UTC) - age))
    db.commit()


def export(world: World, project: dict):
    return world.client.get(f"/api/v1/projects/{project['id']}/records/requirement/export", headers=auth_headers(world.token))


@pytest.mark.parametrize(("own", "unlimited", "default", "expected"), [
    (None, False, None, (None, None)), (None, False, 2, (2, "server")), (5, False, 2, (5, "organization")),
    (None, True, 2, (None, "organization")), (None, True, None, (None, "organization")),
])
def test_the_limit_that_applies(own, unlimited, default, expected):
    limit = heavy_work.resolve_limit(own, unlimited, default)
    assert (limit.value, limit.source) == expected


def test_a_request_at_the_limit_is_refused_and_a_change_applies_to_the_next_one(world, db):
    project = world.project("Busy")
    set_limit(world, 1)
    assert export(world, project).status_code == 200
    occupy(db, org_id(world))
    refused = export(world, project)
    assert refused.status_code == 429 and refused.headers["retry-after"] == "10"
    assert "already running 1 large operation" in refused.json()["detail"]
    shown = world.client.get(f"/api/v1/orgs/{world.org['id']}/work-limit", headers=auth_headers(world.token)).json()
    assert (shown["running"], shown["refused_last_day"], shown["effective_limit"]) == (1, 1, 1)
    set_limit(world, 2)
    assert export(world, project).status_code == 200
    set_limit(world, None, unlimited=True)
    occupy(db, org_id(world), 5)
    assert export(world, project).status_code == 200


def test_the_server_default_applies_and_another_organisation_is_not_affected(world, db, client, admin_token):
    other = World(client, admin_token, "Other Org")
    mine, theirs = world.project("Mine"), other.project("Theirs")
    set_default = client.put("/api/v1/system/default-work-limit", headers=server_admin(world), json={"default_work_limit": 1})
    assert set_default.status_code == 200
    occupy(db, org_id(world))
    assert export(world, mine).status_code == 429
    assert export(other, theirs).status_code == 200
    ordinary = client.get(f"/api/v1/projects/{mine['id']}/requirements", headers=auth_headers(world.token))
    assert ordinary.status_code == 200, "opening and listing records is never counted"


def test_the_place_is_given_back_when_the_request_ends_also_after_a_failure(world, db):
    project = world.project("Returned")
    set_limit(world, 1)
    for _ in range(3):
        assert export(world, project).status_code == 200
    bad = world.client.post(
        "/api/v1/projects/import", headers=auth_headers(world.token),
        data={"organization_id": world.org["id"], "name": "Bad"}, files={"file": ("p.zip", b"not a zip", "application/zip")},
    )
    assert bad.status_code in (400, 422), bad.text
    assert db.scalar(select(func.count()).select_from(HeavyOperation)) == 0


def test_a_waiting_request_takes_the_place_that_is_freed(world, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "heavy_work_wait_seconds", 10)
    project = world.project("Waiting")
    set_limit(world, 1)
    occupy(db, org_id(world))

    def free() -> None:
        time.sleep(0.5)
        with SessionLocal() as other:
            other.execute(delete(HeavyOperation))
            other.commit()

    thread = threading.Thread(target=free)
    thread.start()
    answer = export(world, project)
    thread.join()
    assert answer.status_code == 200
    assert db.scalar(select(func.count()).select_from(HeavyWorkRefusal)) == 0


def test_only_a_few_requests_wait(world, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "heavy_work_wait_seconds", 30)
    monkeypatch.setattr(heavy_work, "_waiting", threading.BoundedSemaphore(1))
    heavy_work._waiting.acquire()
    project = world.project("Queue full")
    set_limit(world, 1)
    occupy(db, org_id(world))
    begun = time.monotonic()
    assert export(world, project).status_code == 429
    assert time.monotonic() - begun < 5


def test_a_place_held_by_a_killed_process_counts_and_then_lapses(world, db):
    """Counting across two processes, and a crash: the place is a row another process wrote and no longer renews."""
    code = (
        "import uuid, time; from app.services import heavy_work\n"
        f"print(heavy_work._take(uuid.UUID('{org_id(world)}'), 'export'), flush=True)\ntime.sleep(60)"
    )
    project = world.project("Crash")
    set_limit(world, 1)
    process = subprocess.Popen([sys.executable, "-c", code], env=os.environ.copy(), stdout=subprocess.PIPE)
    try:
        assert process.stdout is not None
        place = uuid.UUID(process.stdout.readline().decode().strip())
    finally:
        process.kill()
        process.wait()
    assert export(world, project).status_code == 429
    row = db.get(HeavyOperation, place)
    row.heartbeat_at = datetime.now(UTC) - heavy_work.LAPSE - timedelta(seconds=1)
    db.commit()
    assert export(world, project).status_code == 200


def test_places_are_renewed_while_the_work_runs(world, db, monkeypatch):
    monkeypatch.setattr(heavy_work, "RENEW_SECONDS", 0.05)
    place = heavy_work._take(org_id(world), "export")
    assert place is not None
    heavy_work._wake.set()
    try:
        first = db.scalar(select(HeavyOperation.heartbeat_at).where(HeavyOperation.id == place))
        until = time.monotonic() + 10
        while time.monotonic() < until:
            db.rollback()
            if db.scalar(select(HeavyOperation.heartbeat_at).where(HeavyOperation.id == place)) > first:
                break
            time.sleep(0.05)
        else:
            pytest.fail("the place was not renewed")
    finally:
        heavy_work._give_back([place], now=True)


def test_work_goes_ahead_when_places_cannot_be_counted(world, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def down(*_args):
        raise OperationalError("select", {}, Exception("down"))

    monkeypatch.setattr(heavy_work, "_take", down)
    assert export(world, world.project("Fail open")).status_code == 200


def test_background_jobs_wait_for_a_place_and_are_never_refused(world, db, client, admin_token, monkeypatch):
    monkeypatch.setattr(get_settings(), "export_background_rows", 0)
    other = World(client, admin_token, "Free Org")
    set_limit(world, 1)
    held = client.post(f"/api/v1/projects/{world.project('Held')['id']}/exports", headers=auth_headers(world.token)).json()["run"]["id"]
    occupy(db, org_id(world))
    assert not report_run_jobs.can_start(db)
    assert not report_run_jobs.run_next()
    free = client.post(f"/api/v1/projects/{other.project('Free')['id']}/exports", headers=auth_headers(other.token)).json()["run"]["id"]
    assert report_run_jobs.run_next(), "another organisation's later job is not held up"
    status_of = {
        run["id"]: run["status"] for run in client.get("/api/v1/report-runs", headers=auth_headers(world.token)).json()
    }
    assert status_of[held] == "queued" and free not in {k for k, v in status_of.items() if v == "queued"}
    db.execute(delete(HeavyOperation))
    db.commit()
    assert report_run_jobs.run_next()


def test_a_running_background_job_takes_a_place(world, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "export_background_rows", 0)
    project = world.project("Both")
    set_limit(world, 1)
    world.client.post(f"/api/v1/projects/{project['id']}/exports", headers=auth_headers(world.token))
    assert report_run_jobs._claim(db) is not None
    assert export(world, project).status_code == 429


def test_who_may_read_and_change_the_limit(world, db, client):
    path = f"/api/v1/orgs/{world.org['id']}/work-limit"
    body = {"work_limit": 3, "work_limit_unlimited": False}
    admin = client.get(path, headers=auth_headers(world.token))
    assert admin.status_code == 200 and admin.json()["can_edit"] is False
    assert client.put(path, headers=auth_headers(world.token), json=body).status_code == 403

    create_org_user(client, world.token, world.org["id"], "member-limit@example.com")
    member = auth_headers(login(client, "member-limit@example.com", "Password123!"))
    assert client.get(path, headers=member).status_code == 403
    assert client.get("/api/v1/system/default-work-limit", headers=member).status_code == 403

    manager = db.scalars(select(User).where(User.email == "member-limit@example.com")).one()
    db.add(UserServerRole(user_id=manager.id, role=ServerRole.SUBSCRIPTION_MANAGER))
    db.commit()
    changed = client.put(path, headers=member, json=body)
    assert changed.status_code == 200 and changed.json()["effective_limit"] == 3
    assert client.put("/api/v1/system/default-work-limit", headers=member, json={"default_work_limit": 1}).status_code == 403
    for bad in (0, -1, 1001):
        assert client.put(path, headers=member, json={"work_limit": bad}).status_code == 422
    audited = db.scalars(select(AuditEvent).where(AuditEvent.action == "work_limit_updated").order_by(AuditEvent.id)).one()
    assert audited.detail["before"] == {"work_limit": None, "work_limit_unlimited": False}
    assert audited.detail["after"] == {"work_limit": 3, "work_limit_unlimited": False}


def test_a_stranger_neither_takes_a_place_nor_learns_of_the_limit(world, db, client, admin_token):
    stranger = World(client, admin_token, "Stranger Org")
    set_limit(world, 1)
    occupy(db, org_id(world))
    email = f"stranger-{uuid.uuid4().hex[:6]}@example.com"
    create_org_user(client, stranger.token, stranger.org["id"], email)
    answer = client.post(
        "/api/v1/projects/import", headers=auth_headers(login(client, email, "Password123!")),
        data={"organization_id": world.org["id"], "name": "X"}, files={"file": ("p.zip", b"x", "application/zip")},
    )
    assert answer.status_code == 403


def test_no_storage_limit_can_be_set_against_a_default(world, db):
    from app.services import storage_usage

    settings = db.scalars(select(ServerSettings)).one_or_none() or ServerSettings()
    settings.default_storage_quota_bytes = 10
    db.add(settings)
    db.commit()
    path = f"/api/v1/orgs/{world.org['id']}/storage"
    shown = world.client.put(
        path, headers=server_admin(world),
        json={"file_uploads_enabled": True, "storage_quota_bytes": 5, "storage_quota_unlimited": True},
    ).json()
    assert (shown["effective_quota_bytes"], shown["storage_quota_bytes"], shown["quota_source"]) == (None, None, "organization")
    assert storage_usage.refusal(db, org_id(world), 1000) is None
    world.client.put(path, headers=server_admin(world), json={"file_uploads_enabled": True})
    db.expire_all()
    assert storage_usage.effective_quota(db, db.get(Organization, org_id(world))).bytes == 10


@pytest.mark.parametrize("modules", [True, False])
def test_a_fresh_install_starts_with_the_configured_default_and_an_upgrade_with_none(client, db, monkeypatch, modules):
    monkeypatch.setattr(get_settings(), "modules_default_available", modules)
    monkeypatch.setattr(get_settings(), "default_organization_work_limit", 4)
    db.execute(delete(ServerSettings))
    db.commit()
    assert module_defaults.seed_fresh_install_defaults(db) is modules
    assert db.scalar(select(ServerSettings.default_work_limit)) == 4
    db.scalars(select(ServerSettings)).one().default_work_limit = None
    db.commit()
    module_defaults.seed_fresh_install_defaults(db)
    assert db.scalar(select(ServerSettings.default_work_limit)) is None


def test_an_ordinary_request_gains_no_statement(world, db):
    project = world.project("Plain")
    seen: list[str] = []

    def note(_conn, _cursor, statement, *_rest) -> None:
        seen.append(statement)

    limiter = heavy_work._engine()
    for target in (engine, limiter):
        event.listen(target, "before_cursor_execute", note)
    try:
        assert world.client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(world.token)).status_code == 200
    finally:
        for target in (engine, limiter):
            event.remove(target, "before_cursor_execute", note)
    assert seen and not [s for s in seen if "heavy_" in s or "work_limit" in s and "count" in s]


#: What a heavy operation's address looks like.
_HEAVY = re.compile(
    r"/(import|export|run|interchange/json)(/(preview|merge))?$|/reports(/[^{]+)?$|/matrix-|/matrices/\{matrix_id\}/view$"
    r"|/coverage$|traceability/health(/refresh)?$"
)

#: Routes that match and take no place, and why.
_LIGHT = {
    "/orgs/import": "creates an organisation, so there is none to count against; platform operators only",
    "/report-file/export": "report definitions, a few files of kilobytes",
    "/report-file/import": "report definitions, a few files of kilobytes",
    "/policy-files/export": "policy definitions, not records",
    "/setup-files/export": "module settings, not records",
    "/history/export": "the membership history of one group",
    "/group-history/export": "membership changes of groups, bounded by the people of an organisation",
    "/acknowledgements/export": "one row per person for one policy",
    "/import-bpmn": "one diagram",
    "/allocation/coverage": "two counts",
}


def test_every_heavy_route_takes_a_place():
    from app.main import app

    def routes(found):
        for route in found:
            if isinstance(route, APIRoute):
                yield route
            elif hasattr(route, "routes"):
                yield from routes(route.routes)

    heavy, missing = set(), set()
    for route in routes(app.routes):
        source = inspect.getsource(route.endpoint)
        if "heavy_work.begin" in source or ("await run_in_threadpool(run," in source and "/interchange/" in route.path):
            heavy.add(route.path)
        elif _HEAVY.search(route.path) and not any(part in route.path for part in _LIGHT):
            missing.add(route.path)
    assert not missing, f"call heavy_work.begin once the caller is authorised, or give a reason in _LIGHT: {sorted(missing)}"
    assert len(heavy) > 60
    assert {p for p in heavy if "/coverage" in p or "/export" in p}
