"""
Module: services.record_staleness

Stale records: a record in a working state (draft or under review) that nobody has touched for the days its policy sets is
reminded about, and may then be abandoned automatically.

Responsibilities:
- `last_activity`: the instant of each record's last activity by a person, read in bulk (a few statements per type and
  project, not per record).
- `run_sweep`: the daily sweep over every organisation, project and record type with a policy: sends the reminder once per
  period of inactivity, then abandons the record when the policy asks and the reminder has had its day.
- `confirm_still_needed`: a person says the record is still wanted, which is activity.
- `stale_state`: what the record page shows (days idle, when it is reminded about and abandoned, who may confirm).

Design decisions:
- Activity is a person's change to the record: an edit, a new version, a move, a tag, a comment, a link made or removed, an
  attachment or an explicit "Still needed". It leaves out the organisation's system user (the sweep's own reminder comment and
  audit events), events with no actor (migrations, schedulers) and merely opening the record. The record's own `updated_at`
  counts too, so a type whose edits write no audit event still resets the clock.
- Candidates come from each type's search provider (id, project, status, `updated_at`), so no type needs stale code of its
  own; a record whose `updated_at` is newer than the threshold is never read further.
- A reminder is sent once per period of inactivity: the row stores the instant of the activity it answered, and a later
  activity re-arms it. An automatic abandon needs a reminder for the same activity sent at least a day earlier, so a policy
  switched on late reminds first and abandons a day or more after.
- Thresholds are whole days measured on UTC instants, never the caller's date: the last activity is a past instant.
- The sweep acts as the organisation's system user (`services.system_actor`) and passes the policy as the authority, so a
  type's own rights guard is not asked; the type's own move, version, audit and approval-state rules still run. Each record
  is handled in a savepoint, so one refusal (a Workflow revision draft) leaves the others untouched.
- Reminders go to the record's owners (users and groups, by effective membership), else its creator, else the project's
  managers (or the organisation's administrators), plus the approvers of a record under review; a person is told only about
  a record they may open.

Dependencies: `services.stale_policy`, `services.withdrawal`, `services.record_notices`, `services.system_actor`,
`services.notifications`, `modules.registry`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import String, cast, func, literal, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.enums import OrgRole
from app.models.notification import NotificationType
from app.models.organization import Organization, UserOrgRole
from app.models.project import Project
from app.models.record_comment import RecordComment
from app.models.stale_policy import RecordStaleReminder
from app.models.user import User
from app.modules.registry import (
    STATE_KIND_UNDER_REVIEW,
    ArtefactSearchProvider,
    LifecycleDefinition,
    get_lifecycles,
    get_not_abandonable_types,
    get_search_providers,
    is_module_enabled,
    is_module_enabled_for_project,
    working_states,
)
from app.services import notifications
from app.services import withdrawal as svc
from app.services.audit import log_event
from app.services.codes import qualified_label
from app.services.end_reasons import REASON_INACTIVE
from app.services.lifecycles import validated_type
from app.services.principals import principal_recipients, principal_ref
from app.services.rbac import get_effective_project_managers
from app.services.record_notices import (
    Place,
    active_users,
    approvers_awaiting,
    owner_refs,
    place_of_row,
    readable,
)
from app.services.stale_policy import RuleSet, StaleThresholds, resolve_thresholds, sources_for
from app.services.system_actor import system_user, system_user_ids
from app.services.withdrawal import EndRequest, abandon

logger = logging.getLogger(__name__)

AUDIT_REMINDED = "stale_reminded"
AUDIT_STILL_NEEDED = "still_needed"
#: The audit entity type of the generic link events, whose detail names both ends.
_LINK_EVENT = "artefact_link"
#: The days after a reminder before an automatic abandon may follow it.
MIN_DAYS_AFTER_REMINDER = 1
#: The most record ids sent to one `IN` list.
_CHUNK = 500


@dataclass(frozen=True)
class Candidate:
    """A record in a working state that a type's search provider listed.

    Attributes:
        artefact_type: The registered record type.
        record_id: The record.
        project_id: The owning project, `None` for a record the organisation owns.
        organization_id: The owning organisation.
        code / title: What names the record.
        status: The record's state.
        updated_at: The record's own last-change instant (UTC).
    """

    artefact_type: str
    record_id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID
    code: str
    title: str
    status: str
    updated_at: datetime


@dataclass
class SweepResult:
    """What one sweep did.

    Attributes:
        reminded: Records a reminder was sent for.
        abandoned: Records abandoned automatically.
        skipped: Records a policy named that could not be handled (an abandon the type refused, or an error).
    """

    reminded: int = 0
    abandoned: int = 0
    skipped: int = 0


@dataclass(frozen=True)
class StaleState:
    """A record's standing under its stale policy, for its page.

    Attributes:
        last_activity_at: The instant of the last activity (UTC).
        idle_days: Whole days since then.
        remind_after_days / abandon_after_days: The thresholds in force.
        remind_at: When the reminder falls due (UTC), the last activity plus the reminder threshold.
        abandon_at: When the automatic abandon falls due, or `None` when the policy sets none.
        reminded_at: When the reminder for this period of inactivity was sent, or `None`.
        remind_source / abandon_source: The source that decided each threshold.
        reminder_due: Whether the reminder threshold has passed.
    """

    last_activity_at: datetime
    idle_days: int
    remind_after_days: int
    abandon_after_days: int | None
    remind_at: datetime
    abandon_at: datetime | None
    reminded_at: datetime | None
    remind_source: str | None
    abandon_source: str | None
    reminder_due: bool


def _status_text(raw: Any) -> str | None:
    """A status column's string value (an enum member's `.value`)."""
    if raw is None:
        return None
    return str(getattr(raw, "value", raw))


def _as_utc(value: datetime) -> datetime:
    """`value` as a timezone-aware UTC instant."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _status_names(states: Sequence[str]) -> list[str]:
    """The stored spellings a status column may hold for `states`: the value and the upper-case enum member name."""
    return sorted({*states, *(s.upper() for s in states)})


