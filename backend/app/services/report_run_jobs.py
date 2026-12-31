"""
Module: services.report_run_jobs

The background queue: files too large to prepare while a person waits are queued, produced by a job process, stored for a
limited time and announced with a notification. Custom reports and report packs are two of its kinds and live here; the
others are declared elsewhere (`services.job_kinds`).

Responsibilities:
- The queue: `add_job` (a `queued` `GeneratedReport` row, after checking the requester's limit); `run_next` (claim, run as
  the requester, store, record, notify); `expire` and `fail_lost`; `list_for`, `get_for`, `open_output`, `delete_output`,
  `requeue`; `queue_state`.
- The report kinds: `enqueue`, `enqueue_pack` and `KINDS`.

Design decisions:
- The request is the row: what to run is pinned when it is queued, and no layout text is copied.
- The job runs as the requester, re-checking at run time that they are active and may have the file (the kind's own rule),
  so it never holds more than they can read now; a lost-access requester gets a failure, not a file.
- Only the requester downloads, only while the file exists (Confidential at rest); download re-checks access and expiry.
- Organisations take turns: the next job is the oldest of the organisation with the fewest jobs running, then the one
  whose last job began longest ago, so a long queue in one does not hold up another. Claims are serialised by an advisory
  lock, so several job processes, on several servers, keep to the same order.
- A running job shows it is alive (`heartbeat_at`). One whose process died is marked `failed` within minutes, never run
  again by itself; one whose process is asked to stop goes back to the queue.
- Retention is the organisation's setting or platform default, capped by the platform ceiling; expiry deletes the
  object first, then the row's file columns, so a failed delete is retried.
- A stored file is held to the organisation's storage limit, like an upload: a request is refused when no space is left,
  and a finished file that does not fit is not kept. The upload switch does not apply, since nothing is uploaded.
- A failure stores a fixed sentence per cause, never an exception string. `requeue` is a new run of the same request
  through the queue, refused while the original is waiting, running or downloadable.

Dependencies: `job_kinds`, `custom_report_run`, `report_pack_run`, `services.files`, `services.notifications`,
`models.generated_report`.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.generated_report import (
    KIND_PACK,
    KIND_REPORT,
    SCOPE_PROJECT,
    STATUS_EXPIRED,
    STATUS_FAILED,
    STATUS_QUEUED,
    STATUS_READY,
    STATUS_RUNNING,
    GeneratedReport,
)
from app.models.notification import NotificationType
from app.models.organization import Organization
from app.models.project import Project
from app.models.report_layout import ReportLayout, ReportLayoutVersion
from app.models.report_pack import ReportPack, ReportPackVersion
from app.models.user import User
from app.modules.seams import BackgroundJobKind, JobFailure, JobOutput
from app.services import (
    custom_report_run,
    heavy_work,
    report_layout_scope,
    report_layouts,
    report_pack_run,
    report_pack_scope,
    report_packs,
    storage_usage,
)
from app.services.audit import log_event
from app.services.client_date import effective_today, reset_client_date, set_client_date
from app.services.files import get_storage_backend
from app.services.job_kinds import job_kind
from app.services.lookups import affected_rows
from app.services.notifications import notify
from app.services.rbac import get_effective_org_roles, get_effective_project_roles, session_may_reach_project
from app.services.report_layout_eval import ASYNC_TIMEOUT_SECONDS, LayoutLimitError, LayoutTimeoutError
from app.services.report_variables import VariableValueError, resolve_values

logger = logging.getLogger(__name__)

#: Most queued or running background runs one person may have at a time.
MAX_ACTIVE_PER_USER = 5
#: Largest file a background run may store; a bigger render fails rather than fill the object store.
MAX_OUTPUT_BYTES = 200 * 1024 * 1024
#: Seconds between signs of life of a running job, and how long one may be silent before it is treated as lost.
HEARTBEAT_SECONDS = 15.0
HEARTBEAT_LOST = timedelta(minutes=2)
#: How long past its own deadline a `running` job is given before it is treated as lost.
_RUNNING_GRACE = timedelta(minutes=2)
#: The deadline of a job whose kind is no longer installed.
_DEFAULT_DEADLINE_SECONDS = 60 * 60.0
#: Advisory lock that serialises claims ("ReqT" + purpose, beside those of `process_coordination`).
_CLAIM_LOCK_KEY = 0x5265715403
_ACTIVE = (STATUS_QUEUED, STATUS_RUNNING)

FAILURE_ACCESS = "You no longer have access to run this report."
FAILURE_LIMITS = "The report is too large to produce even in the background. Narrow the layout or select fewer projects."
FAILURE_TIME = "The report took too long to produce. Narrow the layout or select fewer projects."
FAILURE_OUTPUT = "The finished file is too large to keep. Narrow the layout or choose another format."
FAILURE_OTHER = "The report could not be produced."
FAILURE_PACK_NOTHING = "None of the reports in the pack could be produced."
FAILURE_PACK_VALUES = "The values or saved set chosen for the pack are no longer valid."
TOKEN_SCOPE_MESSAGE = "This access token is limited to some projects; it can prepare only a one-project report without child projects."
FAILURE_STORAGE = (
    "The finished file does not fit within the storage limit of this organisation, so it was not kept. Delete files to free "
    "space, or ask the server administrator to raise the limit."
)
FAILURE_LOST = "The report was interrupted and was not produced. Run it again."


class TooManyActiveRunsError(RuntimeError):
    """The requester already has `MAX_ACTIVE_PER_USER` background runs queued or running."""


class StorageLimitError(RuntimeError):
    """The organisation has no space left under its storage limit; `detail` is the body of the 403 answer."""

    def __init__(self, detail: dict[str, object]) -> None:
        super().__init__(FAILURE_STORAGE)
        self.detail = detail


class TokenScopeError(PermissionError):
    """The request's credential is limited to some projects and the run would reach beyond them."""


