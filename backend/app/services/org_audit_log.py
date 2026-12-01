"""
Module: services.org_audit_log

The organisation audit log: the organisation's own configuration and control events, read, filtered and exported as CSV.

Responsibilities:
- Decide what belongs to the log: an event of the organisation that names no project, and an organisation control that
  names one (`audit_events.organization_control`: an exemption, a profile choice, a hidden default, access a
  requirement gives).
- Filter by time, record type, action and actor (a person or an organisation group), page in the order of any shown
  column, and report the types and actions present for the filters.
- Write the filtered log as formula-guarded CSV and record one export event with counts and filter names.

Design decisions:
- Project record activity is never part of this log: it stays in each project's change log, read by the people who may
  open the project. Projects are only deleted with their organisation, so an event cannot lose its project and appear
  here.
- A reader sees organisation-only values (an exemption's reason); secrets are removed from `detail` on the way out.
- The CSV follows the record exports' personal-data rule (`services.record_policy`): without it the person column is
  left out and addresses and names in `detail` are removed.
- Times are UTC ISO 8601 instants, never converted on the server.
- It names no module: any module's organisation event is listed by the same two conditions.

Dependencies: `models.audit`, `services.audit`, `services.principals`, `services.record_policy`, `services.csv_safety`.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models.audit import AuditEvent
from app.models.enums import PrincipalType
from app.models.organization import Organization, OrgGroup
from app.models.project import Project
from app.models.user import User
from app.schemas.audit import OrgAuditEntryOut
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.services.audit import ORGANIZATION_ONLY_KEY, log_event, scrub_secrets
from app.services.principals import UNKNOWN_USER_LABEL, principal_labels, principal_member_ids
from app.services.record_policy import tag_decisions
from app.services.record_tables import write_cell

SortKey = Literal["time", "type", "action", "subject", "project", "person"]

#: Most entries one export holds; a larger result is refused and the caller narrows the filters.
MAX_EXPORT_ROWS = 50000
EXPORT_ACTION = "audit_log_exported"
PERSONAL_DATA_NOTE = (
    "The Person column and names or addresses in the details are left out, by your organisation's policy or because "
    "you do not hold the permission to export personal data."
)
REMOVED_VALUE = "[personal data]"

_PERSONAL_KEY = re.compile(r"email|display_name|full_name|actor_name|ip_address|recipient", re.IGNORECASE)
_ADDRESS = re.compile(r"[^\s@,;<>\"']+@[^\s@,;<>\"']+\.[A-Za-z]{2,}")
_COLUMNS = ["Time (UTC)", "Type", "Action", "Subject", "Project", "Record identifier", "Before", "After", "Details"]


@dataclass(frozen=True)
class AuditLogFilter:
    """The narrowing of one read of the log.

    Attributes:
        since / until: Optional inclusive time range, as UTC instants.
        entity_types: Only events about these record types; empty for every type.
        actions: Only these actions; empty for every action.
        actor_ids: Only events by these users; `None` means any actor, and an empty set matches nothing (a group with no
            members).
    """

    since: datetime | None = None
    until: datetime | None = None
    entity_types: frozenset[str] = frozenset()
    actions: frozenset[str] = frozenset()
    actor_ids: frozenset[uuid.UUID] | None = None


def _actor_refs(db: Session, organization: Organization, actors: Sequence[str]) -> list[PrincipalRef]:
    """The people and organisation groups a filter names.

    Raises:
        HTTPException: 422 for a malformed value, a project group or a group of another organisation.
    """
    refs: list[PrincipalRef] = []
    for actor in actors:
        kind, _, raw = actor.partition(":")
        try:
            ref = PrincipalRef(type=PrincipalType(kind), id=uuid.UUID(raw))
        except ValueError:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A person is `user:<id>` or `org_group:<id>`.") from None
        if ref.type is PrincipalType.PROJECT_GROUP:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The organisation audit log takes no project group.")
        if ref.type is PrincipalType.ORG_GROUP:
            group = db.get(OrgGroup, ref.id)
            if group is None or group.organization_id != organization.id:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The group does not belong to this organisation.")
        refs.append(ref)
    return refs


def build_filter(
    db: Session, organization: Organization, *, since: datetime | None, until: datetime | None,
    entity_types: Sequence[str], actions: Sequence[str], actors: Sequence[str],
) -> AuditLogFilter:
    """Turns the request's parameters into a filter.

    Raises:
        HTTPException: 422 for a malformed person or a group of another organisation.
    """
    actor_ids: frozenset[uuid.UUID] | None = None
    if actors:
        found: set[uuid.UUID] = set()
        for ref in _actor_refs(db, organization, actors):
            found |= principal_member_ids(db, ref)
        actor_ids = frozenset(found)
    return AuditLogFilter(
        since=since, until=until, entity_types=frozenset(entity_types), actions=frozenset(actions), actor_ids=actor_ids,
    )


def _belongs(organization_id: uuid.UUID) -> ColumnElement[bool]:
    """Whether an event is part of the organisation's log."""
    return and_(
        AuditEvent.organization_id == organization_id,
        or_(AuditEvent.project_id.is_(None), AuditEvent.organization_control),
    )


