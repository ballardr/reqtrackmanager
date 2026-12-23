"""
Module: services.record_notices

The one sender of the notices every record type gets without writing its own: an approval request, an approval
decision and a new comment.

Responsibilities:
- Tell the people who may approve a record that it awaits approval, when a move takes it to the step before a gated
  state (`queue_move_notice`, called by `services.lifecycles.check_move`).
- Tell a record's author and owners when it is approved or refused (the same call).
- Tell a record's subscribers and owners about a new comment (`queue_comment_notice`, called by the two
  comment-writing services), and subscribe a person to a record when they make their first comment on it.
- Read who is acting from the session (`services.acting_user`), so a move needs no extra argument.

Design decisions:
- The recipients are found after the commit (`services.after_commit`), in the job's own session: working out who may
  approve asks the type's own entry guard of each candidate, which costs statements in proportion to the people in the
  project, and a write request does not pay for that. Delivery is at most once, as for notification email.
- A person is told only about a record they may already open (the link graph's visibility rule for a project record,
  the type's `view` permission for an organisation-owned one), and never about their own action.
- The approvers are the people for whom the type's own `entry_guard` accepts a move into the gated state, so each type
  keeps its one approval rule (a role, a permission, a policy, a module role). A creator whom approval separation bars
  from approving is not told.
- A baseline that moves many records at once (`services.lifecycles.moves_checked`) sends no per-record notice; the
  stage notices describe it.
- A type that sends its own notices says why in `LifecycleDefinition.notifies_itself` and gets none of these.
- A record owned by the organisation notifies through `Notification.organization_id`, which the notification target
  resolves to the organisation page of the record.
- A comment notice goes to the record's subscribers (`services.engagement`: users, and the members of watching
  groups) and its owners. A person's first comment on a record subscribes them, so they hear of the replies until
  they unsubscribe; a later comment never subscribes again, so an unsubscribe holds. Subscribing is part of the
  comment's own transaction; only the sending is deferred.

Dependencies: `services.lifecycles`, `services.notifications`, `services.principals`, `services.link_graph`,
`services.approval_separation`, `services.engagement`, `modules.registry`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.enums import OrgRole
from app.models.notification import NotificationType
from app.models.organization import Organization, UserOrgRole
from app.models.project import Project
from app.models.record_comment import RecordComment
from app.models.user import User
from app.modules.registry import (
    ArtefactSummary,
    LifecycleDefinition,
    get_lifecycles,
    get_organization_artefact_summary,
)
from app.schemas.principal import PrincipalRef
from app.services import after_commit, approval_separation, engagement, notifications
from app.services.acting_user import acting_user_id
from app.services.codes import qualified_label
from app.services.link_graph import ArtefactResolver
from app.services.principals import (
    all_principal_references,
    principal_recipients,
    principal_ref,
    reference_columns,
)
from app.services.rbac import get_effective_org_roles, get_project_member_user_ids, memoize_user_lookups

logger = logging.getLogger(__name__)

_QUEUED_KEY = "record_notices_queued"

REQUESTED = "requested"
APPROVED = "approved"
REFUSED = "refused"

#: Principal fields that name the people answerable for a record.
_OWNER_FIELDS = frozenset({"owner", "assignee"})
#: The most characters of a comment quoted in its notification.
_EXCERPT = 200


def classify_move(
    definition: LifecycleDefinition, disabled: frozenset[str], current: str, target: str,
) -> tuple[str, str] | None:
    """What a forward move means for approval, from the path alone.

    Args:
        definition: The type's state path.
        disabled: The states the project turned off.
        current: The state the record leaves.
        target: The state it enters.

    Returns:
        `("requested", gated state)` when `target` is on the path and the gated state is its next step, so the record
        now awaits approval; `("approved", target)` when `target` is a gated state on the path; `("refused", target)`
        when it is one of the type's refusal states; otherwise `None`.
    """
    from app.services.lifecycles import effective_moves

    path = definition.path
    if target in definition.refusal_states:
        return REFUSED, target
    if target in definition.gated and target in path:
        return APPROVED, target
    if target not in path or target in definition.gated:
        return None
    if path.index(target) <= (path.index(current) if current in path else 0):
        return None
    reachable = effective_moves(definition, disabled, target)
    for gated in definition.gated:
        if gated in path and gated in reachable:
            return REQUESTED, gated
    return None


def queue_move_notice(
    db: Session, *, project_id: uuid.UUID | None, artefact_type: str, record_id: uuid.UUID | None,
    definition: LifecycleDefinition, disabled: frozenset[str], current: str, target: str,
) -> None:
    """Queues the notice a move earns, to be sent once the request commits.

    Does nothing for a move that earns none, for a type that sends its own notices, for a baseline's bulk moves and
    for a record with no id. Asking twice for the same move in one request queues it once.

    Args:
        db: The request's session; the work is released by its commit and dropped if it does not commit.
        project_id: The record's project, `None` for a record the organisation owns.
        artefact_type: The registered record type.
        record_id: The record.
        definition: The type's state path.
        disabled: The states the project turned off.
        current: The state the record leaves.
        target: The state it enters.
    """
    from app.services.lifecycles import MOVES_CHECKED_KEY

    if record_id is None or definition.notifies_itself or db.info.get(MOVES_CHECKED_KEY):
        return
    kind = classify_move(definition, disabled, current, target)
    if kind is None:
        return
    queued: set[tuple] = db.info.setdefault(_QUEUED_KEY, set())
    key = (artefact_type, record_id, target)
    if key in queued:
        return
    queued.add(key)
    after_commit.defer(
        db, send_move_notice, kind[0], kind[1], artefact_type, record_id, project_id, current, target,
        acting_user_id(db),
    )


def requests_on_creation(definition: LifecycleDefinition) -> bool:
    """Whether a new record of the type already awaits approval: the gated state is the step right after the first one.

    Args:
        definition: The type's state path.

    Returns:
        `True` when the path's second state is gated and the type does not send its own notices.
    """
    return len(definition.path) > 1 and definition.path[1] in definition.gated and not definition.notifies_itself


def queue_creation_notice(db: Session, *, project_id: uuid.UUID | None, artefact_type: str, record_id: uuid.UUID) -> None:
    """Queues the approval request of a record created into the step before its gated state, to be sent once the request commits.

    Does nothing for a type whose path does not put the gate straight after its first state (`requests_on_creation`).

    Args:
        db: The request's session; the work is released by its commit and dropped if it does not commit.
        project_id: The record's project, `None` for a record the organisation owns.
        artefact_type: The registered record type.
        record_id: The new record.
    """
    found = get_lifecycles().get(artefact_type)
    if found is None or not requests_on_creation(found[1]):
        return
    definition = found[1]
    after_commit.defer(
        db, send_move_notice, REQUESTED, definition.path[1], artefact_type, record_id, project_id, "", definition.path[0],
        acting_user_id(db),
    )


def queue_comment_notice(db: Session, comment_id: uuid.UUID) -> None:
    """Subscribes the commenter on their first comment on the record and queues the notice of the comment, to be sent
    once the request commits.

    Args:
        db: The session that added the comment.
        comment_id: The comment (already flushed).
    """
    comment = db.get(RecordComment, comment_id)
    if comment is not None:
        subscribe_first_time_commenter(db, comment)
    after_commit.defer(db, send_comment_notice, comment_id)


def subscribe_first_time_commenter(db: Session, comment: RecordComment) -> None:
    """Subscribes the comment's author to its record unless they have commented on it before.

    A person who unsubscribed after their first comment is not subscribed again by a later one. Adds the row to the
    session without committing.

    Args:
        db: The session that added the comment.
        comment: The new comment (flushed).
    """
    if comment.author_id is None:
        return
    earlier = db.scalar(
        select(RecordComment.id).where(
            RecordComment.artefact_type == comment.artefact_type, RecordComment.record_id == comment.record_id,
            RecordComment.author_id == comment.author_id, RecordComment.id != comment.id,
        ).limit(1)
    )
    if earlier is None:
        engagement.subscribe(
            db, comment.author_id, comment.artefact_type, comment.record_id,
            project_id=comment.project_id, organization_id=comment.organization_id, commit=False,
        )


@dataclass(frozen=True)
class Place:
    """Where a record lives and how its notices are worded.

    Attributes:
        project: The record's project, `None` for a record the organisation owns.
        organization_id: The owning organisation.
        owner_code: The code that qualifies the record's own: the project's, or the organisation's.
        creator_id: The record's creator, when the type records one.
    """

    project: Project | None
    organization_id: uuid.UUID
    owner_code: str
    creator_id: uuid.UUID | None


def place_of_row(db: Session, row: object, project_id: uuid.UUID | None) -> Place | None:
    """The `Place` of a record row, or `None` when its project or organisation no longer exists."""
    organization_id = getattr(row, "organization_id", None)
    creator_id = getattr(row, "creator_id", None)
    if project_id is not None:
        project = db.get(Project, project_id)
        if project is None:
            return None
        return Place(project, project.organization_id, project.code, creator_id)
    if organization_id is None:
        return None
    organization = db.get(Organization, organization_id)
    return None if organization is None else Place(None, organization.id, organization.code, creator_id)


def owner_refs(db: Session, artefact_type: str, record_id: uuid.UUID) -> list[PrincipalRef]:
    """The users and groups a record names as its owner (or assignee), from every declared principal field.

    Args:
        db: Active session (read only).
        artefact_type: The registered record type.
        record_id: The record.

    Returns:
        The principals, in no particular order; empty for a type that declares no such field.
    """
    refs: list[PrincipalRef] = []
    for reference in all_principal_references():
        if reference.field not in _OWNER_FIELDS or reference.audit_entity_type != artefact_type or reference.multi_valued:
            continue
        type_column, id_column = reference_columns(reference)
        conditions = [getattr(reference.model, reference.record_id_field) == record_id]
        if reference.live_filter is not None:
            conditions.append(reference.live_filter())
        for type_value, principal_id in db.execute(  # query-order-ok: collected into a set of recipients
            select(type_column, id_column).where(*conditions)
        ):
            ref = principal_ref(type_value, principal_id)
            if ref is not None:
                refs.append(ref)
    return refs


def readable(
    db: Session, place: Place, user_id: uuid.UUID, artefact_type: str, record_id: uuid.UUID,
) -> ArtefactSummary | None:
    """The record's summary when the person may open it, else `None`: the link graph's visibility rule for a project
    record, membership of the organisation (with the module enabled) for one the organisation owns, as the
    organisation's own endpoints require."""
    if place.project is not None:
        resolver = ArtefactResolver(db, place.project, user_id)
        resolver.resolve({artefact_type: {record_id}})
        return resolver.visible((artefact_type, record_id))
    if not get_effective_org_roles(db, user_id, place.organization_id):
        return None
    return get_organization_artefact_summary(db, place.organization_id, artefact_type, record_id)


