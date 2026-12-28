"""Tests for exports prepared in the background (`services.export_jobs`, `POST .../exports`) and the queue they share with
reports (`services.report_run_jobs`): what is queued, who may fetch it, turn-taking between organisations, jobs whose
process stopped or died, and the job process itself. Each test builds its own organisations.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.config import get_settings
from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.generated_report import GeneratedReport
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.project import UserProjectRole
from app.services import export_jobs, job_supervisor, report_run_jobs, storage_usage
from app.services.files import get_storage_backend
from tests.conftest import auth_headers
from tests.link_world import World
from tests.test_custom_report_run import member_in


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Exports Org")


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def large(monkeypatch):
    """Every export counts as large."""
    monkeypatch.setattr(get_settings(), "export_background_rows", 0)


def ask(world: World, project: dict | None = None, token: str | None = None):
    path = f"projects/{project['id']}" if project else f"orgs/{world.org['id']}"
    return world.client.post(f"/api/v1/{path}/exports", headers=auth_headers(token or world.token))


def fetch(world: World, run_id: str, token: str | None = None):
    return world.client.get(f"/api/v1/report-runs/{run_id}/download", headers=auth_headers(token or world.token))


def row_of(db, run_id: str) -> GeneratedReport:
    db.expire_all()
    row = db.get(GeneratedReport, uuid.UUID(run_id))
    assert row is not None
    return row


def actions(db, *more) -> list[str]:
    return list(db.scalars(
        select(AuditEvent.action).where(AuditEvent.action.contains("_export_"), *more).order_by(AuditEvent.created_at, AuditEvent.id)
    ))


def test_a_small_export_is_downloaded_at_once_and_audited(world, db):
    project = world.project("Small")
    for scope in (project, None):
        answer = ask(world, scope)
        assert answer.status_code == 200, answer.text
        assert answer.json()["run"] is None
        file = world.client.get(answer.json()["download_path"], headers=auth_headers(world.token))
        assert zipfile.is_zipfile(io.BytesIO(file.content))
    assert db.scalars(select(GeneratedReport)).all() == []
    assert actions(db) == ["project_export_downloaded", "organization_export_downloaded"]


def test_size_is_judged_by_history_rows_and_attachment_bytes(world, db, monkeypatch):
    project = world.project("Sized")
    org_id, project_id = uuid.UUID(world.org["id"]), uuid.UUID(project["id"])
    events = len(db.scalars(select(AuditEvent.id).where(AuditEvent.project_id == project_id)).all())
    monkeypatch.setattr(get_settings(), "export_background_rows", events)
    assert not export_jobs.is_large(db, org_id, project_id)
    monkeypatch.setattr(get_settings(), "export_background_rows", events - 1)
    assert export_jobs.is_large(db, org_id, project_id)
    assert export_jobs.is_large(db, org_id, None)


def test_a_large_export_is_queued_announced_and_can_be_imported(world, db, large):
    project = world.project("Large")
    run = ask(world, project).json()["run"]
    assert (run["status"], run["kind"], run["noun"], run["layout_name"]) == ("queued", "project_export", "export", "Large")
    assert ask(world, project).json()["run"]["id"] == run["id"], "asking twice gives the same job"

    assert report_run_jobs.run_next()
    row = row_of(db, run["id"])
    assert row.status == "ready" and row.output_size and row.expires_at is not None
    notice = db.scalars(select(Notification).where(Notification.entity_id == run["id"])).one()
    assert notice.title == "Export ready: Large"

    listed = world.client.get(
        "/api/v1/report-runs", params={"kind": "project_export", "project_id": project["id"]}, headers=auth_headers(world.token),
    ).json()
    assert [r["id"] for r in listed] == [run["id"]]

    file = fetch(world, run["id"])
    assert file.status_code == 200 and file.headers["content-length"] == str(row.output_size)
    assert "Large-export.zip" in file.headers["content-disposition"]
    imported = world.client.post(
        "/api/v1/projects/import", headers=auth_headers(world.token),
        data={"organization_id": world.org["id"], "name": "Copy"}, files={"file": ("p.zip", file.content, "application/zip")},
    )
    assert imported.status_code == 201, imported.text

    assert report_run_jobs.expire(db, now=row.expires_at + timedelta(seconds=1))["expired"] == 1
    assert fetch(world, run["id"]).status_code == 404
    own = AuditEvent.project_id == uuid.UUID(project["id"])  # The imported copy carries the original's history.
    assert actions(db, own) == ["project_export_requested", "project_export_downloaded", "project_export_expired"]


def test_an_organisation_export_is_prepared_and_counts_in_usage(world, db, large):
    world.project("One")
    run = ask(world).json()["run"]
    report_run_jobs.run_next()
    row = row_of(db, run["id"])
    assert row.status == "ready"
    assert storage_usage.used_bytes(db, row.organization_id) >= row.output_size
    names = zipfile.ZipFile(io.BytesIO(fetch(world, run["id"]).content)).namelist()
    assert "org.json" in names


def limit_storage(world: World, room: int | None, **rules) -> None:
    """Leaves `room` bytes free under the organisation's storage limit (`None` removes the limit)."""
    with SessionLocal() as session:
        organization = session.get(Organization, uuid.UUID(world.org["id"]))
        assert organization is not None
        organization.storage_quota_bytes = None if room is None else storage_usage.used_bytes(session, organization.id) + room
        for name, value in rules.items():
            setattr(organization, name, value)
        session.commit()


