"""
Module: services.module_attachments

Comment-thread and file-attachment operations shared by every module artefact
that keeps its own module-local comment and file tables (Persona, Stakeholder,
Stakeholder Need, Risk). The operations are parameterised by an
`AttachmentKit` naming those tables rather than copied per artefact. Lives in
core so a module never imports another module's package (the modular feature
system boundary).

All operations are scope-agnostic: an artefact is "org-scoped" exactly when it has
an `organization_id` set (a project-only artefact such as a Need has none), which decides whether uploads are org shared
resources. Callers pass the audit scope (`project_id=` / `organization_id=`) as
`**scope_ids`, and are responsible for resolving/authorising the artefact and
for any manage-role check on direct files. An upload with no audit scope is recorded against the owning
organisation, so it appears in the organisation audit log.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.user import User
from app.schemas.file import FileAssetOut
from app.services.audit import log_event
from app.services.files import delete_file, upload_file


@dataclass(frozen=True)
class AttachmentKit:
    """The per-artefact pieces the shared comment/file operations need.

    Attributes:
        artefact_type: Registered artefact type, used as the audit
            `entity_type` and in 404 messages' noun via `label`.
        label: Singular display noun, e.g. "Persona".
        comment_model: The artefact's comment table, or `None` for a type whose comments are the generic record comments.
        comment_file_model: The artefact's comment-attachment table, or `None` likewise.
        file_model: The artefact's direct-attachment table.
        fk: Name of the artefact foreign-key attribute on all three tables
            (e.g. "persona_id").
        comment_out: The comment response schema; constructed with `id`, `fk`,
            `author_id`, `author_display_name`, `body`, `created_at`,
            `edited_at` and `attachments`.
        log_filenames: Whether audit events carry the uploaded filename. Off
            for artefacts about identifiable people, where a filename can
            itself be personal data that erasure would otherwise leave behind.
    """

    artefact_type: str
    label: str
    comment_model: Any
    comment_file_model: Any
    file_model: Any
    fk: str
    comment_out: Any
    log_filenames: bool = True

    def file_detail(self, asset: FileAsset) -> dict[str, str]:
        """Audit `detail` for a file event on `asset`."""
        return {"filename": asset.filename} if self.log_filenames else {"file_id": str(asset.id)}


def _audit_scope(organization_id: uuid.UUID, scope_ids: dict[str, Any]) -> dict[str, Any]:
    """The audit scope of an upload: what the caller gave, else the owning organisation (an organisation-owned record,
    whose caller passes the organisation as the upload's owner only)."""
    return scope_ids or {"organization_id": organization_id}


def comments_out(db: Session, comments: Sequence[Any], *, out: Any, fk: str, file_model: Any) -> list:
    """API shapes for several comments of one artefact type, each with the author's display name and attached files,
    loaded in a fixed number of statements (one for the authors, one for the attachments), so a thread of 200
    comments costs the same as one of 2.

    Args:
        db: Active session (read only).
        comments: Comment rows of one comment table, in the order to return.
        out: The comment response schema (`id`, `fk`, `author_id`, `author_display_name`, `body`, `created_at`,
            `edited_at`, `attachments`).
        fk: The name of the artefact foreign-key attribute on the comment (e.g. `"persona_id"`).
        file_model: The comment-attachment table (`comment_id`, `file_id`).
    """
    if not comments:
        return []
    ids = [c.id for c in comments]
    authors = {u.id: u for u in db.scalars(select(User).where(User.id.in_({c.author_id for c in comments})))}
    attachments: dict[uuid.UUID, list[FileAsset]] = {}
    for comment_id, asset in db.execute(
        select(file_model.comment_id, FileAsset).join(FileAsset, file_model.file_id == FileAsset.id)
        .where(file_model.comment_id.in_(ids)).order_by(FileAsset.created_at, FileAsset.id)
    ).all():
        attachments.setdefault(comment_id, []).append(asset)
    return [
        out(**{
            "id": c.id, fk: getattr(c, fk), "author_id": c.author_id,
            "author_display_name": authors[c.author_id].display_name if c.author_id in authors else "Unknown user",
            "body": c.body, "created_at": c.created_at, "edited_at": c.edited_at,
            "attachments": [FileAssetOut.model_validate(a) for a in attachments.get(c.id, [])],
        })
        for c in comments
    ]


def comment_to_out(db: Session, kit: AttachmentKit, comment: Any):
    """API shape for one comment (see `comments_out`)."""
    return comments_out(db, [comment], out=kit.comment_out, fk=kit.fk, file_model=kit.comment_file_model)[0]


def get_own_comment(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, *, verb: str):
    """Loads a comment on `artefact` that `user` authored.

    Raises:
        HTTPException: 404 if absent, 403 if authored by someone else.
    """
    comment = db.get(kit.comment_model, comment_id)
    if comment is None or getattr(comment, kit.fk) != artefact.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found.")
    if comment.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only the comment's author may {verb}.")
    return comment


def add_comment(db: Session, kit: AttachmentKit, artefact: Any, user: User, body: str, **scope_ids):
    """Adds and audit-logs a comment."""
    comment = kit.comment_model(**{kit.fk: artefact.id, "author_id": user.id, "body": body})
    db.add(comment)
    db.flush()
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_added",
              actor_id=user.id, detail={"comment_id": str(comment.id)}, **scope_ids)
    db.commit()
    db.refresh(comment)
    return comment_to_out(db, kit, comment)