def _query(organization_id: uuid.UUID, flt: AuditLogFilter) -> Select[tuple[AuditEvent]]:
    query = select(AuditEvent).where(_belongs(organization_id))
    if flt.since is not None:
        query = query.where(AuditEvent.created_at >= flt.since)
    if flt.until is not None:
        query = query.where(AuditEvent.created_at <= flt.until)
    if flt.entity_types:
        query = query.where(AuditEvent.entity_type.in_(flt.entity_types))
    if flt.actions:
        query = query.where(AuditEvent.action.in_(flt.actions))
    if flt.actor_ids is not None:
        query = query.where(AuditEvent.actor_id.in_(flt.actor_ids))
    return query


def _ordering(sort: SortKey, descending: bool) -> tuple[ColumnElement[Any], ...]:
    """The order of a page: the chosen column (an event with no value last), then newest first, then the id."""
    key: ColumnElement[Any] | InstrumentedAttribute[Any]
    if sort == "type":
        key = AuditEvent.entity_type
    elif sort == "action":
        key = AuditEvent.action
    elif sort == "subject":
        key = func.lower(func.coalesce(
            AuditEvent.detail["name"].astext, AuditEvent.detail["after"]["name"].astext,
            AuditEvent.detail["before"]["name"].astext, AuditEvent.detail["after"]["group_name"].astext,
            AuditEvent.detail["before"]["group_name"].astext,
        ))
    elif sort == "project":
        key = func.lower(select(Project.name).where(Project.id == AuditEvent.project_id).scalar_subquery())
    elif sort == "person":
        key = func.lower(select(User.display_name).where(User.id == AuditEvent.actor_id).scalar_subquery())
    else:
        time = AuditEvent.created_at
        return (time.desc(), AuditEvent.id.desc()) if descending else (time.asc(), AuditEvent.id.asc())
    chosen = key.desc() if descending else key.asc()
    return chosen.nulls_last(), AuditEvent.created_at.desc(), AuditEvent.id.desc()


def _subject(detail: dict[str, Any]) -> str | None:
    """The name of what changed, where the event records one."""
    for source in (detail, detail.get("after"), detail.get("before")):
        if isinstance(source, dict):
            for key in ("name", "group_name", "workflow_name", "forward_name"):
                value = source.get(key)
                if isinstance(value, str) and value:
                    return value
    return None


def _shown_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    """`detail` as a reader of this log sees it: organisation-only values beside the rest, secrets removed."""
    shown = dict(scrub_secrets(detail or {}))
    only = shown.pop(ORGANIZATION_ONLY_KEY, None)
    if isinstance(only, dict):
        shown.update(only)
    return shown


def page(
    db: Session, organization: Organization, flt: AuditLogFilter, *, limit: int, offset: int = 0, sort: SortKey = "time",
    descending: bool = True,
) -> tuple[list[OrgAuditEntryOut], int]:
    """One page of the log and how many events match.

    Args:
        db: Active session (read only).
        organization: The organisation.
        flt: The narrowing.
        limit: Entries to return.
        offset: Entries to skip.
        sort: The column that orders the page.
        descending: Whether the order is reversed; the default is newest first.

    Returns:
        `(entries, total)`; `total` counts every matching event.
    """
    query = _query(organization.id, flt)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    events = list(db.scalars(query.order_by(*_ordering(sort, descending)).limit(limit).offset(offset)))
    actor_ids = {e.actor_id for e in events if e.actor_id is not None}
    names = (
        dict(db.execute(select(User.id, User.display_name).where(User.id.in_(actor_ids))).tuples().all())
        if actor_ids else {}
    )
    project_ids = {e.project_id for e in events if e.project_id is not None}
    projects = (
        dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).tuples().all())
        if project_ids else {}
    )
    entries = []
    for event in events:
        detail = _shown_detail(event.detail)
        entries.append(OrgAuditEntryOut(
            id=event.id, timestamp=event.created_at, entity_type=event.entity_type, entity_id=event.entity_id,
            action=event.action, actor_id=event.actor_id,
            actor_display_name=None if event.actor_id is None else names.get(event.actor_id, UNKNOWN_USER_LABEL),
            project_id=event.project_id, project_name=None if event.project_id is None else projects.get(event.project_id),
            subject=_subject(detail), detail=detail,
        ))
    return entries, total


