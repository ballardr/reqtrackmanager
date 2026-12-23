"""
Module: services.link_requests

A request, from a person who may not change a link, that the holders of the Link permission remove it or confirm it.

Responsibilities:
- Validate a request (`request_link_change`): the record and the link are visible to the person, the person cannot
  change the link themselves now, the action applies to the link, and a reason is given.
- Record one audit event (`change_requested`) in each project the link touches, carrying the action and the reason.
- Tell the holders of the Link permission on the record's type, after the commit (`send_link_request_notice`), and the
  project's managers when nobody holds it.

Design decisions:
- A request changes nothing and is stored nowhere but the audit trail and the notifications, so it needs no right
  beyond seeing the record: a person who can see a wrong link can say so. A person who may change the link
  themselves is refused with the way forward, so a request never replaces an available action.
- The person who may remove a link in a project that requires a change request for an approved requirement uses that
  change request; this request is for a person whose own rights stop at the link (the Link permission or the default
  role on an unlocked record), and for confirmation, which a change request cannot carry.
- The recipients are found after the commit (`services.after_commit`), as for the approval notices: asking each
  candidate's permissions costs statements in proportion to the project's members.
- A recipient is told only about a record they may already open, and a far end they may not open is not named.
- The reason is the requester's own words and is kept in the audit event and the notification, as a comment is.

Dependencies: `services.link_authoring`, `services.link_graph`, `services.record_notices`, `services.notifications`,
`services.after_commit`, `services.audit`.
"""

from __future__ import annotations

import enum
import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.notification import NotificationType
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.services import after_commit, notifications
from app.services.codes import qualified_label
from app.services.link_authoring import (
    audit_link,
    other_end_project,
    require_page_artefact,
    touching_link_or_404,
)
from app.services.link_graph import ArtefactResolver, is_locked_requirement
from app.services.rbac import get_effective_project_managers, memoize_user_lookups
from app.services.record_notices import Place, active_users, project_audience, readable

logger = logging.getLogger(__name__)

#: The most characters of a reason.
MAX_REASON = 500


class LinkChange(str, enum.Enum):
    """What the requester asks the Link holders to do: remove the link, or confirm it (clear its note or review mark)."""

    REMOVE = "remove"
    CONFIRM = "confirm"


def _may_change_directly(
    db: Session, resolver: ArtefactResolver, artefact_type: str, link: ArtefactLink,
) -> bool:
    """Whether the person holds the Link permission on the type, or the default role on a record whose ends are not
    approved requirements: the cases in which the link's own actions are open to them."""
    if resolver.can_link(artefact_type):
        return True
    if not resolver.has_default_link_role(artefact_type):
        return False
    return not any(
        is_locked_requirement(db, end_type, end_id)
        for end_type, end_id in ((link.source_type, link.source_id), (link.target_type, link.target_id))
    )


def request_link_change(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    artefact_type: str,
    artefact_id: uuid.UUID,
    link_id: uuid.UUID,
    action: LinkChange,
    reason: str,
) -> None:
    """Records a request that the Link holders remove or confirm a link touching the page record, and queues the notices.

    Args:
        db: Active session; the audit event is added and the notice queued, nothing is committed.
        project: The project the request is scoped to (membership already checked).
        user_id: The requester.
        artefact_type / artefact_id: The page record; the link must touch it.
        link_id: The link.
        action: Remove or confirm.
        reason: Why, in the requester's words (stripped; 1 to `MAX_REASON` characters).

    Raises:
        HTTPException: 404 the record is not visible or the link does not touch it; 400 the reason is empty or too
            long, or a removal names a structural link or one that belongs to its own action; 409 the person may change
            the link themselves, or a confirmation names a link with no note and no review mark.
    """
    reason = reason.strip()
    if not reason or len(reason) > MAX_REASON:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Give a reason of between 1 and {MAX_REASON} characters.",
        )
    resolver = ArtefactResolver(db, project, user_id)
    require_page_artefact(db, resolver, project, artefact_type, artefact_id)
    link = touching_link_or_404(db, link_id, artefact_type, artefact_id)
    other_project = other_end_project(db, project, user_id, link, artefact_type, artefact_id)
    if _may_change_directly(db, resolver, artefact_type, link):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "You can change this link yourself, so there is no one to ask.",
        )
    if action is LinkChange.CONFIRM:
        if link.note is None and link.review_end is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This link was not carried over and is not marked for review, so there is nothing to confirm.",
            )
    else:
        if link.link_type_id is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This is a structural link (such as an action's membership of a requirement) and is managed from its own section.",
            )
        link_type = db.get(RequirementLinkTypeDefinition, link.link_type_id)
        if link_type is not None and link_type.dedicated_endpoint:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f'"{link_type.forward_name}" links belong to their own action and cannot be removed here.',
            )
    audit_link(
        db, link, action="change_requested", actor_id=user_id, projects=(project, other_project),
        via_detail={"requested": action.value, "reason": reason},
    )
    after_commit.defer(
        db, send_link_request_notice, project.id, artefact_type, artefact_id, link.id, action.value, user_id, reason,
    )