def _candidate_query(
    provider: ArtefactSearchProvider, states: Sequence[str], project_id: uuid.UUID | None, organization_id: uuid.UUID,
) -> Any | None:
    """The statement listing the owner's records in `states`, or `None` when the type has no records of that owner."""
    columns = provider.columns
    if project_id is None:
        if not provider.organization_owned or columns.organization_id is None:
            return None
        scope = [columns.project_id.is_(None), columns.organization_id == organization_id]
    else:
        scope = [columns.project_id == project_id]
    return (
        select(
            columns.id, cast(columns.code, String), cast(columns.title, String), columns.status, columns.updated_at,
            columns.organization_id if columns.organization_id is not None else literal(None),
        )
        .select_from(provider.from_clause)
        .where(*provider.where, *scope, cast(columns.status, String).in_(_status_names(states)))
        .order_by(columns.id)
    )


def candidates(
    db: Session, artefact_type: str, definition: LifecycleDefinition, project_id: uuid.UUID | None, organization_id: uuid.UUID,
    *, idle_before: datetime | None = None, record_id: uuid.UUID | None = None,
) -> list[Candidate]:
    """The owner's records of one type that are in a working state.

    Args:
        db: Active session (read only).
        artefact_type: The registered record type.
        definition: The type's lifecycle.
        project_id: The owning project, `None` for the organisation's own records.
        organization_id: The owning organisation.
        idle_before: Only records whose own `updated_at` is at or before this instant.
        record_id: Only this record.

    Returns:
        The records, by id; empty for a type with no search provider.
    """
    provider = get_search_providers().get(artefact_type)
    if provider is None:
        return []
    states = working_states(definition)
    statement = _candidate_query(provider, sorted(states), project_id, organization_id)
    if statement is None:
        return []
    if idle_before is not None:
        statement = statement.where(provider.columns.updated_at <= idle_before)
    if record_id is not None:
        statement = statement.where(provider.columns.id == record_id)
    found: list[Candidate] = []
    for row_id, code, title, raw_status, updated_at, _owner_org in db.execute(statement):
        state = _status_text(raw_status)
        if state not in states or updated_at is None:
            continue
        found.append(Candidate(
            artefact_type=artefact_type, record_id=row_id, project_id=project_id, organization_id=organization_id,
            code=code or "", title=title or "", status=state, updated_at=_as_utc(updated_at),
        ))
    return found


