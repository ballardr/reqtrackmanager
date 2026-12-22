"""
Module: services.record_reviews

The review date of a record of any registered artefact type that declares `ModuleDefinition.review_dates`: when it is
next due for review, who reviews it, and the review last recorded. The rows live in the shared `record_reviews` table,
keyed by record type and id, so a type needs no column of its own and a change of date never creates a version of an
approved record.

Responsibilities:
- Read, schedule (`set_schedule`) and complete (`record_review`) a record's review, with the review policy's interval
  applied (`services.review_engine`) and one audit event per change.
- `adapter_for`: the `ReviewAdapter` the review engine reads a type through (due list, reminders, recipients), built from
  the type's `ReviewDateSchedule`, so no type writes a sweep or a reminder of its own.
- The shared export and import column (`review_column`) and the bundle entry (`record_review_entry`,
  `restore_record_review`).

Design decisions:
- A review date is a calendar date a person chose, compared with the caller's day (`effective_today()`); the daily sweep
  compares with the UTC date, as every review reminder does.
- The date is metadata about the record, so changing it needs the authority to tag the type (`services.tags.can_tag`),
  not the right to edit approved content. The reviewer, the policy's default owner (for a record with no reviewer) and
  anyone with that authority may record a review.
- A record is reminded only while it is open: not archived and not in an end state of the type (a state kind, or one of
  the schedule's `closed_statuses`).
- A record the organisation owns has no project, so no review policy applies and the managers are the organisation's
  administrators.
- Reminders are sent by the engine through `notifications.notify`; nothing here sends or calls out.

Dependencies: `models.record_review`, `services.review_engine`, `services.principals`, `services.record_summaries`,
`modules.registry`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models.enums import OrgRole
from app.models.notification import NotificationType
from app.models.organization import Organization, UserOrgRole
from app.models.project import Project
from app.models.record_review import REVIEW_NOTE_LIMIT, RecordReview
from app.models.user import User
from app.modules import registry
from app.modules.registry import ArtefactSummary, RecordCellError, RecordColumn, get_review_date_schedules, summary_is_dropped
from app.modules.seams import DueReview, ReminderMark, ReviewAdapter, ReviewDateSchedule, ReviewPolicy, ReviewReminder
from app.schemas.principal import PrincipalRef
from app.services import review_engine
from app.services.audit import log_event
from app.services.codes import qualified_label
from app.services.link_graph import ArtefactResolver
from app.services.principals import (
    is_principal_member,
    principal_columns,
    principal_from_bundle,
    principal_ref,
    principal_to_bundle,
    validate_principal,
)
from app.services.tags import can_tag

REVIEW_COLUMN_KEY = "review_date"
REVIEW_COLUMN_LABEL = "Review date"


@dataclass(frozen=True)
class ReviewOwner:
    """Whose record a review belongs to.

    Attributes:
        organization_id: The owning organisation, or the organisation of the owning project.
        project_id: The owning project, `None` for a record the organisation owns.
    """

    organization_id: uuid.UUID
    project_id: uuid.UUID | None = None


def schedule_of(artefact_type: str) -> ReviewDateSchedule | None:
    """The type's review date declaration, `None` for a type that cannot be given a review date."""
    found = get_review_date_schedules().get(artefact_type)
    return None if found is None else found[1]


def types_in_effect(db: Session, project_id: uuid.UUID) -> list[str]:
    """The record types a project can give a review date: their module (and sub-component) is on there, in name order."""
    return [
        artefact_type
        for artefact_type, (module_key, _) in sorted(get_review_date_schedules().items())
        if (
            registry.is_module_subcomponent_enabled(db, project_id, module_key, sub)
            if (sub := _sub_component(artefact_type)) is not None
            else registry.is_module_enabled_for_project(db, project_id, module_key)
        )
    ]


