"""
Module: services.group_history

Reads and exports the change history of groups: one group (an organisation group or a project group) or every group of
an organisation, including groups that no longer exist.

Responsibilities:
- Build the query over the audit events a group's history is made of (`services.group_audit` names them), filtered by
  time, kind of change and person (the person who made the change or the one it names).
- Turn events, written in the current or an earlier detail shape, into `GroupHistoryEntryOut` with the people and groups
  named when read.
- Write the filtered history as formula-guarded CSV and record one export event with counts and filter names.

Design decisions:
- History is the audit trail read through a filter, not a second store: nothing is copied, so the history and the
  project History page read the same events.
- Events hold identifiers only; names are resolved here, so a person who has been erased is named as the placeholder and
  not by a new entry. A deleted group is named by the last name an event recorded.
- Times are UTC ISO 8601 instants, never converted on the server. The retention period is the audit trail's.
- The CSV follows the record exports' personal-data rule (`services.record_policy`): without it the person columns are
  left out.
- Summary events written by directory provisioning (`SUMMARY_ACTIONS`) carry no change of their own and are not listed.

Dependencies: `models.audit`, `services.group_audit`, `services.principals`, `services.record_policy`,
`services.csv_safety`.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.organization import OrgGroup, UserOrgRole
from app.models.project import Project, ProjectGroup
from app.models.user import User
from app.schemas.group_history import GroupHistoryEntryOut
from app.schemas.principal import PrincipalOut
from app.services.audit import log_event, scrub_secrets
from app.services.group_audit import (
    CATEGORIES,
    GROUP_ENTITY_TYPES,
    MANAGED_ACCESS_ENTITY_TYPE,
    ORG_GROUP_ENTITY_TYPES,
    PROJECT_GROUP_ENTITY_TYPES,
    SUMMARY_ACTIONS,
    GroupKind,
    actions_of,
    category_of,
    member_ref,
)
from app.services.group_managers import PROJECT_ROLE_LABEL, module_role_label
from app.services.principals import principal_labels
from app.services.record_policy import tag_decisions
from app.services.record_tables import write_cell

#: Most entries one export holds; a larger result is refused and the caller narrows the filters.
MAX_EXPORT_ROWS = 50000
EXPORT_ACTION = "group_history_exported"
_COLUMNS = ["Time (UTC)", "Group", "Group type", "Kind", "Change", "Source", "Project", "Role", "Before", "After"]

#: The change an audit action stands for, where the recorded action is an earlier or provisioning-specific name.
_CHANGE_OF_ACTION: dict[str, str] = {
    "scim_created": "created", "scim_deleted": "deleted", "nested_group_added": "member_added",
    "idp_sync_updated": "settings_changed", "granted": "role_granted", "revoked": "role_revoked",
    "withdrawn": "role_revoked", "inherited_access_materialized": "role_granted",
}


@dataclass(frozen=True)
class HistoryScope:
    """What a history is read over.

    Attributes:
        organization_id: The organisation.
        kind: The kind of the one group read, or `None` for every group of the organisation.
        group_id: The one group read, or `None` for every group of the organisation.
    """

    organization_id: UUID
    kind: GroupKind | None = None
    group_id: UUID | None = None


@dataclass(frozen=True)
class HistoryFilter:
    """The narrowing of one read.

    Attributes:
        since / until: Optional inclusive time range, as UTC instants.
        categories: Only these kinds of change (`group_audit.CATEGORIES`); empty for every kind.
        person_ids: Only changes made by, or naming, one of these people; empty for anyone.
    """

    since: datetime | None = None
    until: datetime | None = None
    categories: frozenset[str] = frozenset()
    person_ids: frozenset[UUID] = frozenset()


def build_filter(
    *, since: datetime | None, until: datetime | None, categories: Sequence[str], people: Sequence[UUID],
) -> HistoryFilter:
    """Turns the request's parameters into a filter.

    Raises:
        HTTPException: 422 for a kind that is not one of `group_audit.CATEGORIES`.
    """
    unknown = sorted(set(categories) - set(CATEGORIES))
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown kind: {', '.join(unknown)}.")
    return HistoryFilter(since=since, until=until, categories=frozenset(categories), person_ids=frozenset(people))


def _scope_clause(scope: HistoryScope) -> ColumnElement[bool]:
    """The events of the one group, or of every group of the organisation (its own, and those of its projects)."""
    if scope.group_id is not None and scope.kind is not None:
        types = ORG_GROUP_ENTITY_TYPES if scope.kind == "org_group" else PROJECT_GROUP_ENTITY_TYPES
        return and_(AuditEvent.entity_type.in_(types), AuditEvent.entity_id == str(scope.group_id))
    projects = select(Project.id).where(Project.organization_id == scope.organization_id)
    return and_(
        AuditEvent.entity_type.in_(GROUP_ENTITY_TYPES),
        or_(AuditEvent.organization_id == scope.organization_id, AuditEvent.project_id.in_(projects)),
    )


def _query(scope: HistoryScope, flt: HistoryFilter) -> Select[tuple[AuditEvent]]:
    query = select(AuditEvent).where(_scope_clause(scope), AuditEvent.action.not_in(SUMMARY_ACTIONS))
    if flt.since is not None:
        query = query.where(AuditEvent.created_at >= flt.since)
    if flt.until is not None:
        query = query.where(AuditEvent.created_at <= flt.until)
    if flt.categories:
        query = query.where(AuditEvent.action.in_(actions_of(set(flt.categories))))
    if flt.person_ids:
        ids = [str(i) for i in flt.person_ids]
        query = query.where(or_(
            AuditEvent.actor_id.in_(flt.person_ids),
            *(AuditEvent.detail[key].astext.in_(ids) for key in ("member_id", "manager_id", "user_id")),
        ))
    return query


def _detail_name(detail: dict[str, Any]) -> str | None:
    """The group name an event records, in any of the shapes events have used."""
    for source in (detail, detail.get("after"), detail.get("before")):
        if isinstance(source, dict):
            for key in ("group_name", "name"):
                value = source.get(key)
                if isinstance(value, str) and value:
                    return value
    return None


def _change_of(event: AuditEvent) -> str:
    return _CHANGE_OF_ACTION.get(event.action, event.action)


def _source_of(event: AuditEvent, detail: dict[str, Any]) -> str:
    """How a change came about: recorded since every path went through one writer, derived for an earlier event."""
    recorded = detail.get("source")
    if isinstance(recorded, str):
        return recorded
    if event.entity_type == MANAGED_ACCESS_ENTITY_TYPE:
        return "system"
    return "directory" if event.action.startswith("scim_") else "manual"


def _kind_of(event: AuditEvent, detail: dict[str, Any]) -> GroupKind:
    """The kind of the group an event is about."""
    if event.entity_type == MANAGED_ACCESS_ENTITY_TYPE:
        return "project_group" if detail.get("group_type") == "project_group" else "org_group"
    return "project_group" if event.entity_type == "project_group" else "org_group"


def _role_of(event: AuditEvent, detail: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """`(kind, key, label)` of the role a change names, or `None`s."""
    if event.entity_type == MANAGED_ACCESS_ENTITY_TYPE:
        kind, key = str(detail.get("kind") or ""), str(detail.get("role_key") or "")
    elif isinstance(detail.get("module_key"), str) and isinstance(detail.get("role_key"), str):
        kind, key = "module", f"{detail['module_key']}:{detail['role_key']}"
    elif "custom_role_id" in detail or "custom_role_name" in detail:
        kind, key = "custom", str(detail.get("custom_role_name") or detail.get("custom_role_id") or "")
    elif isinstance(detail.get("role"), str):
        kind, key = "project", detail["role"]
    elif event.action in ("granted", "revoked", "inherited_access_materialized") and event.entity_type == "org_group_project_role":
        created = detail.get("created")
        role = created[0].get("role") if isinstance(created, list) and created and isinstance(created[0], dict) else None
        kind, key = ("project", str(role)) if role else ("", "")
    else:
        return None, None, None
    if not key:
        return None, None, None
    if kind == "project":
        return kind, key, PROJECT_ROLE_LABEL.get(key, key)
    if kind == "module":
        module_key, _, role_key = key.partition(":")
        return kind, key, module_role_label(module_key, role_key)
    return kind or None, key, str(detail.get("custom_role_name") or key)


def _before_after(event: AuditEvent, detail: dict[str, Any]) -> tuple[Any, Any]:
    """The values before and after a change; an earlier rename or role event is mapped to the same shape."""
    before, after = detail.get("before"), detail.get("after")
    if event.action == "renamed" and before is None and after is None:
        return {"name": detail.get("from")}, {"name": detail.get("to")}
    return before, after


def _members(db: Session, events: list[AuditEvent]) -> dict[uuid.UUID, tuple[str, UUID]]:
    """The member each event names, resolving an earlier removal that recorded only an id to a person or a group."""
    named: dict[uuid.UUID, tuple[str, UUID]] = {}
    unknown: dict[uuid.UUID, UUID] = {}
    for event in events:
        ref = member_ref(event.detail)
        if ref is None:
            continue
        if ref[0] == "unknown":
            unknown[event.id] = ref[1]
        else:
            named[event.id] = ref
    if unknown:
        ids = set(unknown.values())
        users = set(db.scalars(select(User.id).where(User.id.in_(ids))))
        org_groups = set(db.scalars(select(OrgGroup.id).where(OrgGroup.id.in_(ids))))
        project_groups = set(db.scalars(select(ProjectGroup.id).where(ProjectGroup.id.in_(ids))))
        for event_id, member_id in unknown.items():
            kind = (
                "user" if member_id in users else "org_group" if member_id in org_groups
                else "project_group" if member_id in project_groups else None
            )
            if kind is not None:
                named[event_id] = (kind, member_id)
    return named


def page(
    db: Session, scope: HistoryScope, flt: HistoryFilter, *, limit: int, offset: int = 0, descending: bool = True,
) -> tuple[list[GroupHistoryEntryOut], int]:
    """One page of a history and how many events match.

    Args:
        db: Active session (read only).
        scope: The group, or the organisation's groups.
        flt: The narrowing.
        limit: Entries to return.
        offset: Entries to skip.
        descending: `True` (the default) for newest first.

    Returns:
        `(entries, total)`; `total` counts every matching event.
    """
    query = _query(scope, flt)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    time = AuditEvent.created_at
    ordering = (time.desc(), AuditEvent.id.desc()) if descending else (time.asc(), AuditEvent.id.asc())
    events = list(db.scalars(query.order_by(*ordering).limit(limit).offset(offset)))
    return _entries(db, events), total


def named_people(db: Session, organization_id: UUID, people: Sequence[UUID]) -> list[PrincipalOut]:
    """The people of a filter named for display; a person who holds no role in the organisation is left out.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        people: User ids.

    Returns:
        One entry per person of the organisation, in the order given.
    """
    if not people:
        return []
    members = set(db.scalars(
        select(UserOrgRole.user_id).where(UserOrgRole.organization_id == organization_id, UserOrgRole.user_id.in_(people))
    ))
    wanted = [person for person in people if person in members]
    labels = principal_labels(db, [("user", person) for person in wanted])
    return [labels[("user", person)] for person in wanted]


def _entries(db: Session, events: list[AuditEvent]) -> list[GroupHistoryEntryOut]:
    """The events as entries, naming people, groups and projects in bulk."""
    members = _members(db, events)
    details = {e.id: dict(scrub_secrets(e.detail or {})) for e in events}
    group_ids = {e.entity_id for e in events}
    group_uuids = {UUID(i) for i in group_ids if _is_uuid(i)}
    org_names = dict(db.execute(select(OrgGroup.id, OrgGroup.name).where(OrgGroup.id.in_(group_uuids))).tuples().all()) if group_uuids else {}
    project_group_rows = (
        db.execute(select(ProjectGroup.id, ProjectGroup.name, ProjectGroup.project_id).where(ProjectGroup.id.in_(group_uuids))).tuples().all()
        if group_uuids else []
    )
    project_names_of_group = {gid: (name, pid) for gid, name, pid in project_group_rows}
    sources = {event_id: ref[1] for event_id, ref in members.items() if ref[0] == "source_project"}
    project_ids = (
        {e.project_id for e in events if e.project_id is not None}
        | {pid for _, pid in project_names_of_group.values()} | set(sources.values())
    )
    projects = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).tuples().all()) if project_ids else {}
    labels = principal_labels(db, [
        *(("user", e.actor_id) for e in events if e.actor_id is not None),
        *(ref for event_id, ref in members.items() if event_id not in sources),
    ])
    last_names: dict[str, str] = {}
    for event in sorted(events, key=lambda e: (e.created_at, str(e.id))):
        recorded = _detail_name(details[event.id])
        if recorded:
            last_names[event.entity_id] = recorded
    entries = []
    for event in events:
        detail = details[event.id]
        kind = _kind_of(event, detail)
        group_id = UUID(event.entity_id) if _is_uuid(event.entity_id) else event.id
        exists = group_id in org_names or group_id in project_names_of_group
        current = org_names.get(group_id) or (project_names_of_group[group_id][0] if group_id in project_names_of_group else None)
        project_id = event.project_id or (project_names_of_group[group_id][1] if group_id in project_names_of_group else None)
        before, after = _before_after(event, detail)
        role_kind, role_key, role_label = _role_of(event, detail)
        member = members.get(event.id)
        entries.append(GroupHistoryEntryOut(
            id=event.id, timestamp=event.created_at, group_kind=kind, group_id=group_id,
            group_name=current or last_names.get(event.entity_id), group_exists=exists,
            project_id=project_id, project_name=projects.get(project_id) if project_id else None,
            change=_change_of(event), category=category_of(event.action), source=_source_of(event, detail),
            actor=labels.get(("user", event.actor_id)) if event.actor_id is not None else None,
            member=labels.get((member[0], member[1])) if member and event.id not in sources else None,
            member_project_name=projects.get(sources[event.id]) if event.id in sources else None,
            role_kind=role_kind, role_key=role_key, role_label=role_label, before=before, after=after,
        ))
    return entries


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _json(value: Any) -> str:
    return "" if value is None or value == {} else json.dumps(value, ensure_ascii=False, sort_keys=True)


def export_csv(
    db: Session, user: User, scope: HistoryScope, flt: HistoryFilter, *, filter_keys: Sequence[str],
    descending: bool = True,
) -> bytes:
    """The filtered history as UTF-8 CSV with a byte-order mark, every cell formula-guarded, after recording one export
    event (counts and filter names, never entries). This commits the event.

    Args:
        db: Active session.
        user: The person exporting.
        scope: The group, or the organisation's groups.
        flt: The narrowing.
        filter_keys: The names of the filters in use, for the event.
        descending: Whether the order is newest first.

    Returns:
        The file.

    Raises:
        HTTPException: 413 when more events match than one file holds.
    """
    entries, total = page(db, scope, flt, limit=MAX_EXPORT_ROWS, descending=descending)
    if total > MAX_EXPORT_ROWS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"The history has {total} matching entries, more than one file holds. Narrow the filters.",
        )
    personal = tag_decisions(db, user, scope.organization_id)["personal"].allowed
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = [*_COLUMNS, *(["Changed by", "Person or group named"] if personal else [])]
    writer.writerow([write_cell(column) for column in columns])
    for entry in entries:
        row = [
            entry.timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"), entry.group_name or "",
            entry.group_kind, entry.category, entry.change, entry.source, entry.project_name or "", entry.role_label or "",
            _json(entry.before), _json(entry.after),
        ]
        if personal:
            row += [entry.actor.label if entry.actor else "", entry.member.label if entry.member else ""]
        writer.writerow([write_cell(cell) for cell in row])
    log_event(
        db, entity_type="organization", entity_id=scope.organization_id, action=EXPORT_ACTION, actor_id=user.id,
        organization_id=scope.organization_id,
        detail={
            "format": "csv", "rows": len(entries), "columns": len(columns), "filters": sorted(filter_keys),
            "group_id": str(scope.group_id) if scope.group_id else None,
            "omitted_sensitivity": [] if personal else ["personal"],
        },
    )
    db.commit()
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")