def test_an_export_that_would_be_stored_is_refused_at_the_storage_limit(world, db, large, monkeypatch):
    project = world.project("Full")
    failed = ask(world, project).json()["run"]["id"]
    world.client.delete(f"/api/v1/report-runs/{failed}", headers=auth_headers(world.token))
    limit_storage(world, 0)
    for answer in (
        ask(world, project), ask(world, None),
        world.client.post(f"/api/v1/report-runs/{failed}/again", headers=auth_headers(world.token)),
    ):
        assert (answer.status_code, answer.json()["detail"]["code"]) == (403, "storage_quota_exceeded"), answer.text
    assert not report_run_jobs.run_next(), "nothing was queued"
    monkeypatch.setattr(get_settings(), "export_background_rows", 10**9)
    assert ask(world, project).json()["run"] is None, "a small export stores nothing, so it is still downloaded"


def test_a_finished_export_that_does_not_fit_is_not_kept(world, db, large):
    run_id = ask(world, world.project("Unfit")).json()["run"]["id"]
    limit_storage(world, 10)
    report_run_jobs.run_next()
    row = row_of(db, run_id)
    assert (row.status, row.error, row.output_key) == ("failed", report_run_jobs.FAILURE_STORAGE, None)
    assert not get_storage_backend().exists(f"report-runs/{row.organization_id}/{row.id}.zip")
    assert db.scalars(select(Notification).where(Notification.entity_id == run_id)).one().title.startswith("Export could not")


def test_space_taken_while_an_export_is_stored_is_noticed(world, db, large, monkeypatch):
    """The limit is decided again after the file is sent, so two files cannot both take the last space."""
    run_id = ask(world, world.project("Raced")).json()["run"]["id"]
    limit_storage(world, 10**8)
    backend = get_storage_backend()
    save_file = type(backend).save_file

    def overtaken(self, key, content):
        save_file(self, key, content)
        limit_storage(world, 10)

    monkeypatch.setattr(type(backend), "save_file", overtaken)
    report_run_jobs.run_next()
    row = row_of(db, run_id)
    assert (row.status, row.error) == ("failed", report_run_jobs.FAILURE_STORAGE)
    assert not backend.exists(f"report-runs/{row.organization_id}/{row.id}.zip")