def _sub_component(artefact_type: str) -> str | None:
    """The key of the sub-component of the type's module that serves it, `None` when the whole module does."""
    definition = registry.artefact_type_module(artefact_type)
    serving = None if definition is None else registry.subcomponent_serving(definition, artefact_type)
    return None if serving is None else serving.key


def require_schedule(artefact_type: str) -> ReviewDateSchedule:
    """The type's declaration.

    Raises:
        ValueError: When the type has no review date.
    """
    schedule = schedule_of(artefact_type)
    if schedule is None:
        raise ValueError("That record type has no review date.")
    return schedule


# --- reading ----------------------------------------------------------------------------------


def get_review(db: Session, artefact_type: str, artefact_id: uuid.UUID) -> RecordReview | None:
    """The record's review row, `None` when it has none."""
    return db.scalar(select(RecordReview).where(RecordReview.artefact_type == artefact_type, RecordReview.artefact_id == artefact_id))


def reviews_for_records(db: Session, artefact_type: str, artefact_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, RecordReview]:
    """The review rows of many records of one type, in one statement."""
    ids = list(artefact_ids)
    if not ids:
        return {}
    rows = db.scalars(
        select(RecordReview).where(RecordReview.artefact_type == artefact_type, RecordReview.artefact_id.in_(ids))
        .order_by(RecordReview.artefact_id)
    )
    return {row.artefact_id: row for row in rows}


def policy_for(db: Session, owner: ReviewOwner, artefact_type: str) -> ReviewPolicy:
    """The review policy that applies to the record: its project's, the default policy for an organisation-owned record."""
    return review_engine.review_policy(db, owner.project_id, artefact_type) if owner.project_id is not None else ReviewPolicy()


def reviewer_of(row: RecordReview | None) -> PrincipalRef | None:
    """The row's reviewer as a principal reference."""
    return None if row is None else principal_ref(row.reviewer_type, row.reviewer_id)


# --- authority --------------------------------------------------------------------------------


def can_set(resolver: ArtefactResolver, artefact_type: str) -> bool:
    """Whether the caller may change the record's review date and reviewer (the authority to tag the type)."""
    return can_tag(resolver, artefact_type)


def can_record(
    db: Session, user: User, resolver: ArtefactResolver | None, owner: ReviewOwner, artefact_type: str,
    row: RecordReview | None, *, organization_admin: bool = False,
) -> bool:
    """Whether the caller may record a review of the record.

    Args:
        db: Active session (read only).
        user: The caller.
        resolver: The caller's resolver in the request project, `None` on an organisation page.
        owner: Whose record it is.
        artefact_type: The record's type.
        row: The record's review row.
        organization_admin: Whether the caller administers the organisation (the organisation page's authority).

    Returns:
        `True` for a person with the authority to change the date, the record's reviewer (every member of a reviewer
        group) and, for a record with no reviewer, the policy's default owner.
    """
    if organization_admin or (resolver is not None and can_set(resolver, artefact_type)):
        return True
    reviewer = reviewer_of(row)
    if reviewer is not None:
        return is_principal_member(db, reviewer, user.id)
    if owner.project_id is None:
        return False
    return review_engine.may_review_as_default_owner(db, user.id, owner.project_id, artefact_type, None)


# --- changing ---------------------------------------------------------------------------------


def _audit(
    db: Session, owner: ReviewOwner, actor_id: uuid.UUID | None, artefact_type: str, artefact_id: uuid.UUID, action: str,
    detail: dict[str, Any],
) -> None:
    """Writes one audit event against the record; the note a reviewer typed is never put in it."""
    log_event(
        db, entity_type=artefact_type, entity_id=artefact_id, action=action, actor_id=actor_id,
        organization_id=owner.organization_id, project_id=owner.project_id, detail=detail,
    )