class RunNotAvailableError(LookupError):
    """The run does not exist, is not the caller's, has no stored file or the caller lost access."""


class RepeatNotNeededError(ValueError):
    """The run is still waiting, being prepared or downloadable, so there is nothing to generate again."""


class RepeatRefusedError(ValueError):
    """The stored request can no longer be run as it was (its values or format no longer fit the report)."""


def effective_retention_days(organization: Organization) -> int:
    """How many days the stored output of this organisation's background runs is kept.

    Args:
        organization: The organisation.

    Returns:
        Its own setting or the platform default, never more than the platform ceiling, at least 1.
    """
    settings = get_settings()
    wanted = organization.report_output_retention_days or settings.report_output_default_retention_days
    return max(1, min(wanted, settings.report_output_max_retention_days))


def _now() -> datetime:
    return datetime.now(UTC)


def _check_capacity(db: Session, user: User, organization: Organization) -> None:
    """Refuses a job that could not be kept or would exceed the requester's share of the queue.

    Raises:
        TooManyActiveRunsError: `user` already has `MAX_ACTIVE_PER_USER` queued or running background runs.
        StorageLimitError: `organization` has no space left under its storage limit.
    """
    active = db.scalar(
        select(func.count()).select_from(GeneratedReport).where(
            GeneratedReport.requested_by == user.id, GeneratedReport.status.in_(_ACTIVE)
        )
    )
    if (active or 0) >= MAX_ACTIVE_PER_USER:
        raise TooManyActiveRunsError(
            f"You already have {MAX_ACTIVE_PER_USER} reports or exports being prepared. Wait for one to finish."
        )
    full = storage_usage.over_limit(db, organization, 1, lock=False)
    if full is not None:
        raise StorageLimitError(full)


def token_allows_run(db: Session, *, project_id: uuid.UUID | None, include_children: bool) -> bool:
    """Whether the request's credential may queue, see or fetch a background run of this reach.

    A job runs later in the worker, with no request and so no token, and its file is kept for the requester. A token
    limited to some projects (a Personal Access Token with `allowed_project_ids`, a module-frame token) would
    otherwise widen itself by queueing an organisation-wide run, or one over child projects, and fetching the result.
    Such a credential may therefore use only a plain run of one project it can reach.

    Args:
        db: The request's session (it carries the credential's limits).
        project_id: The run's project, `None` for an organisation-wide run.
        include_children: Whether the run also reads child projects.

    Returns:
        True for an unrestricted credential, else only for a one-project run without children inside its limit.
    """
    limited = db.info.get("pat_allowed_project_ids") is not None or "module_frame_project_id" in db.info
    if not limited:
        return True
    return project_id is not None and not include_children and session_may_reach_project(db, project_id)


def token_allows_row(db: Session, row: GeneratedReport) -> bool:
    """`token_allows_run` for an existing run, judged by the reach it was queued with."""
    allowed_orgs = db.info.get("pat_allowed_org_ids")
    if allowed_orgs is not None and row.organization_id not in allowed_orgs:
        return False
    return token_allows_run(
        db, project_id=row.project_id if row.scope == SCOPE_PROJECT else None,
        include_children=bool((row.params or {}).get("include_children")),
    )


def check_token(db: Session, *, project_id: uuid.UUID | None, include_children: bool = False) -> None:
    """Refuses a job whose reach is beyond the request's credential.

    Raises:
        TokenScopeError: See `token_allows_run`.
    """
    if not token_allows_run(db, project_id=project_id, include_children=include_children):
        raise TokenScopeError(TOKEN_SCOPE_MESSAGE)


def add_job(
    db: Session, user: User, *, kind: str, organization: Organization, project: Project | None, name: str, fmt: str,
    params: Mapping[str, Any] | None = None,
) -> GeneratedReport:
    """Queues a job of a kind that is not a report (the caller has authorised the request and commits).

    Args:
        db: Active session.
        user: The requester.
        kind: The registered kind (`services.job_kinds`).
        organization / project: What the job is for; `project` is `None` for the whole organisation.
        name: The name the requester sees.
        fmt: The file's format, shown in the list.
        params: What the kind needs to run: identifiers and options, never record content.

    Raises:
        TooManyActiveRunsError: The requester already has `MAX_ACTIVE_PER_USER` active jobs.
        StorageLimitError: The organisation has no space left under its storage limit.
    """
    _check_capacity(db, user, organization)
    row = GeneratedReport(
        organization_id=organization.id, project_id=project.id if project else None, kind=kind,
        scope=SCOPE_PROJECT if project else "organization", layout_name=name[:200], requested_by=user.id, created_at=_now(),
        format=fmt, engine_version="", params=dict(params or {}), scope_project_ids=[str(project.id)] if project else [],
        widgets=[], record_counts={}, stats={}, source_digest="", status=STATUS_QUEUED,
    )
    db.add(row)
    return row