def active_users(db: Session, user_ids: Iterable[uuid.UUID]) -> list[User]:
    """The active, unarchived, unbanned users among `user_ids`, by id."""
    ids = set(user_ids)
    if not ids:
        return []
    return list(db.scalars(
        select(User).where(
            User.id.in_(ids), User.is_active.is_(True), User.is_archived.is_(False), User.is_banned.is_(False),
        ).order_by(User.id)
    ))


def project_audience(db: Session, project: Project) -> set[uuid.UUID]:
    """The people who might hold a right over a project's records: its members and its organisation's administrators."""
    admins = db.scalars(select(UserOrgRole.user_id).where(
        UserOrgRole.organization_id == project.organization_id, UserOrgRole.role == OrgRole.ORG_ADMIN,
    ))
    return get_project_member_user_ids(db, project.id) | set(admins)


def _approver_pool(db: Session, place: Place) -> set[uuid.UUID]:
    """The people who might hold an approval right: a project's members and its organisation's administrators, or every
    member of the organisation for a record it owns."""
    if place.project is not None:
        return project_audience(db, place.project)
    return set(db.scalars(select(UserOrgRole.user_id).where(UserOrgRole.organization_id == place.organization_id)))


def _may_approve(
    db: Session, definition: LifecycleDefinition, place: Place, user: User, record_id: uuid.UUID, gated: str,
) -> bool:
    """Whether the type's own guard lets `user` move the record into the gated state."""
    try:
        if place.project is not None:
            if definition.entry_guard is None:
                return False
            definition.entry_guard(db, user, place.project, record_id, gated)
        else:
            if definition.organization_entry_guard is None:
                return False
            definition.organization_entry_guard(db, user, place.organization_id, record_id, gated)
    except HTTPException:
        return False
    return True


