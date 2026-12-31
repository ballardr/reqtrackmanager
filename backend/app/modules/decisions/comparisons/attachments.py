"""
Module: modules.decisions.comparisons.attachments

Files attached to a comparison as a whole or to one of its options.

Responsibilities: `files_of`, `attach` and `detach`, for either owner.

Design decisions:
- Every file names its comparison, whichever part holds it, so one rule decides who may read it: the readers of the
  comparison's project.
- Nothing here commits. The caller has checked the right to edit and that the comparison is still being worked on.

Dependencies: `services.files`, `services.audit`.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons.models import ComparisonFile, ComparisonOption, OptionsComparison
from app.modules.decisions.comparisons.parts import audit_name
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.services.audit import log_event
from app.services.files import delete_file, upload_file


def _owned_by(comparison: OptionsComparison, option: ComparisonOption | None) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    return (
        ComparisonFile.comparison_id == comparison.id,
        ComparisonFile.option_id.is_(None) if option is None else ComparisonFile.option_id == option.id,
    )


def files_of(db: Session, comparison: OptionsComparison, option: ComparisonOption | None = None) -> list[FileAsset]:
    """The files of the comparison as a whole, or of one option, oldest first."""
    return list(db.scalars(
        select(FileAsset).join(ComparisonFile, ComparisonFile.file_id == FileAsset.id).where(*_owned_by(comparison, option))
        .order_by(FileAsset.created_at, FileAsset.id)
    ))


def _record(db: Session, comparison: OptionsComparison, option: ComparisonOption | None, actor: User, action: str, detail: dict[str, Any]) -> None:
    log_event(
        db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action=action, actor_id=actor.id,
        project_id=comparison.project_id, detail={**detail, **({"option": audit_name(option.label)} if option is not None else {})},
    )


def attach(
    db: Session, project: Project, comparison: OptionsComparison, actor: User, *, option: ComparisonOption | None = None,
    filename: str | None, content_type: str | None, data: bytes,
) -> FileAsset:
    """Stores a file and attaches it.

    Raises:
        HTTPException: As `services.files.upload_file`, for a file type or size the server refuses.
    """
    asset = upload_file(
        db, organization_id=project.organization_id, uploaded_by=actor.id, filename=filename or "file",
        content_type=content_type or "application/octet-stream", data=data,
    )
    db.flush()
    db.add(ComparisonFile(
        comparison_id=comparison.id, option_id=option.id if option is not None else None, file_id=asset.id, linked_by=actor.id,
        created_at=asset.created_at,
    ))
    _record(db, comparison, option, actor, "file_attached", {"filename": asset.filename})
    return asset


def detach(db: Session, comparison: OptionsComparison, actor: User, file_id: uuid.UUID, *, option: ComparisonOption | None = None) -> None:
    """Removes a file and deletes what it stored.

    Raises:
        HTTPException: 404 when the file is not attached there.
    """
    link = db.scalar(select(ComparisonFile).where(*_owned_by(comparison, option), ComparisonFile.file_id == file_id))
    if link is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "File not attached to this comparison." if option is None else "File not attached to this option.",
        )
    asset = db.get(FileAsset, file_id)
    db.delete(link)
    db.flush()
    if asset is not None:
        delete_file(db, asset)
    _record(db, comparison, option, actor, "file_unlinked", {"file_id": str(file_id)})