def enqueue(
    db: Session, user: User, *, organization: Organization, project: Project | None, layout: ReportLayout,
    version: ReportLayoutVersion, fmt: str, include_children: bool = False,
    requested_project_ids: Sequence[uuid.UUID] | None = None, variables: Mapping[str, Any] | None = None,
) -> GeneratedReport:
    """Queues a background run (the caller commits).

    The route has already authorised the caller for the project or organisation and the layout, checked the
    format.

    Args:
        db: Active session.
        user: The requester.
        organization: The organisation.
        project: The project of a project-level run, `None` for an organisation-wide run.
        layout: The layout to run.
        version: The version to pin (the layout's current one).
        fmt: A renderer format of the layout's family.
        include_children: Also read readable child projects (project-level run).
        requested_project_ids: The projects selected for an organisation-wide run, `None` for all readable.
        variables: The layout's run-time variable values, already resolved by the route (so a bad value fails the
            request, not the job); the job runs with exactly these.

    Returns:
        The new `queued` row.

    Raises:
        TooManyActiveRunsError: The requester already has `MAX_ACTIVE_PER_USER` active background runs.
        StorageLimitError: The organisation has no space left under its storage limit.
        custom_report_run.RunScopeError: The request does not fit the layout's `run_scope`.
        TokenScopeError: The credential is limited to some projects and the run reaches beyond them.
    """
    check_token(db, project_id=project.id if project else None, include_children=include_children)
    custom_report_run.check_run_scope(
        version, include_children=include_children,
        chosen=None if project else len(set(requested_project_ids)) if requested_project_ids is not None else 0,
    )
    _check_capacity(db, user, organization)
    row = GeneratedReport(
        organization_id=organization.id, project_id=project.id if project else None,
        scope=SCOPE_PROJECT if project else "organization", layout_id=layout.id, layout_name=layout.name,
        layout_version=version.version, tree_hash=version.tree_hash, requested_by=user.id, created_at=_now(),
        format=fmt, engine_version=custom_report_run.ENGINE_VERSION,
        params=custom_report_run.run_params(include_children, requested_project_ids, variables),
        scope_project_ids=[str(project.id)] if project else [], widgets=[], record_counts={}, stats={},
        source_digest="", status=STATUS_QUEUED,
    )
    db.add(row)
    return row


def enqueue_pack(
    db: Session, user: User, *, organization: Organization, project: Project | None, pack: ReportPack,
    version: ReportPackVersion, include_children: bool = False,
    requested_project_ids: Sequence[uuid.UUID] | None = None, variables: Mapping[str, Any] | None = None,
    variable_set_id: uuid.UUID | None = None,
) -> GeneratedReport:
    """Queues a background pack run (the caller commits).

    The row is the pack job (kind `report_pack`, format `zip`); when it finishes the entries'
    own provenance rows are written beside it with the same `pack_run_id`. The route has validated the values and the
    set (`report_pack_run.check_request`), so a bad request fails when it is made.

    Args:
        db: Active session.
        user: The requester.
        organization / project: The scope (`project` is `None` for an organisation-wide run).
        pack / version: The pack and the pinned version.
        include_children: Also read readable child projects (project-level run).
        requested_project_ids: The projects selected for an organisation-wide run.
        variables: The values the person typed (kept as typed; the saved set is resolved when the job runs).
        variable_set_id: The saved set chosen, if any.

    Raises:
        TooManyActiveRunsError: The requester already has `MAX_ACTIVE_PER_USER` active background runs.
        StorageLimitError: The organisation has no space left under its storage limit.
        TokenScopeError: The credential is limited to some projects and the run reaches beyond them.
    """
    check_token(db, project_id=project.id if project else None, include_children=include_children)
    _check_capacity(db, user, organization)
    params = custom_report_run.run_params(include_children, requested_project_ids, variables)
    params.update({
        "pack_id": str(pack.id), "pack_version": version.version,
        "variable_set_id": str(variable_set_id) if variable_set_id else None, "client_date": effective_today().isoformat(),
    })
    row = GeneratedReport(
        organization_id=organization.id, project_id=project.id if project else None,
        kind=KIND_PACK, scope=SCOPE_PROJECT if project else "organization", layout_id=pack.id, layout_name=pack.name,
        layout_version=version.version, tree_hash=version.definition_hash, requested_by=user.id, created_at=_now(),
        format="zip", engine_version=custom_report_run.ENGINE_VERSION, params=params,
        scope_project_ids=[str(project.id)] if project else [], widgets=[], record_counts={}, stats={},
        source_digest="", status=STATUS_QUEUED, pack_run_id=uuid.uuid4(),
    )
    db.add(row)
    return row


# --- running ---------------------------------------------------------------------------------------------------


class JobStopped(BaseException):
    """Raised in the thread that runs a job when its process is asked to stop: the job goes back to the queue. Not an
    `Exception`, so no failure handler inside a job takes it for one."""


#: Set by the job process: a job past its deadline cannot be interrupted, so the process that holds it ends.
end_process_at_deadline = False


def _claim(db: Session) -> GeneratedReport | None:
    """Marks the next queued job `running` and returns it (committed), or `None` when nothing can be started.

    Organisations take turns (see the module docstring); within one, the oldest job is next. An organisation at its limit
    of heavy work is passed over: its jobs wait.
    """
    db.execute(select(func.pg_advisory_xact_lock(_CLAIM_LOCK_KEY)))
    waiting = (
        select(GeneratedReport.organization_id.label("org"), func.min(GeneratedReport.created_at).label("oldest"))
        .where(GeneratedReport.status == STATUS_QUEUED).group_by(GeneratedReport.organization_id).subquery()
    )
    running = (
        select(func.count()).select_from(GeneratedReport)
        .where(GeneratedReport.organization_id == waiting.c.org, GeneratedReport.status == STATUS_RUNNING).scalar_subquery()
    )
    last_start = (
        select(func.max(GeneratedReport.started_at)).where(GeneratedReport.organization_id == waiting.c.org).scalar_subquery()
    )
    organizations = db.scalars(
        select(waiting.c.org).order_by(running, last_start.asc().nulls_first(), waiting.c.oldest, waiting.c.org)
    ).all()
    for organization_id in organizations:
        if not heavy_work.has_room(db, organization_id):
            continue
        row = db.scalar(
            select(GeneratedReport)
            .where(GeneratedReport.status == STATUS_QUEUED, GeneratedReport.organization_id == organization_id)
            .order_by(GeneratedReport.created_at, GeneratedReport.id).limit(1).with_for_update(skip_locked=True)
        )
        if row is not None:
            row.status = STATUS_RUNNING
            row.started_at = row.heartbeat_at = _now()
            db.commit()
            return row
    db.commit()
    return None