def test_an_export_within_the_limit_is_kept_with_uploads_off_and_warns_near_the_limit(world, db, large):
    first = ask(world, world.project("Measured")).json()["run"]["id"]
    report_run_jobs.run_next()
    size = row_of(db, first).output_size
    assert size
    run_id = ask(world, world.project("Fits")).json()["run"]["id"]
    limit_storage(world, size + size // 20, file_uploads_enabled=False)
    report_run_jobs.run_next()
    assert row_of(db, run_id).status == "ready"
    assert db.scalars(select(Notification).where(Notification.type == "storage_limit_near").order_by(Notification.id)).all()


def test_only_those_who_may_export_can_ask(world, large):
    project = world.project("Guarded")
    token = member_in(world, project)
    assert ask(world, project, token).status_code == 403
    assert ask(world, None, token).status_code == 403


def test_the_requester_loses_the_file_with_the_right_to_export(world, db, large, client):
    """Checked when the job runs and again at the download; another manager never sees the run."""
    project = world.project("Losing")
    token = member_in(world, project, role="project_manager")
    ready = ask(world, project, token).json()["run"]["id"]
    report_run_jobs.run_next()
    assert fetch(world, ready).status_code == 404, "someone else's run reads as absent"
    assert fetch(world, ready, token).status_code == 200

    waiting = ask(world, project, token).json()["run"]["id"]
    db.execute(delete(UserProjectRole).where(UserProjectRole.user_id == row_of(db, waiting).requested_by))
    db.commit()
    report_run_jobs.run_next()
    row = row_of(db, waiting)
    assert (row.status, row.error) == ("failed", "You no longer have access to run this export.")
    assert fetch(world, ready, token).status_code == 404


def test_a_waiting_export_can_be_cancelled_and_asked_for_again(world, db, large):
    project = world.project("Cancelled")
    run = ask(world, project).json()["run"]
    gone = world.client.delete(f"/api/v1/report-runs/{run['id']}", headers=auth_headers(world.token))
    assert gone.json()["error"] == "Cancelled."
    assert not report_run_jobs.run_next()
    again = world.client.post(f"/api/v1/report-runs/{run['id']}/again", headers=auth_headers(world.token))
    assert again.status_code == 202, again.text
    report_run_jobs.run_next()
    assert row_of(db, again.json()["run"]["id"]).status == "ready"


def _waiting(db, organization_id: uuid.UUID, user_id: uuid.UUID, minutes_ago: int) -> uuid.UUID:
    """A queued row whose turn is all that matters."""
    row = GeneratedReport(
        id=uuid.uuid4(), organization_id=organization_id, kind="organization_export", scope="organization", layout_name="x",
        requested_by=user_id, created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago), format="zip", engine_version="",
        source_digest="", status="queued",
    )
    db.add(row)
    db.commit()
    return row.id


def test_organisations_take_turns(world, client, admin_token, db):
    """One organisation's long queue is interleaved with a later request of another; a running job counts as a turn."""
    other = World(client, admin_token, "Exports Other")
    user_id = db.scalars(select(AuditEvent.actor_id).where(AuditEvent.actor_id.is_not(None)).order_by(AuditEvent.id).limit(1)).one()
    first, second = uuid.UUID(world.org["id"]), uuid.UUID(other.org["id"])
    long_queue = [_waiting(db, first, user_id, 60 - n) for n in range(3)]
    late = _waiting(db, second, user_id, 1)

    order = []
    for _ in range(4):
        claimed = report_run_jobs._claim(db)
        assert claimed is not None
        order.append(claimed.id)
        claimed.status = "failed"
        db.commit()
    assert order == [long_queue[0], late, long_queue[1], long_queue[2]]

    more = [_waiting(db, first, user_id, 60 - n) for n in range(2)]
    late = _waiting(db, second, user_id, 1)
    second_turn = report_run_jobs._claim(db)
    assert second_turn is not None and second_turn.id == late, "the first organisation's last job began more recently"
    running = report_run_jobs._claim(db)
    assert running is not None and running.id == more[0]


def test_a_job_whose_process_died_is_failed_and_told_while_a_live_one_is_left(world, db, large):
    dead = ask(world, world.project("Dead")).json()["run"]["id"]
    alive = ask(world, world.project("Alive")).json()["run"]["id"]
    assert report_run_jobs._claim(db) and report_run_jobs._claim(db)
    row = row_of(db, dead)
    row.heartbeat_at = datetime.now(UTC) - report_run_jobs.HEARTBEAT_LOST - timedelta(seconds=1)
    db.commit()
    assert report_run_jobs.fail_lost(db) == 1
    assert row_of(db, dead).error == "The export was interrupted and was not produced. Run it again."
    assert row_of(db, alive).status == "running"
    assert db.scalars(select(Notification).where(Notification.entity_id == dead)).one().title.startswith("Export could not")


def test_a_job_given_up_while_it_ran_leaves_no_file(world, db, large, monkeypatch):
    run_id = ask(world, world.project("Slow")).json()["run"]["id"]
    build = export_jobs.build_project

    def overtaken(session, project, user):
        with SessionLocal() as other:
            other.get(GeneratedReport, uuid.UUID(run_id)).status = "failed"
            other.commit()
        return build(session, project, user)

    monkeypatch.setattr(export_jobs, "build_project", overtaken)
    report_run_jobs.run_next()
    row = row_of(db, run_id)
    assert (row.status, row.output_key) == ("failed", None)
    assert not get_storage_backend().exists(f"report-runs/{row.organization_id}/{row.id}.zip")