def _approvers(
    db: Session, definition: LifecycleDefinition, place: Place, artefact_type: str, record_id: uuid.UUID, gated: str,
    actor_id: uuid.UUID | None,
) -> list[tuple[User, ArtefactSummary]]:
    """The people to ask for approval, each with the record's summary as they see it."""
    found: list[tuple[User, ArtefactSummary]] = []
    separated = (
        place.creator_id is not None and not approval_separation.may_self_approve(
            db, user_id=place.creator_id, artefact_type=artefact_type, organization_id=place.organization_id,
            project_id=place.project.id if place.project is not None else None,
        )
    )
    with memoize_user_lookups():
        for user in active_users(db, _approver_pool(db, place)):
            if user.id == actor_id or (separated and user.id == place.creator_id):
                continue
            if not _may_approve(db, definition, place, user, record_id, gated):
                continue
            summary = readable(db, place, user.id, artefact_type, record_id)
            if summary is not None:
                found.append((user, summary))
    return found


def approvers_awaiting(
    db: Session, definition: LifecycleDefinition, place: Place, artefact_type: str, record_id: uuid.UUID, current: str,
) -> list[tuple[User, ArtefactSummary]]:
    """The people who may approve a record in `current`, the step before a gated state, each with the record's summary as
    they see it.

    Args:
        db: Active session (read only).
        definition: The type's lifecycle.
        place: Where the record lives (`place_of_row`).
        artefact_type: The registered record type.
        record_id: The record.
        current: The state the record is in.

    Returns:
        The approvers of the first gated state the record can move to from `current`; empty when it cannot reach one.
    """
    gated = sorted(set(definition.gated) & set(definition.transitions.get(current, frozenset())))
    if not gated:
        return []
    return _approvers(db, definition, place, artefact_type, record_id, gated[0], None)