def _recipients(db: Session, project: Project, artefact_type: str, record_id: uuid.UUID, requester_id: uuid.UUID) -> list[User]:
    """The people to ask: those holding the Link permission on the type, else the project's managers (who can grant it)."""
    place = Place(project, project.organization_id, project.code, None)
    with memoize_user_lookups():
        candidates = [user for user in active_users(db, project_audience(db, project)) if user.id != requester_id]
        holders = [
            user for user in candidates
            if ArtefactResolver(db, project, user.id).can_link(artefact_type)
            and readable(db, place, user.id, artefact_type, record_id) is not None
        ]
        if holders:
            return holders
        managers = get_effective_project_managers(db, project.id)
        return [
            user for user in candidates
            if user.id in managers and readable(db, place, user.id, artefact_type, record_id) is not None
        ]


def send_link_request_notice(
    project_id: uuid.UUID, artefact_type: str, record_id: uuid.UUID, link_id: uuid.UUID, action: str,
    requester_id: uuid.UUID, reason: str,
) -> None:
    """The deferred job of `request_link_change`: stores one notification per recipient.

    Opens its own session. Does nothing when the project, the requester, the record or the link no longer exists.

    Args:
        project_id: The project of the page record.
        artefact_type / record_id: The page record.
        link_id: The link the request names.
        action: `remove` or `confirm`.
        requester_id: The person asking, never told.
        reason: The requester's reason.
    """
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        requester = db.get(User, requester_id)
        link = db.get(ArtefactLink, link_id)
        if project is None or requester is None or link is None:
            return
        link_type = db.get(RequirementLinkTypeDefinition, link.link_type_id) if link.link_type_id else None
        page_is_source = (link.source_type, link.source_id) == (artefact_type, record_id)
        phrase = None if link_type is None else (link_type.forward_name if page_is_source else link_type.reverse_name)
        far = (link.target_type, link.target_id) if page_is_source else (link.source_type, link.source_id)
        place = Place(project, project.organization_id, project.code, None)
        verb = "remove" if action == LinkChange.REMOVE.value else "confirm"
        for user in _recipients(db, project, artefact_type, record_id, requester_id):
            page = readable(db, place, user.id, artefact_type, record_id)
            if page is None:
                continue
            seen = ArtefactResolver(db, project, user.id)
            seen.resolve({far[0]: {far[1]}})
            far_summary = seen.visible(far)
            far_name = "a record you cannot open" if far_summary is None else qualified_label(far_summary.label, project.code)
            mark = "" if link.review_end is None else " It is marked for review."
            notifications.notify(
                db, user, notification_type=NotificationType.LINK_CHANGE_REQUESTED,
                title=f"Link change requested: {qualified_label(page.label, project.code)}"[:255],
                body=(
                    f"{requester.display_name} asks you to {verb} the link"
                    f"{'' if phrase is None else f' “{phrase}”'} to {far_name}.{mark} Reason: {reason}"
                ),
                project_id=project.id, entity_type=artefact_type, entity_id=str(record_id), actor_id=requester_id,
            )
        db.commit()