def _chunks(ids: Sequence[Any]) -> list[Sequence[Any]]:
    """`ids` in slices of at most `_CHUNK`."""
    return [ids[i:i + _CHUNK] for i in range(0, len(ids), _CHUNK)]


def last_activity(
    db: Session, artefact_type: str, found: Sequence[Candidate], system_ids: set[uuid.UUID],
) -> dict[uuid.UUID, datetime]:
    """The instant of each candidate's last activity by a person.

    Statement count: one audit read, one comment read and one link read per chunk of 500 records and per project, whatever the
    number of records. Only events later than the record's own `updated_at` can change the answer, so the reads start at the
    oldest `updated_at` among the candidates.

    Args:
        db: Active session (read only).
        artefact_type: The registered record type of `found`.
        found: Candidates of one type and one owner.
        system_ids: The system users' ids, whose events are not activity.

    Returns:
        `{record id: instant}`; at least the record's own `updated_at`.
    """
    latest = {c.record_id: c.updated_at for c in found}
    if not found:
        return latest
    since = min(c.updated_at for c in found)
    owner = found[0]
    id_texts = [str(c.record_id) for c in found]

    def raise_to(record_id: uuid.UUID, instant: datetime | None) -> None:
        if instant is not None and instant > latest[record_id]:
            latest[record_id] = _as_utc(instant)

    for chunk in _chunks(id_texts):
        statement = (
            select(AuditEvent.entity_id, func.max(AuditEvent.created_at))
            .where(
                AuditEvent.entity_type == artefact_type, AuditEvent.entity_id.in_(chunk), AuditEvent.created_at > since,
                AuditEvent.actor_id.is_not(None),
            )
            .group_by(AuditEvent.entity_id).order_by(AuditEvent.entity_id)
        )
        if system_ids:
            statement = statement.where(AuditEvent.actor_id.not_in(system_ids))
        for entity_id, instant in db.execute(statement):
            raise_to(uuid.UUID(entity_id), instant)
    for chunk in _chunks([c.record_id for c in found]):
        comment_statement = (
            select(RecordComment.record_id, func.max(RecordComment.created_at))
            .where(
                RecordComment.artefact_type == artefact_type, RecordComment.record_id.in_(chunk),
                RecordComment.created_at > since, RecordComment.author_id.is_not(None),
            )
            .group_by(RecordComment.record_id).order_by(RecordComment.record_id)
        )
        if system_ids:
            comment_statement = comment_statement.where(RecordComment.author_id.not_in(system_ids))
        for record_id, instant in db.execute(comment_statement):
            raise_to(record_id, instant)
    scope = (
        AuditEvent.project_id == owner.project_id if owner.project_id is not None
        else (AuditEvent.project_id.is_(None) & (AuditEvent.organization_id == owner.organization_id))
    )
    for chunk in _chunks(id_texts):
        link_events = db.execute(
            select(AuditEvent.created_at, AuditEvent.detail).where(
                AuditEvent.entity_type == _LINK_EVENT, scope, AuditEvent.created_at > since, AuditEvent.actor_id.is_not(None),
                (AuditEvent.detail["source_id"].astext.in_(chunk)) | (AuditEvent.detail["target_id"].astext.in_(chunk)),
            ).order_by(AuditEvent.created_at, AuditEvent.id)
        )
        wanted = {c.record_id for c in found}
        for instant, detail in link_events:
            for side in ("source", "target"):
                if (detail or {}).get(f"{side}_type") != artefact_type:
                    continue
                try:
                    record_id = uuid.UUID(str((detail or {}).get(f"{side}_id")))
                except ValueError:
                    continue
                if record_id in wanted:
                    raise_to(record_id, instant)
    return latest