def send_move_notice(
    kind: str, gated: str, artefact_type: str, record_id: uuid.UUID, project_id: uuid.UUID | None, current: str,
    target: str, actor_id: uuid.UUID | None,
) -> None:
    """The deferred job of `queue_move_notice`: works out the recipients and stores their notifications.

    Opens its own session. Does nothing when the type, record or its place no longer exists.

    Args:
        kind: `requested`, `approved` or `refused` (`classify_move`).
        gated: The gated state the approval concerns.
        artefact_type: The registered record type.
        record_id: The record.
        project_id: The record's project, `None` for a record the organisation owns.
        current: The state the record left.
        target: The state it entered.
        actor_id: The person who made the move, never told.
    """
    found = get_lifecycles().get(artefact_type)
    if found is None or found[1].record_model is None:
        return
    definition = found[1]
    with SessionLocal() as db:
        row = db.get(definition.record_model, record_id)
        place = None if row is None else place_of_row(db, row, project_id)
        if place is None:
            return
        labels = definition.labels
        if kind == REQUESTED:
            recipients = _approvers(db, definition, place, artefact_type, record_id, gated, actor_id)
            notification_type = NotificationType.RECORD_APPROVAL_REQUESTED
            title_prefix = "Approval requested"
            body = f"{definition.label} is {labels.get(target, target)} and awaits approval."
        else:
            people = [principal_ref("user", place.creator_id), *owner_refs(db, artefact_type, record_id)]
            recipients = []
            for user in active_users(db, principal_recipients(db, people, exclude=[actor_id] if actor_id else [])):
                summary = readable(db, place, user.id, artefact_type, record_id)
                if summary is not None:
                    recipients.append((user, summary))
            notification_type = NotificationType.RECORD_DECIDED
            title_prefix = labels.get(target, target)
            body = f"{definition.label} moved from {labels.get(current, current)} to {labels.get(target, target)}."
        for user, summary in recipients:
            notifications.notify(
                db, user, notification_type=notification_type,
                title=f"{title_prefix}: {qualified_label(summary.label, place.owner_code)}"[:255], body=body,
                project_id=place.project.id if place.project is not None else None,
                organization_id=None if place.project is not None else place.organization_id,
                entity_type=artefact_type, entity_id=str(record_id), actor_id=actor_id,
            )
        db.commit()


def send_comment_notice(comment_id: uuid.UUID) -> None:
    """The deferred job of `queue_comment_notice`: tells the record's subscribers and owners.

    Opens its own session. Does nothing when the comment or its record's place no longer exists.

    Args:
        comment_id: The comment.
    """
    with SessionLocal() as db:
        comment = db.get(RecordComment, comment_id)
        if comment is None:
            return
        place = _comment_place(db, comment)
        if place is None:
            return
        author_ids = [comment.author_id] if comment.author_id is not None else []
        owners = principal_recipients(db, owner_refs(db, comment.artefact_type, comment.record_id), exclude=author_ids)
        owners |= engagement.get_subscriber_ids(
            db, comment.artefact_type, comment.record_id, exclude_user_id=comment.author_id,
        )
        author = db.get(User, comment.author_id)
        excerpt = comment.body[:_EXCERPT]
        for user in active_users(db, owners):
            summary = readable(db, place, user.id, comment.artefact_type, comment.record_id)
            if summary is None:
                continue
            notifications.notify(
                db, user, notification_type=NotificationType.COMMENT_ADDED,
                title=f"New comment on {qualified_label(summary.label, place.owner_code)}"[:255], body=excerpt,
                project_id=place.project.id if place.project is not None else None,
                organization_id=None if place.project is not None else place.organization_id,
                entity_type=comment.artefact_type, entity_id=str(comment.record_id),
                actor_id=author.id if author is not None else None,
            )
        db.commit()


def _comment_place(db: Session, comment: RecordComment) -> Place | None:
    """The `Place` of the record a comment is on, from the owner columns the comment itself carries."""
    if comment.project_id is not None:
        project = db.get(Project, comment.project_id)
        return None if project is None else Place(project, project.organization_id, project.code, None)
    if comment.organization_id is not None:
        organization = db.get(Organization, comment.organization_id)
        return None if organization is None else Place(None, organization.id, organization.code, None)
    return None