def _row_for(db: Session, owner: ReviewOwner, artefact_type: str, artefact_id: uuid.UUID) -> RecordReview:
    """The record's review row, created empty when it has none."""
    row = get_review(db, artefact_type, artefact_id)
    if row is None:
        row = RecordReview(
            artefact_type=artefact_type, artefact_id=artefact_id, project_id=owner.project_id,
            organization_id=None if owner.project_id is not None else owner.organization_id,
        )
        db.add(row)
    return row


def _is_empty(row: RecordReview) -> bool:
    """Whether a row holds no date, reviewer or review."""
    return row.review_date is None and row.reviewer_id is None and row.last_reviewed_at is None


def _check_date(policy: ReviewPolicy, review_date: date | None, today: date) -> None:
    """Refuses a date later than the policy's interval allows.

    Raises:
        ValueError: When the policy sets an interval and `review_date` is later than today plus the interval.
    """
    if review_date is not None:
        review_engine.check_next_review_date(policy, today, review_date)


def set_schedule(
    db: Session, *, owner: ReviewOwner, actor_id: uuid.UUID | None, artefact_type: str, artefact_id: uuid.UUID,
    review_date: date | None, reviewer: PrincipalRef | None, today: date,
) -> RecordReview | None:
    """Makes the record's next review date and reviewer exactly these.

    Args:
        db: Active session; the row and the audit event are added, not committed.
        owner: Whose record it is.
        actor_id: The acting user.
        artefact_type / artefact_id: The record; the caller has authorised it and checked the type has a review date.
        review_date: The next review date, `None` for none.
        reviewer: A user or group, `None` for none (the policy's default owner or the managers are told then).
        today: The caller's day.

    Returns:
        The stored row, `None` when the record now has no review data at all.

    Raises:
        ValueError: When the date is later than the review policy's interval allows.
        HTTPException: 400 for a reviewer the organisation or project does not have.
    """
    policy = policy_for(db, owner, artefact_type)
    _check_date(policy, review_date, today)
    validate_principal(
        db, reviewer, organization_id=owner.organization_id, project_id=owner.project_id, field="reviewer",
    )
    row = get_review(db, artefact_type, artefact_id)
    before = (None if row is None else row.review_date, reviewer_of(row))
    if (review_date, reviewer) == before and row is not None:
        return row
    if row is None and review_date is None and reviewer is None:
        return None
    row = _row_for(db, owner, artefact_type, artefact_id)
    row.review_date = review_date
    for key, value in principal_columns("reviewer", reviewer).items():
        setattr(row, key, value)
    db.flush()
    action = "review_scheduled" if review_date is not None else "review_cleared"
    _audit(
        db, owner, actor_id, artefact_type, artefact_id, action,
        {"review_date": None if review_date is None else review_date.isoformat(), "reviewer_type": None if reviewer is None else reviewer.type.value},
    )
    if _is_empty(row):
        db.delete(row)
        db.flush()
        return None
    return row


def record_review(
    db: Session, *, owner: ReviewOwner, actor: User, artefact_type: str, artefact_id: uuid.UUID, note: str | None,
    next_review_date: date | None, today: date, now: datetime | None = None,
) -> RecordReview:
    """Records that the record was reviewed and sets the date of the next review.

    Args:
        db: Active session; the row and the audit event are added, not committed.
        owner: Whose record it is.
        actor: The person who reviewed it; the caller has authorised them.
        artefact_type / artefact_id: The record.
        note: What the review found (up to `REVIEW_NOTE_LIMIT` characters), `None` or blank for none.
        next_review_date: When the next review is due, `None` for none. Must be after today and, when the review policy
            sets an interval, no later than that many days from today.
        today: The caller's day.
        now: The instant of the review (UTC); defaults to the current time.

    Returns:
        The stored row.

    Raises:
        ValueError: When the note is too long, the date is not after today or breaks the policy's interval.
    """
    text = (note or "").strip() or None
    if text is not None and len(text) > REVIEW_NOTE_LIMIT:
        raise ValueError(f"A review note is at most {REVIEW_NOTE_LIMIT} characters.")
    if next_review_date is not None and next_review_date <= today:
        raise ValueError("The next review date must be in the future.")
    review_engine.check_next_review_date(policy_for(db, owner, artefact_type), today, next_review_date)
    row = _row_for(db, owner, artefact_type, artefact_id)
    row.last_reviewed_at = now or datetime.now(UTC)
    row.last_reviewed_by = actor.id
    row.last_review_note = text
    row.review_date = next_review_date
    db.flush()
    _audit(
        db, owner, actor.id, artefact_type, artefact_id, "review_recorded",
        {"next_review_date": None if next_review_date is None else next_review_date.isoformat()},
    )
    return row