def _account_ok(user: User | None, organization: Organization | None) -> bool:
    """Whether the requester's account and the organisation are in use."""
    return not (
        user is None or not user.is_active or user.is_archived or organization is None or not organization.is_active
    )


def _can_have(db: Session, user: User | None, row: GeneratedReport, organization: Organization | None) -> bool:
    """Whether the requester may have what the job asks now: accounts in use, and the kind's own rule."""
    kind = job_kind(row.kind)
    if user is None or organization is None or kind is None or not _account_ok(user, organization):
        return False
    return kind.may_access(db, user, row, organization)


def _reads_reports(db: Session, user: User, row: GeneratedReport, organization: Organization) -> bool:
    """The access rule of a report or pack: any role in the project, or in the organisation for a wider run."""
    if row.scope == SCOPE_PROJECT:
        return row.project_id is not None and bool(get_effective_project_roles(db, user.id, row.project_id))
    return bool(get_effective_org_roles(db, user.id, organization.id))


def _noun(row: GeneratedReport) -> str:
    kind = job_kind(row.kind)
    return kind.noun if kind is not None else "file"


def _still_ours(db: Session, job_id: uuid.UUID) -> GeneratedReport | None:
    """The job, locked, if it is still being prepared; `None` when it was given up as lost, or deleted with its organisation."""
    return db.scalar(
        select(GeneratedReport).where(GeneratedReport.id == job_id, GeneratedReport.status == STATUS_RUNNING)
        .with_for_update().execution_options(populate_existing=True)
    )


def _fail(db: Session, job_id: uuid.UUID, message: str) -> None:
    """Records a failure and tells the requester, unless the job was given up as lost or no longer exists."""
    db.rollback()
    row = _still_ours(db, job_id)
    if row is None:
        db.rollback()
        return
    row.status = STATUS_FAILED
    row.finished_at = _now()
    row.error = message
    db.commit()
    _announce(db, row)


def _announce(db: Session, row: GeneratedReport) -> None:
    """Tells the requester their file is ready or could not be produced (never fails the job)."""
    try:
        user = db.get(User, row.requested_by) if row.requested_by else None
        if user is None:
            return
        ready, noun = row.status == STATUS_READY, _noun(row)
        notify(
            db, user, notification_type=NotificationType.REPORT_RUN_FINISHED,
            title=(
                f"{noun.capitalize()} ready: {row.layout_name}" if ready
                else f"{noun.capitalize()} could not be produced: {row.layout_name}"
            ),
            body=(
                f"Your {row.format.upper()} {noun} is ready to download until "
                f"{row.expires_at.strftime('%Y-%m-%d %H:%M') if row.expires_at else 'it expires'} UTC."
                if ready else (row.error or FAILURE_OTHER)
            ),
            project_id=row.project_id, entity_type="generated_report", entity_id=str(row.id),
        )
        db.commit()
    except Exception:  # noqa: BLE001 - a notification problem must not turn a finished job into a failed one
        db.rollback()
        logger.exception("Could not notify about background job %s", row.id)


def run_job(db: Session, row: GeneratedReport) -> None:
    """Produces a claimed job as its requester, stores the file and announces the result.

    Every outcome is recorded on the row and ends in a notification; nothing is raised for a job that fails.

    Args:
        db: Active session.
        row: A job just claimed (`running`).

    Raises:
        JobStopped: The process was asked to stop while it ran.
    """
    job_id = row.id
    user = db.get(User, row.requested_by) if row.requested_by else None
    organization = db.get(Organization, row.organization_id)
    kind = job_kind(row.kind)
    if kind is None:
        return _fail(db, job_id, FAILURE_OTHER.replace("report", "file"))
    if user is None or organization is None or not _can_have(db, user, row, organization):
        return _fail(db, job_id, FAILURE_ACCESS.replace("report", kind.noun))
    prefix = f"report-runs/{organization.id}/{row.id}"
    try:
        output = kind.run(db, row, user, organization)
    except JobFailure as exc:
        return _fail(db, job_id, str(exc))
    except Exception as exc:  # noqa: BLE001 - recorded as a fixed sentence
        # Only the exception type is logged: its message or traceback can quote record content.
        logger.error("Background job %s (%s) failed (%s)", job_id, kind.key, type(exc).__name__)
        return _fail(db, job_id, FAILURE_OTHER.replace("report", kind.noun))
    backend, key = get_storage_backend(), f"{prefix}.{output.extension}"
    try:
        if isinstance(output.content, bytes):
            size = len(output.content)
        else:
            output.content.seek(0, 2)
            size = output.content.tell()
        if size > kind.max_output_bytes:
            return _fail(db, job_id, kind.too_large)
        if storage_usage.over_limit(db, organization, size, lock=False) is not None:
            return _fail(db, job_id, FAILURE_STORAGE)
        try:
            if isinstance(output.content, bytes):
                backend.save(key, output.content)
            else:
                backend.save_file(key, output.content)
        except Exception as exc:  # noqa: BLE001 - storage outage: the same fixed sentence
            logger.error("Could not store the output of background job %s (%s)", job_id, type(exc).__name__)
            return _fail(db, job_id, FAILURE_OTHER.replace("report", kind.noun))
    finally:
        if not isinstance(output.content, bytes):
            output.content.close()
    # Decided again under the lock, which is not held while the file is sent: another file may have taken the space. The
    # organisation is locked before the job, the order in which deleting an organisation locks them.
    db.expire(organization)
    current = db.get(Organization, row.organization_id)
    if current is not None and storage_usage.over_limit(db, current, size) is not None:
        backend.delete(key)
        return _fail(db, job_id, FAILURE_STORAGE)
    if _still_ours(db, job_id) is None:  # nobody is waiting for this file, and no record would ever expire it
        db.rollback()
        backend.delete(key)
        return None
    storage_usage.note_upload(db, organization.id, size)
    for name, value in output.columns.items():
        setattr(row, name, value)
    now = _now()
    row.status = STATUS_READY
    row.finished_at = now
    row.expires_at = now + timedelta(days=effective_retention_days(organization))
    row.output_key = key
    row.output_filename = f"{output.stem}.{output.extension}"
    row.output_size = size
    db.commit()
    return _announce(db, row)


