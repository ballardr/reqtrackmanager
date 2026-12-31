"""
Module: services.engagement

Shared helpers for per-record subscriptions (the generic `routers.record_subscriptions` and the requirement and
change request routes use them for every registered record type) and for the comment counts of the records that list
one. A comment, its files and its reactions are the shared `record_comments` rows (`services.module_attachments`,
`services.record_comments`).
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.engagement import Subscription
from app.models.enums import PrincipalType
from app.models.project import FavoriteProject, Project
from app.models.record_comment import RecordComment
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


def subscribe(
    db: Session, user_id: UUID, entity_type: str, entity_id: UUID, *,
    project_id: UUID | None = None, organization_id: UUID | None = None, commit: bool = True,
) -> None:
    """Subscribes a user to a record (idempotent).

    Args:
        db: Active session.
        user_id: The subscribing user.
        entity_type: The record's registered artefact type.
        entity_id: The record.
        project_id: The record's project; give this or `organization_id`, never both.
        organization_id: The owning organisation of a record that has no project.
        commit: False when the caller commits (a comment that subscribes its author).
    """
    if not is_subscribed(db, user_id, entity_type, entity_id):
        db.add(Subscription(
            subscriber_type=PrincipalType.USER.value, subscriber_id=user_id, entity_type=entity_type, entity_id=entity_id,
            project_id=project_id, organization_id=organization_id,
        ))
        db.flush()
        if commit:
            db.commit()


def unsubscribe(db: Session, user_id: UUID, entity_type: str, entity_id: UUID) -> None:
    """Removes a user's own subscription to a record (a no-op when there is none)."""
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