def facets(db: Session, organization: Organization) -> tuple[list[str], list[str], int]:
    """The record types and actions the organisation's log holds, sorted, and how many events it holds."""
    belongs = _belongs(organization.id)
    types = sorted(db.scalars(select(AuditEvent.entity_type).where(belongs).distinct()))
    actions = sorted(db.scalars(select(AuditEvent.action).where(belongs).distinct()))
    total = db.scalar(select(func.count()).select_from(AuditEvent).where(belongs)) or 0
    return types, actions, total


def named_actors(db: Session, organization: Organization, actors: Sequence[str]) -> list[PrincipalOut]:
    """The people and groups of a filter, named for display. A person who neither belongs to the organisation nor
    appears in its log is not named."""
    refs = _actor_refs(db, organization, actors)
    people = {ref.id for ref in refs if ref.type is PrincipalType.USER}
    if people:
        people &= set(db.scalars(
            select(AuditEvent.actor_id).where(_belongs(organization.id), AuditEvent.actor_id.in_(people)).distinct()
        ))
    labels = principal_labels(db, [r for r in refs if r.type is not PrincipalType.USER or r.id in people])
    return [
        labels.get((ref.type.value, ref.id))
        or PrincipalOut(type=ref.type, id=ref.id, label=UNKNOWN_USER_LABEL, exists=False)
        for ref in refs
    ]


def _without_personal(value: Any) -> Any:
    """`value` without names and addresses."""
    if isinstance(value, dict):
        return {k: REMOVED_VALUE if _PERSONAL_KEY.search(str(k)) and v else _without_personal(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_personal(v) for v in value]
    if isinstance(value, str):
        return _ADDRESS.sub(REMOVED_VALUE, value)
    return value


def _json(value: Any) -> str:
    return "" if value is None or value == {} else json.dumps(value, ensure_ascii=False, sort_keys=True)


def export_csv(
    db: Session, user: User, organization: Organization, flt: AuditLogFilter, *, filter_keys: Sequence[str],
    sort: SortKey = "time", descending: bool = True,
) -> bytes:
    """The filtered log as UTF-8 CSV with a byte-order mark, every cell formula-guarded, after recording one export
    event (counts and filter names, never entries). The caller commits nothing else: this commits the event.

    Raises:
        HTTPException: 413 when more events match than one file holds.
    """
    entries, total = page(db, organization, flt, limit=MAX_EXPORT_ROWS, sort=sort, descending=descending)
    if total > MAX_EXPORT_ROWS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"The log has {total} matching entries, more than one file holds. Narrow the filters.",
        )
    personal = tag_decisions(db, user, organization.id)["personal"].allowed
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = [*_COLUMNS, *(["Person"] if personal else [])]
    writer.writerow([write_cell(column) for column in columns])
    for entry in entries:
        detail = dict(entry.detail if personal else _without_personal(entry.detail))
        before, after = detail.pop("before", None), detail.pop("after", None)
        subject = entry.subject or ""
        row = [
            entry.timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"), entry.entity_type, entry.action,
            subject if personal else str(_without_personal(subject)), entry.project_name or "", entry.entity_id,
            _json(before), _json(after), _json(detail),
        ]
        if personal:
            row.append(entry.actor_display_name or "")
        writer.writerow([write_cell(cell) for cell in row])
    log_event(
        db, entity_type="organization", entity_id=organization.id, action=EXPORT_ACTION, actor_id=user.id,
        organization_id=organization.id,
        detail={
            "format": "csv", "rows": len(entries), "columns": len(columns), "filters": sorted(filter_keys),
            "omitted_sensitivity": [] if personal else ["personal"],
        },
    )
    db.commit()
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