def _recipients(
    db: Session, place: Place, definition: LifecycleDefinition, artefact_type: str, record_id: uuid.UUID, state: str,
    system_id: uuid.UUID,
) -> list[tuple[User, str]]:
    """Who hears of a stale record, each with the record's label as they see it.

    The owners (users, and the members of groups), else the creator, else the project's managers or the organisation's
    administrators; plus the approvers of a record under review. A person who may not open the record is left out.
    """
    refs = owner_refs(db, artefact_type, record_id)
    if not refs and place.creator_id is not None:
        creator = principal_ref("user", place.creator_id)
        refs = [] if creator is None else [creator]
    ids = principal_recipients(db, refs, exclude=[system_id])
    if not ids:
        if place.project is not None:
            ids = set(get_effective_project_managers(db, place.project.id))
        else:
            ids = set(db.scalars(select(UserOrgRole.user_id).where(
                UserOrgRole.organization_id == place.organization_id, UserOrgRole.role == OrgRole.ORG_ADMIN,
            )))
    people = {user.id: user for user in active_users(db, ids)}
    if definition.state_kinds.get(state) == STATE_KIND_UNDER_REVIEW:
        for approver, _summary in approvers_awaiting(db, definition, place, artefact_type, record_id, state):
            people.setdefault(approver.id, approver)
    found: list[tuple[User, str]] = []
    for user in sorted(people.values(), key=lambda u: u.id):
        if user.id == system_id:
            continue
        summary = readable(db, place, user.id, artefact_type, record_id)
        if summary is not None:
            found.append((user, summary.label))
    return found


def _owner_args(place: Place) -> dict[str, Any]:
    """The notification and audit keys that name the owner of a record."""
    if place.project is not None:
        return {"project_id": place.project.id}
    return {"organization_id": place.organization_id}


