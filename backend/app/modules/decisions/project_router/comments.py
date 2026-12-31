"""
Module: modules.decisions.project_router.comments

A Decision's comments: list, add, edit, delete and react to, and attach or remove a comment's files; see the package `__init__.py`.
The comments are the shared `record_comments` rows (`services.module_attachments`); this file keeps the module's own
paths, gate and response shape.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.decisions.models import DecisionFile
from app.modules.decisions.project_router._shared import _get_decision_in_project, _require_view
from app.modules.decisions.schemas import DecisionCommentCreate, DecisionCommentOut, DecisionCommentUpdate
from app.modules.decisions.service import DECISION_ARTEFACT_TYPE
from app.schemas.file import FileAssetOut
from app.services import module_attachments as att
from app.services.comment_reaction_routes import add_reaction_routes
from app.services.lookups import project_or_404

router = APIRouter(tags=["decisions-comments"])

COMMENTS = att.AttachmentKit(
    artefact_type=DECISION_ARTEFACT_TYPE, label="Decision", file_model=DecisionFile, fk="decision_id",
    comment_out=DecisionCommentOut,
)


@router.post("/{decision_id}/comments", response_model=DecisionCommentOut, status_code=status.HTTP_201_CREATED)
def add_decision_comment(
    project_id: UUID, decision_id: UUID, payload: DecisionCommentCreate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    decision = _get_decision_in_project(db, project_id, decision_id)
    return att.add_comment(db, COMMENTS, decision, current_user, payload.body, project_id=project_id)


@router.get("/{decision_id}/comments", response_model=list[DecisionCommentOut])
def list_decision_comments(
    project_id: UUID, decision_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return att.list_comments(db, COMMENTS, _get_decision_in_project(db, project_id, decision_id), current_user)


@router.patch("/{decision_id}/comments/{comment_id}", response_model=DecisionCommentOut)
def edit_decision_comment(
    project_id: UUID, decision_id: UUID, comment_id: UUID, payload: DecisionCommentUpdate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Author-only: not even a Decision Owner may edit someone else's words."""
    decision = _get_decision_in_project(db, project_id, decision_id)
    return att.edit_comment(db, COMMENTS, decision, comment_id, current_user, payload.body, project_id=project_id)


@router.delete("/{decision_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_decision_comment(
    project_id: UUID, decision_id: UUID, comment_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """The comment's author, or a person with `manage` on Decisions; its files are deleted with it."""
    decision = _get_decision_in_project(db, project_id, decision_id)
    att.delete_comment(db, COMMENTS, decision, comment_id, current_user, project_id=project_id)


add_reaction_routes(
    router, COMMENTS, record_param="decision_id", view=_require_view,
    get_record=lambda db, ids, user: _get_decision_in_project(db, ids["project_id"], ids["decision_id"]),
)


@router.post(
    "/{decision_id}/comments/{comment_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED,
)
async def upload_decision_comment_attachment(
    project_id: UUID, decision_id: UUID, comment_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Author-only, and never subject to the Decision's own content lock (a comment thread is not governed content)."""
    project = project_or_404(db, project_id)
    decision = _get_decision_in_project(db, project_id, decision_id)
    return await att.attach_to_comment(
        db, COMMENTS, decision, comment_id, current_user, file, organization_id=project.organization_id,
        project_id=project_id,
    )


@router.delete("/{decision_id}/comments/{comment_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_decision_comment_attachment(
    project_id: UUID, decision_id: UUID, comment_id: UUID, file_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Author-only; the stored file is deleted with its link."""
    decision = _get_decision_in_project(db, project_id, decision_id)
    att.remove_comment_attachment(db, COMMENTS, decision, comment_id, file_id, current_user, project_id=project_id)