def _requested_projects(params: Mapping[str, Any]) -> list[uuid.UUID] | None:
    """The projects chosen for an organisation-wide run, `None` for every readable one."""
    chosen = params.get("requested_project_ids")
    return [uuid.UUID(p) for p in chosen] if chosen is not None else None


def _run_report(db: Session, row: GeneratedReport, user: User, organization: Organization) -> JobOutput:
    """`BackgroundJobKind.run` of a custom report: the pinned layout version, with the background limits."""
    layout = db.get(ReportLayout, row.layout_id)
    version = (
        report_layouts.get_version(db, row.layout_id, row.layout_version)
        if layout and row.layout_id is not None and row.layout_version is not None else None
    )
    project = db.get(Project, row.project_id) if row.project_id else None
    if layout is None or version is None or (row.scope == SCOPE_PROJECT and project is None):
        raise JobFailure(FAILURE_ACCESS)
    if project is not None:
        scoped = report_layout_scope.reachable_layout(db, project, layout.id)
        if scoped is None or scoped.hidden:
            raise JobFailure(FAILURE_ACCESS)
    elif layout.organization_id != organization.id or layout.project_id is not None:
        raise JobFailure(FAILURE_ACCESS)
    params = row.params
    requested = _requested_projects(params)
    include_children = bool(params.get("include_children"))
    try:
        if project is not None:
            run = custom_report_run.run_project_layout(
                db, user, project, layout, version, include_children=include_children, background=True,
                variables=params.get("variables"),
            )
        else:
            run = custom_report_run.run_organization_layout(
                db, user, organization, layout, version, project_ids=requested, background=True, variables=params.get("variables"),
                include_children=include_children,
            )
        rendered = custom_report_run.render_file(db, run, row.format)
    except LayoutTimeoutError as exc:
        raise JobFailure(FAILURE_TIME) from exc
    except LayoutLimitError as exc:
        raise JobFailure(FAILURE_LIMITS) from exc
    except (custom_report_run.ProjectsNotInScopeError, custom_report_run.NoProjectsToRunError) as exc:
        raise JobFailure(FAILURE_ACCESS) from exc
    columns = custom_report_run.provenance_fields(run, include_children=include_children, requested_project_ids=requested)
    columns.pop("created_at")  # the row keeps when it was asked for, not when evaluation began
    return JobOutput(rendered.content, rendered.extension, custom_report_run.file_stem(run, rendered.extension), columns)


def _run_pack(db: Session, row: GeneratedReport, user: User, organization: Organization) -> JobOutput:
    """`BackgroundJobKind.run` of a report pack: every entry as the requester with the background bounds, as one zip.

    The pack, its pinned version and (for a project) its reachability are re-checked, as for a layout job. The entries'
    own provenance rows are added to the session and stored with the finished job.
    """
    params = row.params
    pack = db.get(ReportPack, uuid.UUID(params["pack_id"]))
    version = report_packs.get_version(db, pack.id, row.layout_version) if pack and row.layout_version is not None else None
    project = db.get(Project, row.project_id) if row.project_id else None
    if pack is None or version is None or (row.scope == SCOPE_PROJECT and project is None):
        raise JobFailure(FAILURE_ACCESS)
    if project is not None:
        scoped = report_pack_scope.reachable_pack(db, project, pack.id)
        if scoped is None or scoped.hidden:
            raise JobFailure(FAILURE_ACCESS)
    elif pack.organization_id != organization.id or pack.project_id is not None:
        raise JobFailure(FAILURE_ACCESS)
    set_id = uuid.UUID(params["variable_set_id"]) if params.get("variable_set_id") else None
    requested = _requested_projects(params)
    include_children = bool(params.get("include_children"))
    token = set_client_date(params.get("client_date"))  # a date variable's `today` is the day it was asked for
    try:
        if project is not None:
            run = report_pack_run.run_project_pack(
                db, user, project, pack, version, params.get("variables"),
                include_children=include_children, set_id=set_id, background=True,
            )
        else:
            run = report_pack_run.run_organization_pack(
                db, user, organization, pack, version, params.get("variables"),
                project_ids=requested, set_id=set_id, background=True,
            )
        run.pack_run_id = row.pack_run_id or run.pack_run_id
        data = report_pack_run.build_zip(run, background=True)
    except (report_pack_run.UnknownSetError, VariableValueError) as exc:
        raise JobFailure(FAILURE_PACK_VALUES) from exc
    except report_pack_run.NothingToRunError as exc:
        raise JobFailure(FAILURE_PACK_NOTHING) from exc
    except (report_pack_run.PackLimitError, LayoutLimitError) as exc:
        raise JobFailure(FAILURE_LIMITS) from exc
    finally:
        reset_client_date(token)
    report_pack_run.record_pack_run(db, user, run, requested_project_ids=requested, include_children=include_children)
    included = run.included
    return JobOutput(data, "zip", report_pack_run.zip_stem(run), {
        "record_counts": {"entries": len(included)},
        "stats": {"entries": len(run.entries), "included": len(included), "records": sum(e.records for e in included)},
    })