def _remind(
    db: Session, candidate: Candidate, place: Place, definition: LifecycleDefinition, thresholds: StaleThresholds,
    system: User, activity_at: datetime, now: datetime, existing: RecordStaleReminder | None,
) -> None:
    """Sends the reminder for one stale record and stores that it was sent.

    Args:
        db: Active session (not committed).
        candidate: The record.
        place: Where it lives.
        definition: The type's lifecycle.
        thresholds: The thresholds in force.
        system: The organisation's system user.
        activity_at: The instant of the record's last activity.
        now: The sweep's instant.
        existing: The reminder row from an earlier period, replaced.
    """
    idle_days = int((now - activity_at).total_seconds() // 86400)
    due_text = ""
    if thresholds.abandon_after_days is not None and definition.access is not None:
        abandon_on = max(
            activity_at + timedelta(days=thresholds.abandon_after_days), now + timedelta(days=MIN_DAYS_AFTER_REMINDER),
        )
        due_text = f" It will be abandoned automatically on {abandon_on.date().isoformat()} unless there is activity before then."
    body = (
        f"{definition.label} has had no activity for {idle_days} days.{due_text} "
        "Edit it, comment on it or choose Still needed to keep it."
    )
    for user, label in _recipients(db, place, definition, candidate.artefact_type, candidate.record_id, candidate.status, system.id):
        notifications.notify(
            db, user, notification_type=NotificationType.RECORD_STALE_REMINDER,
            title=f"No activity: {qualified_label(label, place.owner_code)}"[:255], body=body,
            entity_type=candidate.artefact_type, entity_id=str(candidate.record_id), **_owner_args(place),
        )
    if thresholds.post_comment:
        db.add(RecordComment(
            artefact_type=candidate.artefact_type, record_id=candidate.record_id, author_id=system.id, body=body,
            project_id=place.project.id if place.project is not None else None,
            organization_id=None if place.project is not None else place.organization_id,
        ))
    if existing is None:
        db.add(RecordStaleReminder(
            artefact_type=candidate.artefact_type, artefact_id=candidate.record_id, activity_at=activity_at, reminded_at=now,
            project_id=place.project.id if place.project is not None else None,
            organization_id=None if place.project is not None else place.organization_id,
        ))
    else:
        existing.activity_at, existing.reminded_at = activity_at, now
    log_event(
        db, entity_type=candidate.artefact_type, entity_id=candidate.record_id, action=AUDIT_REMINDED, actor_id=system.id,
        organization_id=place.organization_id, project_id=place.project.id if place.project is not None else None,
        detail={
            "idle_days": idle_days, "remind_after_days": thresholds.remind_after_days,
            "abandon_after_days": thresholds.abandon_after_days, "policy_source": thresholds.remind_source,
            "comment_posted": thresholds.post_comment,
        },
    )


def _abandon(
    db: Session, candidate: Candidate, place: Place, definition: LifecycleDefinition, thresholds: StaleThresholds,
    system: User, activity_at: datetime, now: datetime,
) -> None:
    """Abandons one stale record by policy and tells its owners.

    Raises:
        HTTPException: When the type refuses the move or the reason is no longer usable.
    """
    idle_days = int((now - activity_at).total_seconds() // 86400)
    request = EndRequest(
        reason_id=thresholds.abandon_reason_id, reason_kind=None if thresholds.abandon_reason_id else REASON_INACTIVE,
        note=f"Abandoned automatically after {idle_days} days without activity.",
    )
    abandon(
        db, system, candidate.artefact_type, candidate.record_id, request, system=True,
        audit_detail={
            "automatic": True, "idle_days": idle_days, "remind_after_days": thresholds.remind_after_days,
            "abandon_after_days": thresholds.abandon_after_days, "policy_source": thresholds.abandon_source,
            "profiles": list(thresholds.profile_names),
        },
    )
    body = f"{definition.label} was abandoned automatically after {idle_days} days without activity. Restart it to continue."
    for user, label in _recipients(db, place, definition, candidate.artefact_type, candidate.record_id, candidate.status, system.id):
        notifications.notify(
            db, user, notification_type=NotificationType.RECORD_ABANDONED_STALE,
            title=f"Abandoned: {qualified_label(label, place.owner_code)}"[:255], body=body,
            entity_type=candidate.artefact_type, entity_id=str(candidate.record_id), **_owner_args(place),
        )


def _place(db: Session, definition: LifecycleDefinition, candidate: Candidate) -> Place | None:
    """The `Place` of a candidate (project or organisation), `None` when it no longer exists."""
    if definition.record_model is None:
        return None
    row = db.get(definition.record_model, candidate.record_id)
    return None if row is None else place_of_row(db, row, candidate.project_id)


def _sweep_type(
    db: Session, artefact_type: str, definition: LifecycleDefinition, thresholds: StaleThresholds,
    project_id: uuid.UUID | None, organization: Organization, system_ids: set[uuid.UUID], now: datetime, result: SweepResult,
) -> None:
    """Reminds about and abandons the stale records of one type of one owner."""
    assert thresholds.remind_after_days is not None
    cutoff = now - timedelta(days=thresholds.remind_after_days)
    found = candidates(db, artefact_type, definition, project_id, organization.id, idle_before=cutoff)
    if not found:
        return
    activity = last_activity(db, artefact_type, found, system_ids)
    stale = [c for c in found if activity[c.record_id] <= cutoff]
    if not stale:
        return
    reminders = {
        row.artefact_id: row for row in db.scalars(
            select(RecordStaleReminder).where(
                RecordStaleReminder.artefact_type == artefact_type,
                RecordStaleReminder.artefact_id.in_([c.record_id for c in stale]),
            ).order_by(RecordStaleReminder.artefact_id)
        )
    }
    system = system_user(db, organization.id)
    abandonable = definition.access is not None and artefact_type not in get_not_abandonable_types()
    for candidate in stale:
        at = activity[candidate.record_id]
        existing = reminders.get(candidate.record_id)
        answered = existing is not None and _as_utc(existing.activity_at) == at
        abandon_due = (
            answered and existing is not None and abandonable and thresholds.abandon_after_days is not None
            and now - at >= timedelta(days=thresholds.abandon_after_days)
            and now - _as_utc(existing.reminded_at) >= timedelta(days=MIN_DAYS_AFTER_REMINDER)
        )
        if answered and not abandon_due:
            continue
        try:
            with db.begin_nested():
                place = _place(db, definition, candidate)
                if place is None:
                    continue
                if abandon_due:
                    _abandon(db, candidate, place, definition, thresholds, system, at, now)
                    result.abandoned += 1
                else:
                    _remind(db, candidate, place, definition, thresholds, system, at, now, existing)
                    result.reminded += 1
        except HTTPException as error:
            result.skipped += 1
            logger.info("Stale %s not handled: %s", artefact_type, error.detail)
        except Exception:  # noqa: BLE001 - one record never stops the sweep
            result.skipped += 1
            logger.exception("Stale %s sweep failed for one record", artefact_type)


def _module_on(db: Session, module_key: str, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> bool:
    """Whether a type's module is on for the owner (a core type always is)."""
    if module_key == "":
        return True
    if project_id is None:
        return is_module_enabled(db, organization_id, module_key)
    return is_module_enabled_for_project(db, project_id, module_key)


def _sweep_owner(
    db: Session, organization: Organization, project_id: uuid.UUID | None, sources: Sequence[tuple[str, RuleSet]],
    system_ids: set[uuid.UUID], now: datetime, result: SweepResult,
) -> None:
    """Sweeps every record type that has a threshold for one owner, then commits."""
    if not any(rules for _source, rules in sources):
        return
    for artefact_type, (module_key, definition) in sorted(get_lifecycles().items()):
        thresholds = resolve_thresholds(sources, artefact_type)
        if not thresholds.active or not _module_on(db, module_key, organization.id, project_id):
            continue
        _sweep_type(db, artefact_type, definition, thresholds, project_id, organization, system_ids, now, result)
    db.commit()


def run_sweep(
    db: Session, now: datetime | None = None, only_organizations: Collection[uuid.UUID] | None = None,
) -> SweepResult:
    """The daily stale sweep over every active organisation, its projects and its own records.

    Does nothing for an owner with no threshold at any source (the default). Template projects and archived projects are
    left alone: a template's drafts are meant to stay as they are.

    Args:
        db: Active session; commits per owner.
        now: The sweep's instant (UTC); defaults to the current time.
        only_organizations: Sweep only these organisations (a maintenance run or a test); every active one when `None`.

    Returns:
        How many records were reminded, abandoned and skipped.
    """
    now = _as_utc(now) if now is not None else datetime.now(UTC)
    result = SweepResult()
    system_ids = system_user_ids(db)
    organizations = select(Organization).where(Organization.is_active.is_(True)).order_by(Organization.id)
    if only_organizations is not None:
        organizations = organizations.where(Organization.id.in_(only_organizations))
    for organization in db.scalars(organizations).all():
        _sweep_owner(db, organization, None, sources_for(db, organization.id, None), system_ids, now, result)
        projects = db.scalars(
            select(Project).where(
                Project.organization_id == organization.id, Project.is_archived.is_(False), Project.is_template.is_(False),
            ).order_by(Project.id)
        ).all()
        for project in projects:
            _sweep_owner(db, organization, project.id, sources_for(db, organization.id, project.id), system_ids, now, result)
        system_ids = system_ids | system_user_ids(db, organization.id)
    return result


def count_stale(db: Session, project_id: uuid.UUID, now: datetime | None = None) -> list[tuple[str, int, int]]:
    """How many of a project's records are stale under the thresholds in force, per record type.

    Args:
        db: Active session (read only).
        project_id: The project.
        now: The instant compared with (UTC); defaults to the current time.

    Returns:
        `(artefact_type, stale, due_to_abandon)` per type that has a threshold, in type order: records with no activity
        for the reminder threshold, and those among them idle for the abandon threshold. Statements grow with the number
        of types that have a threshold, never with the records.
    """
    project = db.get(Project, project_id)
    if project is None:
        return []
    now = _as_utc(now) if now is not None else datetime.now(UTC)
    sources = sources_for(db, project.organization_id, project_id)
    if not any(rules for _source, rules in sources):
        return []
    system_ids = system_user_ids(db, project.organization_id)
    figures: list[tuple[str, int, int]] = []
    for artefact_type, (module_key, definition) in sorted(get_lifecycles().items()):
        thresholds = resolve_thresholds(sources, artefact_type)
        if not thresholds.active or thresholds.remind_after_days is None:
            continue
        if not _module_on(db, module_key, project.organization_id, project_id):
            continue
        cutoff = now - timedelta(days=thresholds.remind_after_days)
        found = candidates(db, artefact_type, definition, project_id, project.organization_id, idle_before=cutoff)
        if not found:
            figures.append((artefact_type, 0, 0))
            continue
        activity = last_activity(db, artefact_type, found, system_ids)
        idle = [activity[c.record_id] for c in found if activity[c.record_id] <= cutoff]
        abandon_cutoff = (
            None if thresholds.abandon_after_days is None else now - timedelta(days=thresholds.abandon_after_days)
        )
        due = 0 if abandon_cutoff is None else sum(1 for at in idle if at <= abandon_cutoff)
        figures.append((artefact_type, len(idle), due))
    return figures


def _may_confirm(db: Session, user: User, definition: LifecycleDefinition, artefact_type: str, record_id: uuid.UUID) -> bool:
    """Whether a person may say a record is still needed: the type's manage right (the right to abandon it) or being one of
    its owners or its creator."""
    owner = svc.owner_of(db, definition, record_id)
    target = svc._target_of_kind(definition, definition.access.current(db, record_id) or "", "abandoned") if definition.access else None
    if target is not None:
        try:
            svc._guard(db, user, definition, owner, record_id, target)
            return True
        except HTTPException:
            pass
    if definition.record_model is not None:
        row = db.get(definition.record_model, record_id)
        if row is not None and getattr(row, "creator_id", None) == user.id:
            return True
    return any(user.id in principal_recipients(db, [ref]) for ref in owner_refs(db, artefact_type, record_id))


def confirm_still_needed(db: Session, user: User, artefact_type: str, record_id: uuid.UUID) -> None:
    """Records that a person says the record is still needed, which resets its stale clock (audited, not committed).

    Args:
        db: Active session.
        user: The person; the type's manage right, or one of the record's owners or its creator.
        artefact_type: The registered record type.
        record_id: The record.

    Raises:
        HTTPException: 404 for an unknown type or record; 403 when the person is neither a manager nor an owner; 409 when the
            record is not in a working state.
    """
    _, definition = validated_type(artefact_type)
    if definition.access is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} has no stale policy.")
    owner = svc.owner_of(db, definition, record_id)
    state = definition.access.current(db, record_id)
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{definition.label} not found.")
    if state not in working_states(definition):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} that is in force or ended is not stale.")
    if not _may_confirm(db, user, definition, artefact_type, record_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner of the record, its creator or a manager may confirm it.")
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_STILL_NEEDED, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id, detail={"state": state},
    )


def stale_state(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID,
) -> tuple[StaleState | None, bool]:
    """A record's standing under its stale policy and whether the person may confirm it.

    Args:
        db: Active session (read only).
        user: The person asking.
        artefact_type: The registered record type.
        record_id: The record.

    Returns:
        `(state, can_confirm)`; the state is `None` when the record is not in a working state or no policy applies.
    """
    found = get_lifecycles().get(artefact_type)
    if found is None or found[1].access is None:
        return None, False
    definition = found[1]
    state = definition.access.current(db, record_id) if definition.access else None
    if state is None or state not in working_states(definition):
        return None, False
    owner = svc.owner_of(db, definition, record_id)
    thresholds = resolve_thresholds(sources_for(db, owner.organization_id, owner.project_id), artefact_type)
    if not thresholds.active or thresholds.remind_after_days is None:
        return None, False
    rows = candidates(db, artefact_type, definition, owner.project_id, owner.organization_id, record_id=record_id)
    if not rows:
        return None, False
    at = last_activity(db, artefact_type, rows, system_user_ids(db, owner.organization_id))[record_id]
    reminder = db.scalar(select(RecordStaleReminder).where(
        RecordStaleReminder.artefact_type == artefact_type, RecordStaleReminder.artefact_id == record_id,
    ))
    reminded_at = reminder.reminded_at if reminder is not None and _as_utc(reminder.activity_at) == at else None
    now = datetime.now(UTC)
    abandon_at = None
    if thresholds.abandon_after_days is not None and artefact_type not in get_not_abandonable_types():
        abandon_at = at + timedelta(days=thresholds.abandon_after_days)
        if reminded_at is not None:
            abandon_at = max(abandon_at, _as_utc(reminded_at) + timedelta(days=MIN_DAYS_AFTER_REMINDER))
    return StaleState(
        last_activity_at=at, idle_days=max(0, int((now - at).total_seconds() // 86400)),
        remind_after_days=thresholds.remind_after_days, abandon_after_days=thresholds.abandon_after_days,
        remind_at=at + timedelta(days=thresholds.remind_after_days), abandon_at=abandon_at,
        reminded_at=None if reminded_at is None else _as_utc(reminded_at), remind_source=thresholds.remind_source,
        abandon_source=thresholds.abandon_source, reminder_due=now >= at + timedelta(days=thresholds.remind_after_days),
    ), _may_confirm(db, user, definition, artefact_type, record_id)