def forget_record_review(db: Session, artefact_type: str, artefact_id: uuid.UUID) -> None:
    """Drops the review of a record that is being deleted for good (there is no foreign key, so the owner calls this)."""
    db.execute(delete(RecordReview).where(RecordReview.artefact_type == artefact_type, RecordReview.artefact_id == artefact_id))


# --- the review engine's adapter --------------------------------------------------------------


def _open(summary: ArtefactSummary | None, schedule: ReviewDateSchedule, artefact_type: str) -> bool:
    """Whether a record is open to review: it exists, is not archived and is not in an end state (a state of an end kind in
    the type's lifecycle, or one the schedule names)."""
    return (
        summary is not None and not summary_is_dropped(artefact_type, summary) and summary.status not in schedule.closed_statuses
        and summary.status not in registry.end_states(artefact_type)
    )


def _open_ids(db: Session, artefact_type: str, schedule: ReviewDateSchedule, rows: Sequence[RecordReview]) -> dict[uuid.UUID, ArtefactSummary]:
    """The summaries of the records of `rows` that are open, read once per project and once per organisation."""
    from app.services.record_summaries import read_summaries

    found: dict[uuid.UUID, ArtefactSummary] = {}
    by_project: dict[uuid.UUID, list[uuid.UUID]] = {}
    by_organization: dict[uuid.UUID, set[uuid.UUID]] = {}
    for row in rows:
        if row.project_id is not None:
            by_project.setdefault(row.project_id, []).append(row.artefact_id)
        elif row.organization_id is not None:
            by_organization.setdefault(row.organization_id, set()).add(row.artefact_id)
    for project_id, project_ids in by_project.items():
        found.update({i: s for i, s in read_summaries(db, project_id, artefact_type, project_ids).items() if _open(s, schedule, artefact_type)})
    for organization_id, organization_ids in by_organization.items():
        for summary in registry.list_organization_artefact_summaries(db, organization_id, artefact_type):
            if summary.id in organization_ids and _open(summary, schedule, artefact_type):
                found[summary.id] = summary
    return found


def _due_reviews(artefact_type: str, schedule: ReviewDateSchedule) -> Callable[[Session, uuid.UUID, date], Sequence[DueReview]]:
    """`ReviewAdapter.due_reviews` for a type: the project's open records whose review date is on or before `as_of`."""

    def due_reviews(db: Session, project_id: uuid.UUID, as_of: date) -> Sequence[DueReview]:
        rows = db.scalars(
            select(RecordReview).where(
                RecordReview.project_id == project_id, RecordReview.artefact_type == artefact_type,
                RecordReview.review_date.is_not(None), RecordReview.review_date <= as_of,
            ).order_by(RecordReview.review_date, RecordReview.artefact_id)
        ).all()
        open_ids = _open_ids(db, artefact_type, schedule, rows)
        return [
            DueReview(artefact_id=r.artefact_id, due_on=r.review_date, owner=reviewer_of(r))
            for r in rows
            if r.artefact_id in open_ids and r.review_date is not None
        ]

    return due_reviews


