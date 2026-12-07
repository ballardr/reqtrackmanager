"""
Module: modules.workflow_capture.comments

Opts workflows and steps into the generic record comments (`services.record_comments`) and gives each its `/comments`
route under the module's own path.

Responsibilities:
- `RECORD_COMMENTS`: the `RecordCommentProvider` of each type.
- `add_comment_routes`: `GET` and `POST <kind>/{id}/comments`, behind the module's sub-component gate, so a project with
  the module or sub-component off answers 404. They return the same thread as the generic API
  (`routers.record_comments`); editing and deleting go through the generic routes.

External dependencies: `services.record_comments`, `routers.record_comments`, `modules.registry`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.registry import RecordCommentProvider
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.routers import record_comments as generic
from app.schemas.record_comments import CommentCreate, RecordThreadOut
from app.services.rbac import require_project_subcomponent_enabled

RECORD_COMMENTS: dict[str, RecordCommentProvider] = {
    WORKFLOW_ARTEFACT_TYPE: RecordCommentProvider(),
    STEP_ARTEFACT_TYPE: RecordCommentProvider(),
}


def add_comment_routes(router: APIRouter) -> None:
    """Adds `GET`/`POST` `{workflows,steps}/{id}/comments` to the module's project router."""
    gate = require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
    _add(router, "workflows", WORKFLOW_ARTEFACT_TYPE, gate)
    _add(router, "steps", STEP_ARTEFACT_TYPE, gate)


def _add(router: APIRouter, path: str, artefact_type: str, gate: Callable[..., User]) -> None:
    """Adds the two routes of one type (a function, so each closure keeps its own type)."""

    @router.get(f"/{path}/{{record_id}}/comments", response_model=RecordThreadOut, name=f"list_{path}_comments")
    def list_comments(
        project_id: uuid.UUID, record_id: uuid.UUID, current_user: User = Depends(gate), db: Session = Depends(get_db),
    ) -> RecordThreadOut:
        """The record's comments (as the generic API returns them)."""
        return generic.get_record_comments(project_id, artefact_type, record_id, current_user, db)

    @router.post(
        f"/{path}/{{record_id}}/comments", response_model=RecordThreadOut, status_code=status.HTTP_201_CREATED,
        name=f"add_{path}_comment",
    )
    def add_comment(
        project_id: uuid.UUID, record_id: uuid.UUID, payload: CommentCreate, current_user: User = Depends(gate),
        db: Session = Depends(get_db),
    ) -> RecordThreadOut:
        """Adds a comment to the record (as the generic API does)."""
        return generic.add_record_comment(project_id, artefact_type, record_id, payload, current_user, db)
