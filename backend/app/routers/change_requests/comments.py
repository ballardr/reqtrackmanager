"""
Module: routers.change_requests.comments

Discussion-thread comments on a change request (C-R-01): adding, listing, editing, deleting, attaching and removing a
file, and reacting, notifying subscribers of a new comment. The comments are the shared `record_comments` rows
(`services.core_comments`, `services.module_attachments`); this file keeps the change request's own paths and gate.
Subscription (`PUT`/`DELETE /{cr_id}/subscription`) lives in `subscriptions.py`. `_get_cr_in_project` comes from
`_shared.py` and `CAN_SUBMIT_ROLES` from `change_request_list`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routers.change_requests._shared import _get_cr_in_project
from app.schemas.file import FileAssetOut
from app.schemas.requirement import CommentCreate, CommentOut, CommentUpdate
from app.services import module_attachments as att
from app.services.change_request_list import CAN_SUBMIT_ROLES
from app.services.comment_reaction_routes import add_reaction_routes
from app.services.core_comments import CHANGE_REQUEST_COMMENTS as COMMENTS
from app.services.lookups import project_or_404
from app.services.rbac import get_effective_project_roles, require_project_view

router = APIRouter(tags=["change-requests-comments"])

add_reaction_routes(
    router, COMMENTS, record_param="cr_id", view=require_project_view,
    get_record=lambda db, ids, _user: _get_cr_in_project(db, ids["project_id"], ids["cr_id"]),
)


def _require_submit_role(db: Session, user: User, project_id: UUID) -> None:
    """Raises 403 unless `user` holds a change-request role on the project.

    No server-admin bypass (I-M-05): change request content is "data within
    organisations".
    """
    if not get_effective_project_roles(db, user.id, project_id) & set(CAN_SUBMIT_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only stakeholders, administrators, or managers may do this.")


@router.post("/{cr_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    project_id: UUID, cr_id: UUID, payload: CommentCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Adds a discussion thread comment on a change request (C-R-01), notifying subscribers."""
    _require_submit_role(db, current_user, project_id)
    change_request = _get_cr_in_project(db, project_id, cr_id)
    return att.add_comment(db, COMMENTS, change_request, current_user, payload.body, project_id=project_id)


@router.get("/{cr_id}/comments", response_model=list[CommentOut])
def list_comments(
    project_id: UUID, cr_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    return att.list_comments(db, COMMENTS, _get_cr_in_project(db, project_id, cr_id), current_user)


@router.post("/{cr_id}/comments/{comment_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_comment_attachment(
    project_id: UUID, cr_id: UUID, comment_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Uploads a file attached to a discussion comment on a change request. Never subject to a lock (a thread is not
    governed content), and author-only (attaching to composing or editing your own comment only)."""
    project = project_or_404(db, project_id)
    change_request = _get_cr_in_project(db, project_id, cr_id)
    return await att.attach_to_comment(
        db, COMMENTS, change_request, comment_id, current_user, file, organization_id=project.organization_id,
        project_id=project_id,
    )


@router.delete("/{cr_id}/comments/{comment_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_comment_attachment(
    project_id: UUID, cr_id: UUID, comment_id: UUID, file_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Removes a file from a change-request comment: author-only; the stored file is deleted with the link."""
    change_request = _get_cr_in_project(db, project_id, cr_id)
    att.remove_comment_attachment(db, COMMENTS, change_request, comment_id, file_id, current_user, project_id=project_id)


@router.patch("/{cr_id}/comments/{comment_id}", response_model=CommentOut)
def edit_comment(
    project_id: UUID, cr_id: UUID, comment_id: UUID, payload: CommentUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Edits a change-request comment's body: author-only, and it stamps `edited_at`."""
    change_request = _get_cr_in_project(db, project_id, cr_id)
    return att.edit_comment(db, COMMENTS, change_request, comment_id, current_user, payload.body, project_id=project_id)


@router.delete("/{cr_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(
    project_id: UUID, cr_id: UUID, comment_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """The comment's author, or a manager of the project; its files are deleted with it."""
    change_request = _get_cr_in_project(db, project_id, cr_id)
    att.delete_comment(db, COMMENTS, change_request, comment_id, current_user, project_id=project_id)
