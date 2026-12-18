"""
Module: routers.requirements.comments

Discussion thread comments on a requirement (C-R-01): add, list, edit and delete, a single-reaction like and unlike,
and per-comment file attachments. The comments are the shared `record_comments` rows (`services.core_comments`,
`services.module_attachments`); this file keeps the requirement's own paths and gate. Comments live outside the
requirement's version history (C-G-12 does not apply to them), so none of these endpoints checks the lock state.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routers.requirements.core import _get_requirement_in_project
from app.schemas.file import FileAssetOut
from app.schemas.requirement import CommentCreate, CommentOut, CommentUpdate
from app.services import module_attachments as att
from app.services.comment_reaction_routes import add_reaction_routes
from app.services.core_comments import REQUIREMENT_COMMENTS as COMMENTS
from app.services.lookups import project_or_404
from app.services.rbac import require_project_view

router = APIRouter(tags=["requirements-comments"])

add_reaction_routes(
    router, COMMENTS, record_param="requirement_id", view=require_project_view,
    get_record=lambda db, ids, _user: _get_requirement_in_project(db, ids["project_id"], ids["requirement_id"]),
)


@router.post("/{requirement_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    project_id: UUID, requirement_id: UUID, payload: CommentCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Adds a discussion thread comment (C-R-01), notifying the requirement's followers."""
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    return att.add_comment(db, COMMENTS, requirement, current_user, payload.body, project_id=project_id)


@router.get("/{requirement_id}/comments", response_model=list[CommentOut])
def list_comments(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    return att.list_comments(db, COMMENTS, _get_requirement_in_project(db, project_id, requirement_id), current_user)


@router.patch("/{requirement_id}/comments/{comment_id}", response_model=CommentOut)
def edit_comment(
    project_id: UUID, requirement_id: UUID, comment_id: UUID, payload: CommentUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Edits a comment's body — author-only (not even a project manager may edit someone else's words), and always
    stamps `edited_at` so the thread visibly denotes an edit rather than silently rewriting history."""
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    return att.edit_comment(db, COMMENTS, requirement, comment_id, current_user, payload.body, project_id=project_id)


@router.delete("/{requirement_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(
    project_id: UUID, requirement_id: UUID, comment_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """The comment's author, or a manager of the project; its files are deleted with it."""
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    att.delete_comment(db, COMMENTS, requirement, comment_id, current_user, project_id=project_id)


@router.post(
    "/{requirement_id}/comments/{comment_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED,
)
async def upload_comment_attachment(
    project_id: UUID, requirement_id: UUID, comment_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Uploads a file attached to a discussion comment. Unlike a direct requirement attachment, this is never subject
    to the requirement's own lock. Author-only, same as editing the comment's body: attaching a file to someone else's
    comment after the fact is silently altering their post."""
    project = project_or_404(db, project_id)
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    return await att.attach_to_comment(
        db, COMMENTS, requirement, comment_id, current_user, file, organization_id=project.organization_id,
        project_id=project_id,
    )


@router.delete("/{requirement_id}/comments/{comment_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_comment_attachment(
    project_id: UUID, requirement_id: UUID, comment_id: UUID, file_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Removes a file from a comment: author-only. Comment attachments are always direct uploads, so the stored file is
    deleted with the link."""
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    att.remove_comment_attachment(db, COMMENTS, requirement, comment_id, file_id, current_user, project_id=project_id)