def _pending_reminders(artefact_type: str, schedule: ReviewDateSchedule) -> Callable[[Session], Sequence[ReviewReminder]]:
    """`ReviewAdapter.pending_reminders` for a type: every open record with a review date that has not been told both of
    "due" and "overdue" for that date."""

    def pending(db: Session) -> Sequence[ReviewReminder]:
        rows = db.scalars(
            select(RecordReview).where(
                RecordReview.artefact_type == artefact_type, RecordReview.review_date.is_not(None),
                or_(
                    RecordReview.due_notified_for.is_distinct_from(RecordReview.review_date),
                    RecordReview.overdue_notified_for.is_distinct_from(RecordReview.review_date),
                ),
            ).order_by(RecordReview.review_date, RecordReview.artefact_id)
        ).all()
        if not rows:
            return []
        open_summaries = _open_ids(db, artefact_type, schedule, rows)
        owner_codes = _owner_codes(db, rows)
        reminders: list[ReviewReminder] = []
        for r in rows:
            owner_id = r.project_id or r.organization_id
            if r.review_date is None or r.artefact_id not in open_summaries or owner_id is None or owner_id not in owner_codes:
                continue
            reminders.append(ReviewReminder(
                artefact_id=r.artefact_id, project_id=r.project_id, organization_id=r.organization_id, due_on=r.review_date,
                title=qualified_label(open_summaries[r.artefact_id].label, owner_codes[owner_id]),
                code="", owner=reviewer_of(r), reminded_for=r.due_notified_for, overdue_reminded_for=r.overdue_notified_for,
            ))
        return reminders

    return pending


def _owner_codes(db: Session, rows: Sequence[RecordReview]) -> dict[uuid.UUID, str]:
    """The code of each project and organisation that owns a row, for the qualified record code in a notice."""
    project_ids = {r.project_id for r in rows if r.project_id is not None}
    organization_ids = {r.organization_id for r in rows if r.organization_id is not None}
    codes: dict[uuid.UUID, str] = {}
    if project_ids:
        codes.update({i: c for i, c in db.execute(select(Project.id, Project.code).where(Project.id.in_(project_ids)))})
    if organization_ids:
        codes.update({i: c for i, c in db.execute(select(Organization.id, Organization.code).where(Organization.id.in_(organization_ids)))})
    return codes


def _mark_reminded(db: Session, marks: Sequence[ReminderMark], when: datetime) -> None:
    """`ReviewAdapter.mark_reminded`: stamps the due date each "due" or "overdue" reminder was sent for."""
    by_id = {m.artefact_id: m for m in marks}
    for row in db.scalars(  # query-order-ok: stamps every matched row
        select(RecordReview).where(RecordReview.artefact_id.in_(list(by_id)))
    ):
        mark = by_id.get(row.artefact_id)
        if mark is None:
            continue
        if mark.overdue:
            row.overdue_notified_for = mark.due_on
        else:
            row.due_notified_for = mark.due_on
    db.flush()


def _message_for(artefact_type: str) -> Callable[[ReviewReminder, bool], tuple[str, str]]:
    """`ReviewAdapter.message` for a type: the title names the qualified record, the body its type and date."""
    label = registry.get_artefact_type_label(artefact_type)

    def message(reminder: ReviewReminder, overdue: bool) -> tuple[str, str]:
        if overdue:
            return (f"Review overdue: {reminder.title}"[:255], f"The review of this {label.lower()} was due on {reminder.due_on.isoformat()}.")
        return (f"Review due: {reminder.title}"[:255], f"This {label.lower()} is due for review by {reminder.due_on.isoformat()}.")

    return message


def _fallback_recipients(db: Session, reminder: ReviewReminder) -> set[uuid.UUID]:
    """`ReviewAdapter.fallback_recipients`: the administrators of the organisation that owns the record (a record in a
    project falls back to the project managers in the engine before this is asked)."""
    if reminder.project_id is not None:
        from app.services.rbac import get_effective_project_managers

        return get_effective_project_managers(db, reminder.project_id)
    if reminder.organization_id is None:
        return set()
    return set(db.scalars(select(UserOrgRole.user_id).where(
        UserOrgRole.organization_id == reminder.organization_id, UserOrgRole.role == OrgRole.ORG_ADMIN,
    )).all())