def add_watcher_row(
    db: Session, watcher: PrincipalRef, entity_type: str, entity_id: UUID, *,
    project_id: UUID | None = None, organization_id: UUID | None = None,
) -> Subscription:
    """Subscribes a principal to a record (idempotent), owned as `subscribe` states. The caller has validated the
    principal and the actor's right."""
    existing = db.scalar(select(Subscription).where(
        Subscription.subscriber_type == watcher.type.value, Subscription.subscriber_id == watcher.id,
        Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
    ))
    if existing is not None:
        return existing
    subscription = Subscription(
        subscriber_type=watcher.type.value, subscriber_id=watcher.id, entity_type=entity_type, entity_id=entity_id,
        project_id=project_id, organization_id=organization_id,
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
    db: Session, project: Project, entity_type: str, entity_id: UUID, watcher: PrincipalRef, actor: User,
    *, owner_project_id: UUID | None,
) -> list[PrincipalOut]:
    """Adds a user or group as a watcher of a record seen through `project`, audit-logs and commits.

    `owner_project_id` is the record's own project, or `None` for a record the project's organisation owns (it is
    then owned by the organisation). A requirement, change request or any project record passes its project.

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
    add_watcher_row(
        db, watcher, entity_type, entity_id,
        project_id=owner_project_id, organization_id=None if owner_project_id else project.organization_id,
    )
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


def add_organization_watching(
    db: Session, organization_id: UUID, entity_type: str, entity_id: UUID, watcher: PrincipalRef, actor: User,
) -> list[PrincipalOut]:
    """Adds a user or group as a watcher of a record the organisation owns, audit-logs and commits.

    The organisation-level counterpart of `add_watching`: a record the organisation owns has no project, so the
    watcher must belong to the organisation and cannot be a project group.

    Raises:
        HTTPException: 400 for a user outside the organisation, a group of another organisation or a project group.
    """
    validate_principal(db, watcher, organization_id=organization_id, project_id=None, field="watcher")
    already_watching = any(w.id == watcher.id and w.type == watcher.type for w in watching_out(db, entity_type, entity_id))
    add_watcher_row(db, watcher, entity_type, entity_id, organization_id=organization_id)
    if not already_watching:
        log_event(
            db, entity_type=entity_type, entity_id=entity_id, action="watcher_added", actor_id=actor.id,
            organization_id=organization_id, detail={"watcher": {"type": watcher.type.value, "id": str(watcher.id)}},
        )
    db.commit()
    return watching_out(db, entity_type, entity_id)


def remove_organization_watching(
    db: Session, organization_id: UUID, entity_type: str, entity_id: UUID, watcher: PrincipalRef, actor: User,
) -> list[PrincipalOut]:
    """Removes a user or group from the watchers of a record the organisation owns (a no-op when it was not
    watching), audit-logs and commits."""
    if remove_watcher_row(db, watcher, entity_type, entity_id):
        log_event(
            db, entity_type=entity_type, entity_id=entity_id, action="watcher_removed", actor_id=actor.id,
            organization_id=organization_id, detail={"watcher": {"type": watcher.type.value, "id": str(watcher.id)}},
        )
    db.commit()
    return watching_out(db, entity_type, entity_id)


def remove_subscriptions_and_favorites_for_projects(
    db: Session, user_id: UUID, project_ids: list[UUID], *, organization_id: UUID | None = None,
) -> None:
    """Deletes a user's `Subscription` rows for any record under the given projects (and, when
    `organization_id` is given, for any record that organisation owns), and their `FavoriteProject` rows for those
    projects.

    Call this whenever a user loses access to a project or organisation
    (leaving, having a role revoked, being deactivated) — a stale subscription would keep listing the person as a
    watcher of a record they can no longer open. The notice sender also checks that each recipient may open the
    record, so no content reaches them meanwhile.
    """
    if project_ids:
        db.execute(
            delete(Subscription).where(
                Subscription.subscriber_type == PrincipalType.USER.value, Subscription.subscriber_id == user_id,
                Subscription.project_id.in_(project_ids),
            )
        )
        db.execute(
            delete(FavoriteProject).where(
                FavoriteProject.user_id == user_id, FavoriteProject.project_id.in_(project_ids)
            )
        )
    if organization_id is not None:
        db.execute(
            delete(Subscription).where(
                Subscription.subscriber_type == PrincipalType.USER.value, Subscription.subscriber_id == user_id,
                Subscription.organization_id == organization_id,
            )
        )


def forget_record_subscriptions(db: Session, artefact_type: str, record_id: UUID) -> None:
    """Removes every subscription to a record being deleted (no foreign key reaches a record, so a delete path calls
    this beside `forget_record_comments`). Does not commit."""
    db.execute(delete(Subscription).where(Subscription.entity_type == artefact_type, Subscription.entity_id == record_id))


def get_subscriber_ids(db: Session, entity_type: str, entity_id: UUID, *, exclude_user_id: UUID | None = None) -> set[UUID]:
    """The users to notify for a record: each subscribed user and each member of a watching group, as they are now
    (so a membership change takes effect at once), limited to active users and, for a group, to people who hold a
    role on the record's project (a group can include people with no access to it; a direct subscription is deleted
    when its user loses access).

    Args:
        db: Active session (read only).
        entity_type: The record's registered artefact type.
        entity_id: The record.
        exclude_user_id: A user never returned (the author of the comment being announced).

    Returns:
        The user ids; whether each may open the record is the sender's check (`record_notices`).
    """
    rows = db.execute(  # query-order-ok: rows are collected into sets of ids
        select(Subscription.subscriber_type, Subscription.subscriber_id, Subscription.project_id).where(
            Subscription.entity_type == entity_type, Subscription.entity_id == entity_id,
        )
    ).all()
    if not rows:
        return set()
    excluded = [exclude_user_id] if exclude_user_id is not None else []
    users = [PrincipalRef(type=PrincipalType.USER, id=ident) for kind, ident, _p in rows if kind == PrincipalType.USER.value]
    groups = [PrincipalRef(type=PrincipalType(kind), id=ident) for kind, ident, _p in rows if kind != PrincipalType.USER.value]
    found = principal_recipients(db, users, exclude=excluded)
    if groups:
        members = principal_recipients(db, groups, exclude=excluded)
        for project_id in {project_id for _t, _i, project_id in rows if project_id is not None}:
            members &= get_project_member_user_ids(db, project_id)
        found |= members
    return found