@contextmanager
def _alive(job_id: uuid.UUID, deadline_seconds: float) -> Iterator[None]:
    """Shows that a job is being worked on, from a thread of its own with its own session, until the block ends or the
    job passes its deadline; `fail_lost` gives up a silent job."""
    done = threading.Event()
    stop_at = time.monotonic() + deadline_seconds

    def beat() -> None:
        while not done.wait(HEARTBEAT_SECONDS) and time.monotonic() < stop_at:
            try:
                with SessionLocal() as db:
                    db.execute(
                        update(GeneratedReport).where(GeneratedReport.id == job_id, GeneratedReport.status == STATUS_RUNNING)
                        .values(heartbeat_at=_now())
                    )
                    db.commit()
            except Exception as exc:  # noqa: BLE001 - the next beat tries again; a lasting outage ends in `fail_lost`
                logger.warning("Could not record progress of background job %s (%s)", job_id, type(exc).__name__)
        if end_process_at_deadline and not done.is_set():
            logger.error("Background job %s passed its deadline; ending the job process", job_id)
            os._exit(1)

    thread = threading.Thread(target=beat, name="job-heartbeat", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def run_next() -> bool:
    """Claims and produces one queued job in its own session.

    Returns:
        Whether a job was found (so the caller asks again at once rather than waiting).

    Raises:
        JobStopped: The process was asked to stop; the job is back in the queue.
    """
    db = SessionLocal()
    try:
        row = _claim(db)
        if row is None:
            return False
        job_id, kind = row.id, job_kind(row.kind)
        try:
            with _alive(job_id, kind.deadline_seconds if kind is not None else _DEFAULT_DEADLINE_SECONDS):
                run_job(db, row)
        except JobStopped:
            db.rollback()
            db.execute(
                update(GeneratedReport).where(GeneratedReport.id == job_id, GeneratedReport.status == STATUS_RUNNING)
                .values(status=STATUS_QUEUED, started_at=None, heartbeat_at=None)
            )
            db.commit()
            raise
        except Exception as exc:  # noqa: BLE001 - last resort: a job must never stay `running` after its attempt
            logger.error("Background job %s crashed (%s)", job_id, type(exc).__name__)
            _fail(db, job_id, FAILURE_OTHER)
        return True
    finally:
        db.close()


@dataclass(frozen=True)
class QueueState:
    """The queue over every organisation.

    Attributes:
        waiting: Jobs waiting for a process.
        running: Jobs being prepared.
        oldest_wait_seconds: How long the first waiting job has waited; 0 when none waits.
    """

    waiting: int
    running: int
    oldest_wait_seconds: float


def can_start(db: Session) -> bool:
    """Whether some waiting job belongs to an organisation below its limit of heavy work."""
    waiting = db.scalars(
        select(GeneratedReport.organization_id).where(GeneratedReport.status == STATUS_QUEUED).distinct()
        .order_by(GeneratedReport.organization_id)
    ).all()
    return any(heavy_work.has_room(db, organization_id, lock=False) for organization_id in waiting)


def queue_state(db: Session) -> QueueState:
    """Counts the waiting and running jobs (one statement)."""
    counts = {
        status: (count, oldest) for status, count, oldest in db.execute(
            select(GeneratedReport.status, func.count(), func.min(GeneratedReport.created_at))
            .where(GeneratedReport.status.in_(_ACTIVE)).group_by(GeneratedReport.status)
            .order_by(GeneratedReport.status)
        )
    }
    waiting, oldest = counts.get(STATUS_QUEUED, (0, None))
    return QueueState(
        waiting=waiting, running=counts.get(STATUS_RUNNING, (0, None))[0],
        oldest_wait_seconds=max(0.0, (_now() - oldest).total_seconds()) if oldest else 0.0,
    )


# --- expiry ----------------------------------------------------------------------------------------------------


def expire(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """One maintenance pass: expire stored files, reap lost jobs and delete old provenance rows.

    Args:
        db: Active session.
        now: The time to judge against (UTC); defaults to the current time.

    Returns:
        Counts: `expired` (files deleted), `lost` (jobs marked failed), `purged` (provenance rows deleted).
    """
    now = now or _now()
    expired = 0
    backend = get_storage_backend()
    for row in db.scalars(  # query-order-ok: every row is processed independently
        select(GeneratedReport).where(GeneratedReport.status == STATUS_READY, GeneratedReport.expires_at <= now)
    ).all():
        try:
            if row.output_key:
                backend.delete(row.output_key)
        except Exception:  # noqa: BLE001 - leave the row `ready`; the next pass retries
            logger.exception("Could not delete the stored output of background job %s", row.id)
            continue
        _audit(db, row, "expired", None)
        _clear_output(row, STATUS_EXPIRED)
        expired += 1
    lost = fail_lost(db, now=now)
    cutoff = now - timedelta(days=get_settings().report_run_record_retention_days)
    purged = affected_rows(db.execute(
        delete(GeneratedReport).where(
            GeneratedReport.created_at < cutoff, GeneratedReport.status.notin_([*_ACTIVE, STATUS_READY])
        )
    ))
    db.commit()
    return {"expired": expired, "lost": lost, "purged": purged or 0}


def fail_lost(db: Session, *, now: datetime | None = None) -> int:
    """Marks as failed every running job whose process died or that passed its kind's deadline, and tells its requester.

    Args:
        db: Active session; commits.
        now: The time to judge against (UTC); defaults to the current time.

    Returns:
        How many jobs were given up.
    """
    now = now or _now()
    silent_before = now - HEARTBEAT_LOST
    lost = []
    for row in db.scalars(
        select(GeneratedReport).where(GeneratedReport.status == STATUS_RUNNING)
        .order_by(GeneratedReport.started_at, GeneratedReport.id).with_for_update(skip_locked=True)
    ).all():
        kind = job_kind(row.kind)
        deadline = timedelta(seconds=kind.deadline_seconds if kind is not None else _DEFAULT_DEADLINE_SECONDS)
        started = row.started_at or row.created_at
        if (row.heartbeat_at or started) >= silent_before and started >= now - deadline - _RUNNING_GRACE:
            continue
        row.status, row.finished_at, row.error = STATUS_FAILED, now, FAILURE_LOST.replace("report", _noun(row))
        lost.append(row)
    db.commit()
    for row in lost:
        _announce(db, row)
    return len(lost)


def _audit(db: Session, row: GeneratedReport, what: str, actor_id: uuid.UUID | None) -> None:
    """Records what happened to the stored file of a kind whose downloads and deletions are audited: its size, not its content."""
    kind = job_kind(row.kind)
    if kind is None or not kind.audited:
        return
    log_event(
        db, entity_type="report_run", entity_id=row.id, action=f"{kind.key}_{what}", actor_id=actor_id,
        organization_id=row.organization_id, project_id=row.project_id, detail={"bytes": row.output_size},
    )


def _clear_output(row: GeneratedReport, status: str) -> None:
    row.status = status
    row.output_key = None
    row.output_size = None


# --- the requester's view -------------------------------------------------------------------------------------


def list_for(
    db: Session, user: User, organization_id: uuid.UUID | None = None, *, limit: int = 50, active_only: bool = False,
    project_id: uuid.UUID | None = None, kinds: Sequence[str] | None = None,
) -> list[GeneratedReport]:
    """The caller's own background runs (in one organisation, or all), newest first.

    Args:
        db: Active session.
        user: The caller.
        organization_id: Restrict to this organisation, or `None` for all.
        limit: Most rows to return.
        active_only: Only runs that are waiting or being prepared (the top-bar indicator's list).
        project_id: Restrict to runs for this project, or `None` for any.
        kinds: Restrict to these kinds, or `None` for every kind.

    Returns:
        Their runs that were queued in the background (those with a job state other than `completed`).
    """
    query = select(GeneratedReport).where(GeneratedReport.requested_by == user.id, GeneratedReport.status != "completed")
    if organization_id is not None:
        query = query.where(GeneratedReport.organization_id == organization_id)
    if project_id is not None:
        query = query.where(GeneratedReport.project_id == project_id)
    if kinds is not None:
        query = query.where(GeneratedReport.kind.in_(kinds))
    if active_only:
        query = query.where(GeneratedReport.status.in_(_ACTIVE))
    return list(db.scalars(query.order_by(GeneratedReport.created_at.desc(), GeneratedReport.id).limit(limit)).all())


def get_for(db: Session, user: User, run_id: uuid.UUID) -> GeneratedReport:
    """One of the caller's own background runs.

    Raises:
        RunNotAvailableError: No such run, or it belongs to someone else (the two look the same).
    """
    row = db.get(GeneratedReport, run_id)
    if row is None or row.requested_by != user.id or row.status == "completed":
        raise RunNotAvailableError("Report not found.")
    return row


def open_output(db: Session, user: User, run_id: uuid.UUID) -> tuple[GeneratedReport, Iterator[bytes]]:
    """The stored file of one of the caller's runs, after re-checking that they may still have it.

    Args:
        db: Active session; commits the audit event of a kind whose downloads are audited.
        user: The caller.
        run_id: The run.

    Returns:
        The row and the file in pieces, so a large file is never whole in memory.

    Raises:
        RunNotAvailableError: Not the caller's, not `ready`, past its expiry, the file is gone, or the caller
            is not allowed to have it (the kind's own rule).
    """
    row = get_for(db, user, run_id)
    gone = f"This {_noun(row)} is no longer available."
    organization = db.get(Organization, row.organization_id)
    if row.status != STATUS_READY or row.output_key is None or (row.expires_at is not None and row.expires_at <= _now()):
        raise RunNotAvailableError(gone)
    if not _can_have(db, user, row, organization):
        raise RunNotAvailableError(gone)
    try:
        pieces = get_storage_backend().stream(row.output_key)
    except FileNotFoundError as exc:
        raise RunNotAvailableError(gone) from exc
    _audit(db, row, "downloaded", user.id)
    db.commit()
    db.refresh(row)
    return row, pieces


def requeue(db: Session, user: User, run_id: uuid.UUID) -> tuple[GeneratedReport, bool]:
    """Queues a fresh run of an expired or failed run's stored request (the caller commits).

    The report is looked up again as it is now: the requester's access, the layout or pack's reach and its current
    version, and the stored variable values checked against that version. Nothing of the old file is reused.

    Args:
        db: Active session.
        user: The caller (must be the run's requester).
        run_id: The expired or failed run.

    Returns:
        The new `queued` row and whether the layout or pack has a newer version than the one the old run used.

    Raises:
        RunNotAvailableError: Not the caller's run, or the report is gone or no longer reachable by the caller.
        RepeatNotNeededError: The run is waiting, being prepared or still downloadable.
        RepeatRefusedError: The stored values or format no longer fit the report's current version.
        TooManyActiveRunsError: The caller already has `MAX_ACTIVE_PER_USER` active background runs.
        StorageLimitError: The organisation has no space left under its storage limit.
    """
    old = get_for(db, user, run_id)
    if old.status not in (STATUS_EXPIRED, STATUS_FAILED):
        raise RepeatNotNeededError(f"This {_noun(old)} is already available or being prepared.")
    kind = job_kind(old.kind)
    if kind is None or not _can_have(db, user, old, db.get(Organization, old.organization_id)):
        raise RunNotAvailableError(f"You can no longer run this {_noun(old)}.")
    return kind.again(db, user, old)


def _again_report(db: Session, user: User, old: GeneratedReport) -> tuple[GeneratedReport, bool]:
    """`BackgroundJobKind.again` of a custom report (see `requeue` for the errors)."""
    organization = db.get(Organization, old.organization_id)
    assert organization is not None
    project = db.get(Project, old.project_id) if old.project_id else None
    params = old.params or {}
    include_children = bool(params.get("include_children"))
    layout = db.get(ReportLayout, old.layout_id)
    if layout is None or (old.scope == SCOPE_PROJECT and project is None):
        raise RunNotAvailableError("This report no longer exists.")
    if project is not None:
        scoped = report_layout_scope.reachable_layout(db, project, layout.id)
        if scoped is None or scoped.hidden:
            raise RunNotAvailableError("This report is no longer available for this project.")
    elif layout.organization_id != organization.id or layout.project_id is not None:
        raise RunNotAvailableError("This report no longer exists.")
    version = report_layouts.get_version(db, layout.id, layout.current_version)
    assert version is not None  # a layout always has its current version
    if old.format not in custom_report_run.available_formats(layout.family, version.tree):
        raise RepeatRefusedError(f"The layout can no longer be produced as {old.format.upper()}. Run it again from the Reports dialog.")
    try:
        values = resolve_values(version.tree.get("variables"), params.get("variables"), today=effective_today())
    except VariableValueError as exc:
        raise RepeatRefusedError("The values this report was run with no longer fit the layout. Run it again from the Reports dialog.") from exc
    try:
        row = enqueue(
            db, user, organization=organization, project=project, layout=layout, version=version, fmt=old.format,
            include_children=include_children, requested_project_ids=_requested_projects(params), variables=values,
        )
    except custom_report_run.RunScopeError as exc:
        raise RepeatRefusedError(f"{exc} Run it again from the Reports dialog.") from exc
    return row, version.version != old.layout_version


def _again_pack(db: Session, user: User, old: GeneratedReport) -> tuple[GeneratedReport, bool]:
    """`BackgroundJobKind.again` of a report pack (see `requeue` for the errors)."""
    organization = db.get(Organization, old.organization_id)
    assert organization is not None
    project = db.get(Project, old.project_id) if old.project_id else None
    params = old.params
    pack = db.get(ReportPack, uuid.UUID(params["pack_id"]))
    if pack is None or (old.scope == SCOPE_PROJECT and project is None):
        raise RunNotAvailableError("This report no longer exists.")
    if project is not None:
        scoped = report_pack_scope.reachable_pack(db, project, pack.id)
        if scoped is None or scoped.hidden:
            raise RunNotAvailableError("This report is no longer available for this project.")
    elif pack.organization_id != organization.id or pack.project_id is not None:
        raise RunNotAvailableError("This report no longer exists.")
    version = report_packs.current_version(db, pack)
    set_id = uuid.UUID(params["variable_set_id"]) if params.get("variable_set_id") else None
    try:
        report_pack_run.check_request(db, pack, version, project, params.get("variables"), set_id)
    except (report_pack_run.UnknownSetError, VariableValueError) as exc:
        raise RepeatRefusedError("The values this report was run with no longer fit the pack. Run it again from the Reports dialog.") from exc
    row = enqueue_pack(
        db, user, organization=organization, project=project, pack=pack, version=version,
        include_children=bool(params.get("include_children")), requested_project_ids=_requested_projects(params),
        variables=params.get("variables"), variable_set_id=set_id,
    )
    return row, version.version != old.layout_version


def delete_output(db: Session, user: User, run_id: uuid.UUID) -> GeneratedReport:
    """Deletes the stored file of one of the caller's runs now (the row stays as provenance, `expired`).

    A queued run is cancelled instead (marked `failed` as cancelled); a running one cannot be stopped.

    Raises:
        RunNotAvailableError: Not the caller's run.
        ValueError: The run is being produced and cannot be removed yet.
    """
    row = get_for(db, user, run_id)
    if row.status == STATUS_RUNNING:
        raise ValueError(f"This {_noun(row)} is being prepared and cannot be removed yet.")
    if row.status == STATUS_QUEUED:
        row.status, row.finished_at, row.error = STATUS_FAILED, _now(), "Cancelled."
    elif row.status == STATUS_READY:
        if row.output_key:
            get_storage_backend().delete(row.output_key)
        _clear_output(row, STATUS_EXPIRED)
        row.expires_at = _now()
    log_event(
        db, entity_type="report_run", entity_id=row.id, action="report_run_output_deleted", actor_id=user.id,
        organization_id=row.organization_id, project_id=row.project_id,
    )
    db.commit()
    return row


KINDS = (
    BackgroundJobKind(
        key=KIND_REPORT, noun="report", run=_run_report, may_access=_reads_reports, again=_again_report,
        deadline_seconds=ASYNC_TIMEOUT_SECONDS, max_output_bytes=MAX_OUTPUT_BYTES, too_large=FAILURE_OUTPUT,
    ),
    BackgroundJobKind(
        key=KIND_PACK, noun="report", run=_run_pack, may_access=_reads_reports, again=_again_pack,
        # A pack may spend its own bound between entries and then one entry's full timeout.
        deadline_seconds=report_pack_run.ASYNC_MAX_PACK_SECONDS + ASYNC_TIMEOUT_SECONDS,
        max_output_bytes=report_pack_run.ASYNC_MAX_ZIP_BYTES, too_large=FAILURE_OUTPUT,
    ),
)