@cache
def adapter_for(artefact_type: str, schedule: ReviewDateSchedule) -> ReviewAdapter:
    """The review engine's adapter for a type whose review date is kept in `record_reviews`.

    Args:
        artefact_type: The registered record type.
        schedule: Its declaration.

    Returns:
        An adapter whose schedule is the next review date, with a "due" and an "overdue" reminder per date.
    """
    return ReviewAdapter(
        schedule="next_review_date", due_reviews=_due_reviews(artefact_type, schedule),
        pending_reminders=_pending_reminders(artefact_type, schedule), mark_reminded=_mark_reminded,
        notification_type=NotificationType.RECORD_REVIEW_DUE.value,
        overdue_notification_type=NotificationType.RECORD_REVIEW_OVERDUE.value, message=_message_for(artefact_type),
        fallback_recipients=_fallback_recipients, sub_component=_sub_component(artefact_type),
    )


# --- bundles ----------------------------------------------------------------------------------


def prime_record_reviews(db: Session, artefact_type: str, artefact_ids: Iterable[uuid.UUID]) -> None:
    """Reads the reviews of many records of one type in one go, for `record_review_entry` to answer from.

    Like `services.placements.prime_record_placements` it only has an effect inside a `memoize_module_state()` block (an
    export); elsewhere it does nothing."""
    memo = registry.module_state_memo()
    if memo is None or schedule_of(artefact_type) is None:
        return
    ids = list(artefact_ids)
    found = reviews_for_records(db, artefact_type, ids)
    for record_id in ids:
        memo[("record_review", artefact_type, record_id)] = found.get(record_id)


def record_review_entry(db: Session, artefact_type: str, artefact_id: uuid.UUID) -> dict[str, Any] | None:
    """A record's review as a bundle entry (portable: the reviewer by email or group name), `None` when it has none.

    The reminder stamps are not carried: an imported record is reminded afresh for its date."""
    if schedule_of(artefact_type) is None:
        return None
    memo = registry.module_state_memo()
    key = ("record_review", artefact_type, artefact_id)
    row = memo[key] if memo is not None and key in memo else get_review(db, artefact_type, artefact_id)
    if row is None:
        return None
    return {
        "review_date": None if row.review_date is None else row.review_date.isoformat(),
        "reviewer": principal_to_bundle(db, row.reviewer_type, row.reviewer_id),
        "last_reviewed_at": None if row.last_reviewed_at is None else row.last_reviewed_at.isoformat(),
        "last_review_note": row.last_review_note,
    }


def restore_record_review(
    db: Session, *, organization_id: uuid.UUID, project_id: uuid.UUID | None, actor_id: uuid.UUID, artefact_type: str,
    artefact_id: uuid.UUID, entry: dict[str, Any] | None,
) -> None:
    """Applies a bundle row's review to its newly created record.

    A reviewer who cannot be matched in the importing organisation is left empty, as an unmatched optional person is.
    The last review is kept as information, without a reviewer's account.

    Args:
        db: Active session; the row is added, not committed.
        organization_id: The importing organisation.
        project_id: The record's owning project, `None` for a record the organisation owns.
        actor_id: The importing user.
        artefact_type / artefact_id: The new record.
        entry: The row's `record_review_entry` output (nothing to do when empty or absent).
    """
    if not entry or schedule_of(artefact_type) is None:
        return
    reviewer, _ = principal_from_bundle(
        db, entry.get("reviewer"), organization_id=organization_id, project_id=project_id,
        fallback_user_id=actor_id, required=False,
    )
    row = _row_for(db, ReviewOwner(organization_id, project_id), artefact_type, artefact_id)
    raw_date = entry.get("review_date")
    row.review_date = date.fromisoformat(raw_date) if raw_date else None
    for key, value in principal_columns("reviewer", reviewer).items():
        setattr(row, key, value)
    raw_at = entry.get("last_reviewed_at")
    row.last_reviewed_at = datetime.fromisoformat(raw_at) if raw_at else None
    note = entry.get("last_review_note")
    row.last_review_note = note[:REVIEW_NOTE_LIMIT] if isinstance(note, str) and note else None
    if _is_empty(row):
        db.delete(row)
    db.flush()


