"""
Module: services.core_comments

The comment kits of the three core records that carry a discussion thread: Requirement, Change Request and Action. Each
is an `AttachmentKit` over the shared `record_comments` rows, so these comments are stored, attached to, reacted to,
edited and deleted exactly as every module record's are, and only the three differences below are the core types' own.

Responsibilities:
- `REQUIREMENT_COMMENTS`, `CHANGE_REQUEST_COMMENTS`, `ACTION_COMMENTS`: the kits the three comment routers use.
- Follower notification on a new comment (`notify_followers`), for the types that have subscriptions.

Design decisions:
- The record's project managers, project administrators and organisation administrators may delete another person's
  comment (`_project_manager`), because the core types have no per-type `manage` permission to hold.
- A comment is never subject to the record's own lock (a thread is not governed content), so none of these kits is
  checked against a lock.
- Subscriptions exist for requirements and change requests only; an action comment notifies no one.

Dependencies: `services.module_attachments`, `services.engagement`, `services.notifications`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.models.enums import ArtefactType
from app.models.file import RequirementActionFile, RequirementFile
from app.models.notification import NotificationType
from app.models.project import Project
from app.models.record_comment import RecordComment
from app.models.user import User
from app.schemas.requirement import CommentOut
from app.services import engagement, notifications
from app.services.module_attachments import AttachmentKit
from app.services.rbac import can_manage_project_settings


def _project_manager(
    db: Session, user: User, project_id: uuid.UUID | None, organization_id: uuid.UUID | None,
) -> bool:
    """Whether `user` manages the record's project (a project manager or administrator, or an organisation
    administrator); a core record always lives in a project."""
    project = db.get(Project, project_id) if project_id is not None else None
    return project is not None and can_manage_project_settings(db, user, project)


def notify_followers(entity_type: str, noun: str) -> Callable[[Session, RecordComment, Any, User], None]:
    """The `AttachmentKit.on_added` hook that tells a record's followers about a new comment (never its author).

    Args:
        entity_type: The subscription's entity type (`requirement` or `change_request`).
        noun: The record's name inside the notification title, with its article (`a requirement`).
    """

    def hook(db: Session, comment: RecordComment, record: Any, author: User) -> None:
        """Notifies each follower of `record`; adds notifications to the session without committing."""
        for subscriber_id in engagement.get_subscriber_ids(db, entity_type, record.id, exclude_user_id=author.id):
            subscriber = db.get(User, subscriber_id)
            if subscriber is not None:
                notifications.notify(
                    db, subscriber, notification_type=NotificationType.COMMENT_ADDED,
                    title=f"New comment on {noun} you follow", body=comment.body[:200],
                    project_id=record.project_id, entity_type=entity_type, entity_id=str(record.id),
                    actor_id=author.id,
                )

    return hook


REQUIREMENT_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.REQUIREMENT.value, label="Requirement", file_model=RequirementFile,
    fk="requirement_id", comment_out=CommentOut, moderator=_project_manager,
    on_added=notify_followers("requirement", "a requirement"),
)
CHANGE_REQUEST_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.CHANGE_REQUEST.value, label="Change request", file_model=None,
    fk="change_request_id", comment_out=CommentOut, moderator=_project_manager,
    on_added=notify_followers("change_request", "a change request"),
)
ACTION_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.REQUIREMENT_ACTION.value, label="Action", file_model=RequirementActionFile,
    fk="action_id", comment_out=CommentOut, moderator=_project_manager,
)