def list_comments(db: Session, kit: AttachmentKit, artefact: Any) -> list:
    """Comments on an artefact, oldest first."""
    comments = db.scalars(
        select(kit.comment_model).where(getattr(kit.comment_model, kit.fk) == artefact.id)
        .order_by(kit.comment_model.created_at)
    ).all()
    return comments_out(db, comments, out=kit.comment_out, fk=kit.fk, file_model=kit.comment_file_model)


def edit_comment(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, body: str, **scope_ids):
    """Author-only edit; audit-logged."""
    comment = get_own_comment(db, kit, artefact, comment_id, user, verb="edit it")
    comment.body = body
    comment.edited_at = datetime.now(UTC)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_edited",
              actor_id=user.id, detail={"comment_id": str(comment.id)}, **scope_ids)
    db.commit()
    db.refresh(comment)
    return comment_to_out(db, kit, comment)


async def attach_to_comment(
    db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, file: UploadFile, *,
    organization_id: uuid.UUID, **scope_ids,
) -> FileAsset:
    """Author-only comment attachment. Always an ordinary org upload; a
    project artefact's comment files authorise through the module's
    file-owner hook, an org artefact's through org membership."""
    comment = get_own_comment(db, kit, artefact, comment_id, user, verb="attach a file to it")
    data = await file.read()
    asset = upload_file(
        db, organization_id=organization_id, uploaded_by=user.id, filename=file.filename or "file",
        content_type=file.content_type or "application/octet-stream", data=data,
        is_org_resource=getattr(artefact, "organization_id", None) is not None,
    )
    db.flush()
    db.add(kit.comment_file_model(comment_id=comment.id, file_id=asset.id, uploaded_by=user.id))
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_file_attached",
              actor_id=user.id, detail=kit.file_detail(asset), **_audit_scope(organization_id, scope_ids))
    db.commit()
    db.refresh(asset)
    return asset


def remove_comment_attachment(
    db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, file_id: uuid.UUID, user: User, **scope_ids
) -> None:
    """Author-only removal of a comment attachment (deletes the file); audit-logged."""
    comment = get_own_comment(db, kit, artefact, comment_id, user, verb="remove its attachments")
    link = db.scalar(
        select(kit.comment_file_model).where(
            kit.comment_file_model.comment_id == comment.id, kit.comment_file_model.file_id == file_id
        )
    )
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not attached to this comment.")
    asset = db.get(FileAsset, file_id)
    db.delete(link)
    db.flush()
    if asset is not None:
        delete_file(db, asset)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_file_removed",
              actor_id=user.id, detail={"file_id": str(file_id)}, **scope_ids)
    db.commit()


async def attach_file(
    db: Session, kit: AttachmentKit, artefact: Any, user: User, file: UploadFile, *, organization_id: uuid.UUID,
    **scope_ids,
) -> FileAsset:
    """Uploads and links a file to an artefact (caller has checked manage)."""
    data = await file.read()
    asset = upload_file(
        db, organization_id=organization_id, uploaded_by=user.id, filename=file.filename or "file",
        content_type=file.content_type or "application/octet-stream", data=data,
        is_org_resource=getattr(artefact, "organization_id", None) is not None,
    )
    db.flush()
    db.add(kit.file_model(**{kit.fk: artefact.id, "file_id": asset.id, "linked_by": user.id, "created_at": asset.created_at}))
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="file_attached",
              actor_id=user.id, detail=kit.file_detail(asset), **_audit_scope(organization_id, scope_ids))
    db.commit()
    db.refresh(asset)
    return asset


def list_files(db: Session, kit: AttachmentKit, artefact: Any) -> list[FileAsset]:
    """Files directly attached to an artefact."""
    return list(db.scalars(
        select(FileAsset).join(kit.file_model, kit.file_model.file_id == FileAsset.id)
        .where(getattr(kit.file_model, kit.fk) == artefact.id).order_by(FileAsset.created_at, FileAsset.id)
    ).all())


def unlink_file(db: Session, kit: AttachmentKit, artefact: Any, file_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Unlinks and deletes a directly attached file (caller has checked manage)."""
    link = db.scalar(
        select(kit.file_model).where(getattr(kit.file_model, kit.fk) == artefact.id, kit.file_model.file_id == file_id)
    )
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"File not attached to this {kit.label}.")
    asset = db.get(FileAsset, file_id)
    db.delete(link)
    db.flush()
    if asset is not None:
        delete_file(db, asset)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="file_unlinked",
              actor_id=user.id, detail={"file_id": str(file_id)}, **scope_ids)
    db.commit()


def resolve_file_project_id(db: Session, kit: AttachmentKit, artefact_model: Any, file_id: uuid.UUID) -> uuid.UUID | None:
    """Resolves a `FileAsset` id to the project of the **project-scoped**
    artefact it is attached to (directly or via a comment). Org artefacts'
    files are org shared resources and never resolved here."""
    direct = db.scalar(select(kit.file_model).where(kit.file_model.file_id == file_id))
    if direct is not None:
        artefact = db.get(artefact_model, getattr(direct, kit.fk))
        return artefact.project_id if artefact is not None else None
    if kit.comment_file_model is None:
        return None
    via_comment = db.scalar(select(kit.comment_file_model).where(kit.comment_file_model.file_id == file_id))
    if via_comment is not None:
        comment = db.get(kit.comment_model, via_comment.comment_id)
        artefact = db.get(artefact_model, getattr(comment, kit.fk)) if comment is not None else None
        return artefact.project_id if artefact is not None else None
    return None