# --- export and import column -----------------------------------------------------------------


def review_column(
    db: Session, artefact_type: str, *, may_set: bool, id_of: Callable[[Any], uuid.UUID],
) -> tuple[RecordColumn, ReviewCells] | None:
    """The shared `review_date` column of a type's table, `None` for a type with no review date.

    Args:
        db: Active session (read only).
        artefact_type: The record type.
        may_set: Whether the caller may change review dates; without it a changed cell is refused on import.
        id_of: Reads a record's id (the provider's `id_of`).

    Returns:
        The column and the reader whose `expect` the engine calls with the rows it writes.
    """
    if schedule_of(artefact_type) is None:
        return None
    from app.services.record_tables_core import date_parser

    cells = ReviewCells(db, artefact_type)
    read_date = date_parser(REVIEW_COLUMN_LABEL)

    def parse(ctx: Any, text: str) -> ReviewChange:
        if not may_set:
            raise RecordCellError("You do not have permission to change review dates.")
        return ReviewChange(read_date(ctx, text))

    column = RecordColumn(
        REVIEW_COLUMN_KEY, REVIEW_COLUMN_LABEL, lambda prepared, record: cells.text(id_of(record)), parse, kind="date",
    )
    return column, cells


@dataclass(frozen=True)
class ReviewChange:
    """An import row's review date, applied after the type's own create or update.

    Attributes:
        review_date: The new date, `None` to clear it.
    """

    review_date: date | None


class ReviewCells:
    """The `review_date` cell of a type's table, read for every record of a page in one query: the engine registers the
    page's ids with `expect` and the first cell read loads all of them."""

    def __init__(self, db: Session, artefact_type: str) -> None:
        """Binds the reader to one session and record type."""
        self._db = db
        self._type = artefact_type
        self._wanted: set[uuid.UUID] = set()
        self._cells: dict[uuid.UUID, str] = {}

    def expect(self, ids: Iterable[uuid.UUID]) -> None:
        """Registers the records whose cells will be read, so they load together."""
        self._wanted.update(ids)

    def text(self, record_id: uuid.UUID) -> str:
        """The record's cell text: its review date as `YYYY-MM-DD`, empty when it has none."""
        if record_id not in self._cells:
            self._wanted.add(record_id)
            pending = [i for i in self._wanted if i not in self._cells]
            found = reviews_for_records(self._db, self._type, pending)
            for pending_id in pending:
                row = found.get(pending_id)
                self._cells[pending_id] = "" if row is None or row.review_date is None else row.review_date.isoformat()
        return self._cells[record_id]


def apply_imported_review(ctx: Any, artefact_type: str, record: Any, change: ReviewChange) -> None:
    """Writes an import row's review date to the record the type's own create or update path produced.

    The reviewer is kept as it is.

    Raises:
        RecordCellError: When the date is later than the review policy's interval allows.
    """
    from app.services.client_date import effective_today

    project = ctx.project
    owned_by_project = project is not None and getattr(record, "project_id", project.id) is not None
    owner = ReviewOwner(ctx.organization_id, project.id if owned_by_project else None)
    existing = get_review(ctx.db, artefact_type, record.id)
    try:
        set_schedule(
            ctx.db, owner=owner, actor_id=ctx.user.id, artefact_type=artefact_type, artefact_id=record.id,
            review_date=change.review_date, reviewer=reviewer_of(existing), today=effective_today(),
        )
    except ValueError as exc:
        raise RecordCellError(str(exc)) from exc
