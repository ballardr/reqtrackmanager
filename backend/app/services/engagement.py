"""
Module: services.engagement

Shared helpers for per-entity subscriptions (used by the requirements and change-requests routers; they work
identically for both entity types) and for the comment counts of the records that list one. A comment, its files and
its reactions are the shared `record_comments` rows (`services.module_attachments`, `services.record_comments`).
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.change_request import ChangeRequest
from app.models.engagement import Subscription
from app.models.enums import PrincipalType
from app.models.project import FavoriteProject, Project
from app.models.record_comment import RecordComment
from app.models.requirement import Requirement
from app.models.user import User
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.services.audit import log_event
from app.services.principals import principal_labels, principal_recipients, validate_principal
from app.services.rbac import get_project_member_user_ids


def get_comment_count(db: Session, artefact_type: str, record_id: UUID) -> int:
    """Returns how many discussion comments exist on a record (a requirement, change request or action).

    Backs the list-view "has comments" badge (mock's discussion indicator).
    """
    return db.scalar(
        select(func.count(RecordComment.id)).where(
            RecordComment.artefact_type == artefact_type, RecordComment.record_id == record_id
        )
    ) or 0


def get_comment_counts(db: Session, artefact_type: str, record_ids: Collection[UUID]) -> dict[UUID, int]:
    """`get_comment_count` for many records in one query, for list views.

    Returns:
        Comment count per record id; records with no comments are absent.
    """
    if not record_ids:
        return {}
    return dict(db.execute(
        select(RecordComment.record_id, func.count(RecordComment.id)).where(
            RecordComment.artefact_type == artefact_type, RecordComment.record_id.in_(set(record_ids)),
        ).group_by(RecordComment.record_id)
    ).tuples().all())


def _own_subscription(user_id: UUID, entity_type: str, entity_id: UUID):
    """The condition selecting a user's own (direct) subscription to an entity."""
    return (
        Subscription.subscriber_type == PrincipalType.USER.value,
        Subscription.subscriber_id == user_id,
        Subscription.entity_type == entity_type,
        Subscription.entity_id == entity_id,
    )


def is_subscribed(db: Session, user_id: UUID, entity_type: str, entity_id: UUID) -> bool:
    """True when the user subscribed themselves (a group they watch through is listed with the other watchers,
    `list_watchers`)."""
    return db.scalar(select(Subscription.id).where(*_own_subscription(user_id, entity_type, entity_id))) is not None


def subscribed_ids(db: Session, user_id: UUID, entity_type: str, entity_ids: Collection[UUID]) -> set[UUID]:
    """`is_subscribed` for many entities of one type in one query, for list views."""
    if not entity_ids:
        return set()
    return set(db.scalars(select(Subscription.entity_id).where(
        Subscription.subscriber_type == PrincipalType.USER.value, Subscription.subscriber_id == user_id,
        Subscription.entity_type == entity_type, Subscription.entity_id.in_(set(entity_ids)),
    )))


def subscribe(db: Session, user_id: UUID, entity_type: str, entity_id: UUID) -> None:
    if not is_subscribed(db, user_id, entity_type, entity_id):
        db.add(Subscription(
            subscriber_type=PrincipalType.USER.value, subscriber_id=user_id, entity_type=entity_type, entity_id=entity_id,
        ))
        db.commit()


def unsubscribe(db: Session, user_id: UUID, entity_type: str, entity_id: UUID) -> None:
    existing = db.scalar(select(Subscription).where(*_own_subscription(user_id, entity_type, entity_id)))
    if existing is not None:
        db.delete(existing)
        db.commit()


def list_watchers(db: Session, entity_type: str, entity_id: UUID) -> list[Subscription]:
    """Every subscription on an entity (users, organisation groups and project groups), oldest first."""
    return list(db.scalars(
        select(Subscription).where(
            Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
        ).order_by(Subscription.created_at)
    ).all())


def add_watcher_row(db: Session, watcher: PrincipalRef, entity_type: str, entity_id: UUID) -> Subscription:
    """Subscribes a principal to an entity (idempotent). The caller has validated the principal and the actor's right."""
    existing = db.scalar(select(Subscription).where(
        Subscription.subscriber_type == watcher.type.value, Subscription.subscriber_id == watcher.id,
        Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
    ))
    if existing is not None:
        return existing
    subscription = Subscription(
        subscriber_type=watcher.type.value, subscriber_id=watcher.id, entity_type=entity_type, entity_id=entity_id,
    )
    db.add(subscription)
    db.flush()
    return subscription


def remove_watcher_row(db: Session, watcher: PrincipalRef, entity_type: str, entity_id: UUID) -> bool:
    """Removes a principal's subscription; True when there was one."""
    existing = db.scalar(select(Subscription).where(
        Subscription.subscriber_type == watcher.type.value, Subscription.subscriber_id == watcher.id,
        Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
    ))
    if existing is None:
        return False
    db.delete(existing)
    return True


def watching_out(db: Session, entity_type: str, entity_id: UUID) -> list[PrincipalOut]:
    """The users and groups watching an entity, resolved for display (a group with its current member count)."""
    subscriptions = list_watchers(db, entity_type, entity_id)
    labels = principal_labels(db, [(s.subscriber_type, s.subscriber_id) for s in subscriptions])
    return [labels[(s.subscriber_type, s.subscriber_id)] for s in subscriptions]


def add_watching(
    db: Session, project: Project, entity_type: str, entity_id: UUID, watcher: PrincipalRef, actor: User
) -> list[PrincipalOut]:
    """Adds a user or group as a watcher of a requirement or change request in `project`, audit-logs and commits.

    A user must be able to view the project: a direct subscription is deleted when its user loses access
    (`remove_subscriptions_and_favorites_for_projects`), so one added for a person with none would carry
    the record's comments to someone who cannot read the record.

    Raises:
        HTTPException: 400 for a user outside the organisation or the project, a group of another organisation,
            or a project group of another project.
    """
    validate_principal(db, watcher, organization_id=project.organization_id, project_id=project.id, field="watcher")
    if watcher.type is PrincipalType.USER and watcher.id not in get_project_member_user_ids(db, project.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "watcher must be able to view this project.")
    already_watching = any(w.id == watcher.id and w.type == watcher.type for w in watching_out(db, entity_type, entity_id))
    add_watcher_row(db, watcher, entity_type, entity_id)
    if not already_watching:
        log_event(
            db, entity_type=entity_type, entity_id=entity_id, action="watcher_added", actor_id=actor.id,
            project_id=project.id, detail={"watcher": {"type": watcher.type.value, "id": str(watcher.id)}},
        )
    db.commit()
    return watching_out(db, entity_type, entity_id)


def remove_watching(
    db: Session, project: Project, entity_type: str, entity_id: UUID, watcher: PrincipalRef, actor: User
) -> list[PrincipalOut]:
    """Removes a user or group from an entity's watchers (a no-op when it was not watching), audit-logs and commits."""
    if remove_watcher_row(db, watcher, entity_type, entity_id):
        log_event(
            db, entity_type=entity_type, entity_id=entity_id, action="watcher_removed", actor_id=actor.id,
            project_id=project.id, detail={"watcher": {"type": watcher.type.value, "id": str(watcher.id)}},
        )
    db.commit()
    return watching_out(db, entity_type, entity_id)


def remove_subscriptions_and_favorites_for_projects(db: Session, user_id: UUID, project_ids: list[UUID]) -> None:
    """Deletes a user's `Subscription` rows for any requirement/change
    request under the given projects, and their `FavoriteProject` rows for
    those projects.

    Call this whenever a user loses access to a project or organisation
    (leaving, having a role revoked, being deactivated) — otherwise a stale
    subscription keeps triggering notifications containing real project
    content (a comment excerpt, a change-request title) for an entity the
    user can no longer view at all, since `get_subscriber_ids` has no access
    check of its own and `Notification` rows are visible to their owner
    regardless of the project's current membership.
    """
    if not project_ids:
        return
    # query-order-ok: ids feed an IN list for a delete
    requirement_ids = db.scalars(select(Requirement.id).where(Requirement.project_id.in_(project_ids))).all()
    # query-order-ok: ids feed an IN list for a delete
    cr_ids = db.scalars(select(ChangeRequest.id).where(ChangeRequest.project_id.in_(project_ids))).all()
    entity_ids = list(requirement_ids) + list(cr_ids)
    if entity_ids:
        db.execute(
            delete(Subscription).where(
                Subscription.subscriber_type == PrincipalType.USER.value, Subscription.subscriber_id == user_id,
                Subscription.entity_id.in_(entity_ids),
            )
        )
    db.execute(
        delete(FavoriteProject).where(
            FavoriteProject.user_id == user_id, FavoriteProject.project_id.in_(project_ids)
        )
    )


def get_subscriber_ids(db: Session, entity_type: str, entity_id: UUID, *, exclude_user_id: UUID) -> list[UUID]:
    """Returns the user ids to notify for an entity, excluding the given user
    (typically the comment's own author, who doesn't need a notification
    about their own comment).

    A user subscribed directly is included as before. A watching group contributes its members as
    they are now (so a membership change takes effect at once), limited to active users who can
    still view the entity's project: unlike a direct subscription, which is deleted when its user
    loses access (`remove_subscriptions_and_favorites_for_projects`), a group can include people
    with no access to this project at all.
    """
    rows = db.execute(  # query-order-ok: rows are collected into sets of ids
        select(Subscription.subscriber_type, Subscription.subscriber_id).where(
            Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
        )
    ).all()
    user_ids = {i for t, i in rows if t == PrincipalType.USER.value}
    groups = [PrincipalRef(type=PrincipalType(t), id=i) for t, i in rows if t != PrincipalType.USER.value]
    if groups:
        project_id = db.scalar(
            select(ChangeRequest.project_id).where(ChangeRequest.id == entity_id) if entity_type == "change_request"
            else select(Requirement.project_id).where(Requirement.id == entity_id)
        )
        members = principal_recipients(db, groups)
        if project_id is not None:
            members &= get_project_member_user_ids(db, project_id)
        else:
            members = set()
        user_ids |= members
    user_ids.discard(exclude_user_id)
    return sorted(user_ids)
