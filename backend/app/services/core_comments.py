"""
Module: services.core_comments

The comment kits of the three core records that carry a discussion thread: Requirement, Change Request and Action. Each
is an `AttachmentKit` over the shared `record_comments` rows, so these comments are stored, attached to, reacted to,
edited and deleted exactly as every module record's are, and only the three differences below are the core types' own.

Responsibilities:
- `REQUIREMENT_COMMENTS`, `CHANGE_REQUEST_COMMENTS`, `ACTION_COMMENTS`: the kits the three comment routers use.

Design decisions:
- The record's project managers, project administrators and organisation administrators may delete another person's
  comment (`_project_manager`), because the core types have no per-type `manage` permission to hold.
- A comment is never subject to the record's own lock (a thread is not governed content), so none of these kits is
  checked against a lock.
- A comment's notice, and the subscription its first comment gives its author, are the shared sender's
  (`services.record_notices`), the same for these three types as for every module record.

Dependencies: `services.module_attachments`, `services.rbac`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.enums import ArtefactType
from app.models.file import RequirementActionFile, RequirementFile
from app.models.project import Project
from app.models.user import User
from app.schemas.requirement import CommentOut
from app.services.module_attachments import AttachmentKit
from app.services.rbac import can_manage_project_settings


def _project_manager(
    db: Session, user: User, project_id: uuid.UUID | None, organization_id: uuid.UUID | None,
) -> bool:
    """Whether `user` manages the record's project (a project manager or administrator, or an organisation
    administrator); a core record always lives in a project."""
    project = db.get(Project, project_id) if project_id is not None else None
    return project is not None and can_manage_project_settings(db, user, project)


REQUIREMENT_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.REQUIREMENT.value, label="Requirement", file_model=RequirementFile,
    fk="requirement_id", comment_out=CommentOut, moderator=_project_manager,
)
CHANGE_REQUEST_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.CHANGE_REQUEST.value, label="Change request", file_model=None,
    fk="change_request_id", comment_out=CommentOut, moderator=_project_manager,
)
ACTION_COMMENTS = AttachmentKit(
    artefact_type=ArtefactType.REQUIREMENT_ACTION.value, label="Action", file_model=RequirementActionFile,
    fk="action_id", comment_out=CommentOut, moderator=_project_manager,
)