@pytest.mark.parametrize("fails", [False, True])
def test_a_job_whose_organisation_is_deleted_while_it_ran_leaves_no_file(world, db, large, monkeypatch, caplog, fails):
    run_id = ask(world, world.project("Deleted meanwhile")).json()["run"]["id"]
    build = export_jobs.build_project

    def overtaken(session, project, user):
        output = build(session, project, user)
        with SessionLocal() as other:
            other.execute(delete(GeneratedReport).where(GeneratedReport.id == uuid.UUID(run_id)))
            other.commit()
        if fails:
            raise RuntimeError
        return output

    monkeypatch.setattr(export_jobs, "build_project", overtaken)
    assert report_run_jobs.run_next()
    assert db.get(GeneratedReport, uuid.UUID(run_id)) is None
    assert not get_storage_backend().exists(f"report-runs/{world.org['id']}/{run_id}.zip")
    assert "crashed" not in caplog.text


def test_a_process_asked_to_stop_returns_its_job_to_the_queue(world, db, large, monkeypatch):
    run_id = ask(world, world.project("Stopped")).json()["run"]["id"]
    build = export_jobs.build_project

    def stop(*_args):
        raise report_run_jobs.JobStopped

    monkeypatch.setattr(export_jobs, "build_project", stop)
    with pytest.raises(report_run_jobs.JobStopped):
        report_run_jobs.run_next()
    row = row_of(db, run_id)
    assert (row.status, row.started_at) == ("queued", None)
    monkeypatch.setattr(export_jobs, "build_project", build)
    report_run_jobs.run_next()
    assert row_of(db, run_id).status == "ready"


def test_a_file_too_large_to_keep_is_refused_with_a_sentence(world, db, large, monkeypatch):
    from dataclasses import replace

    from app.services import job_kinds

    kinds = {key: replace(kind, max_output_bytes=10) for key, kind in job_kinds.job_kinds().items()}
    monkeypatch.setattr(report_run_jobs, "job_kind", kinds.get)
    run_id = ask(world, world.project("Big")).json()["run"]["id"]
    report_run_jobs.run_next()
    assert row_of(db, run_id).error == "The finished export is too large to keep. Export the projects one at a time."


def test_a_token_limited_to_one_project_cannot_export_the_organisation(world, large):
    project = world.project("Tokened")
    made = world.client.post(
        "/api/v1/me/pats", headers=auth_headers(world.token),
        json={"name": "one", "allowed_organization_ids": [world.org["id"]], "allowed_project_ids": [project["id"]]},
    )
    assert made.status_code == 201, made.text
    token = made.json()["token"]
    assert ask(world, project, token).status_code == 200
    assert ask(world, None, token).status_code == 403


def test_the_job_process_works_the_queue_and_ends_when_it_is_empty(world, db, large):
    """The real process, as the leader starts it."""
    run_id = ask(world, world.project("Process")).json()["run"]["id"]
    environment = {**os.environ, "STORAGE_LOCAL_DIR": get_settings().storage_local_dir}
    ended = subprocess.run(
        [sys.executable, "-m", "app.job_worker", "--idle-exit", "0"], env=environment, capture_output=True, timeout=60, check=False,
    )
    assert ended.returncode == 0, ended.stderr.decode()
    assert row_of(db, run_id).status == "ready"
    assert fetch(world, run_id).status_code == 200


def test_processes_are_started_up_to_the_number_wanted_and_stopped(monkeypatch):
    real = subprocess.Popen
    monkeypatch.setattr(job_supervisor.subprocess, "Popen", lambda _command: real([sys.executable, "-c", "import time; time.sleep(30)"]))
    processes = job_supervisor.JobProcesses()
    processes.ensure(2)
    processes.ensure(1)
    started = list(processes._running)
    assert len(started) == 2
    started[0].kill()
    started[0].wait()
    processes.ensure(2)
    assert len(processes._running) == 2 and started[0] not in processes._running
    begun = time.monotonic()
    processes.stop()
    assert started[1].poll() is not None and time.monotonic() - begun < job_supervisor.STOP_SECONDS


def test_the_queue_is_counted_for_the_metrics(world, db, large):
    ask(world, world.project("Counted"))
    state = report_run_jobs.queue_state(db)
    assert (state.waiting, state.running) == (1, 0) and state.oldest_wait_seconds >= 0
    report_run_jobs._claim(db)
    assert report_run_jobs.queue_state(db) == report_run_jobs.QueueState(0, 1, 0.0)
