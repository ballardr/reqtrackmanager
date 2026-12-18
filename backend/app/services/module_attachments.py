"""
Module: services.module_attachments

Comment-thread and file-attachment operations shared by every artefact that keeps its own direct-attachment table
(Requirement, Change Request, Action, Persona, Stakeholder, Stakeholder Need, Engagement, Risk, Decision, Strategy and
the other module records). The
operations are parameterised by an `AttachmentKit` naming the artefact's pieces rather than copied per artefact. Lives
in core so a module never imports another module's package (the modular feature system boundary).

Comments are the shared `record_comments` rows of the kit's `artefact_type` (`services.record_comments`), so a type's
comment routes keep their own response shape while the storage, files, reactions, deletion and limits are one
mechanism. A type that must tell someone when a comment is added passes `AttachmentKit.on_added`.

All operations are scope-agnostic: an artefact is "org-scoped" exactly when it has an `organization_id` set (a
project-only artefact such as a Need has none), which decides whether uploads are org shared resources. Callers pass
the audit scope (`project_id=` / `organization_id=`) as `**scope_ids`, and are responsible for resolving and authorising
the artefact and for any manage-role check on direct files. An upload with no audit scope is recorded against the
owning organisation, so it appears in the organisation audit log.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.record_comment import RecordComment, RecordCommentFile
from app.models.user import User
from app.schemas.file import FileAssetOut
from app.services import record_notices
from app.services.audit import log_event
from app.services.files import delete_file, upload_file
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, permission_satisfied
from app.services.record_comments import (
    MAX_COMMENTS_PER_RECORD,
    drop_files,
    files_of,
    owner_columns,
    reaction_state,
    set_reaction,
)


@dataclass(frozen=True)
class AttachmentKit:
    """The per-artefact pieces the shared comment/file operations need.

    Attributes:
        artefact_type: Registered artefact type: the audit `entity_type` and the `record_comments` rows' type.
        label: Singular display noun, e.g. "Persona".
        file_model: The artefact's direct-attachment table (`None` for a type with none, which then never uses the
            direct-file operations).
        fk: Name of the artefact foreign-key attribute on the direct-attachment table (e.g. "persona_id"), which is also
            the field naming the record in the comment response when the schema declares it.
        comment_out: The comment response schema; constructed with `id`, `fk` (when declared), `author_id`,
            `author_display_name`, `body`, `created_at`, `edited_at`, `attachments`, `can_delete`, `reaction_count`
            and `reacted_by_me`. `None` for a type whose comments use the generic API.
        moderator: Whether a person may delete another person's comment on a record: called with the session, the
            person, and the record's project id and organisation id (one of them `None`). Omitted: they hold `manage`
            on the artefact type where the record lives (`_holds_manage`).
        on_added: Called with the session, the new comment, the record and the author after a comment is added and
            before it commits (a type's follower notifications); it must not commit.
        log_filenames: Whether audit events carry the uploaded filename. Off
            for artefacts about identifiable people, where a filename can
            itself be personal data that erasure would otherwise leave behind.
    """

    artefact_type: str
    label: str
    file_model: Any
    fk: str
    comment_out: Any = None
    log_filenames: bool = True
    moderator: Callable[[Session, User, uuid.UUID | None, uuid.UUID | None], bool] | None = None
    on_added: Callable[[Session, RecordComment, Any, User], None] | None = None

    def moderates(self, db: Session, user: User, project_id: uuid.UUID | None, organization_id: uuid.UUID | None) -> bool:
        """Whether `user` may delete another person's comment on a record of this type that lives in the project (or, with
        `project_id` `None`, owned by the organisation)."""
        if self.moderator is not None:
            return self.moderator(db, user, project_id, organization_id)
        return _holds_manage(db, user, self.artefact_type, project_id, organization_id)

    def file_detail(self, asset: FileAsset) -> dict[str, str]:
        """Audit `detail` for a file event on `asset`."""
        return {"filename": asset.filename} if self.log_filenames else {"file_id": str(asset.id)}


def _audit_scope(organization_id: uuid.UUID, scope_ids: dict[str, Any]) -> dict[str, Any]:
    """The audit scope of an upload: what the caller gave, else the owning organisation (an organisation-owned record,
    whose caller passes the organisation as the upload's owner only)."""
    return scope_ids or {"organization_id": organization_id}


def comments_out(
    db: Session, comments: Sequence[RecordComment], *, out: Any, fk: str, viewer: User | None = None,
    kit: AttachmentKit | None = None,
) -> list:
    """API shapes for several comments of one artefact type, each with the author's display name and attached files,
    loaded in a fixed number of statements (one for the authors, one for the attachments), so a thread of 200
    comments costs the same as one of 2.

    Args:
        db: Active session (read only).
        comments: Comment rows of one record type, in the order to return.
        out: The comment response schema (`id`, `fk`, `author_id`, `author_display_name`, `body`, `created_at`,
            `edited_at`, `attachments`, `can_delete`, `reaction_count`, `reacted_by_me`).
        fk: The response field naming the commented record (e.g. `"persona_id"`), set only when `out` declares it.
        viewer: The person reading; `can_delete` is true for their own comments, and for every comment when they may
            moderate the type where the record lives (`kit.moderates`; one permission read for the whole thread).
            Omitted: false.
        kit: The type's kit, for its moderation rule; omitted: `manage` on the artefact type.
    """
    if not comments:
        return []
    first = comments[0]
    manager = viewer is not None and (
        kit.moderates(db, viewer, first.project_id, first.organization_id) if kit is not None
        else _holds_manage(db, viewer, first.artefact_type, first.project_id, first.organization_id)
    )
    authors = {
        u.id: u for u in db.scalars(select(User).where(User.id.in_({c.author_id for c in comments if c.author_id})))
    }
    attachments = files_of(db, [c.id for c in comments])
    reaction_counts, reacted = reaction_state(db, [c.id for c in comments], viewer.id if viewer is not None else None)
    names_record = fk in out.model_fields
    return [
        out(**{
            "id": c.id, **({fk: c.record_id} if names_record else {}), "author_id": c.author_id,
            "author_display_name": authors[c.author_id].display_name if c.author_id in authors else "Unknown user",
            "body": c.body, "created_at": c.created_at, "edited_at": c.edited_at,
            "attachments": [FileAssetOut.model_validate(a) for a in attachments.get(c.id, [])],
            "can_delete": viewer is not None and (manager or c.author_id == viewer.id),
            "reaction_count": reaction_counts.get(c.id, 0), "reacted_by_me": c.id in reacted,
        })
        for c in comments
    ]


def comment_to_out(db: Session, kit: AttachmentKit, comment: RecordComment, viewer: User | None = None):
    """API shape for one comment (see `comments_out`)."""
    return comments_out(db, [comment], out=kit.comment_out, fk=kit.fk, viewer=viewer, kit=kit)[0]


def _comment_detail(comment: RecordComment) -> dict[str, str]:
    """Audit `detail` of an added or edited comment: its id and a short digest of the body, so a change is provable
    without storing the text (which the audit trail never holds)."""
    return {
        "comment_id": str(comment.id),
        "body_sha256": hashlib.sha256(comment.body.encode("utf-8")).hexdigest()[:16],
    }


def _comment_of(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID) -> RecordComment:
    """The comment on `artefact`, or 404 (a comment of another record is never reachable through this one)."""
    comment = db.get(RecordComment, comment_id)
    if (
        comment is None or comment.artefact_type != kit.artefact_type or comment.record_id != artefact.id
        or comment.pin_id is not None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found.")
    return comment


def get_own_comment(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, *, verb: str):
    """Loads a comment on `artefact` that `user` authored.

    Raises:
        HTTPException: 404 if absent, 403 if authored by someone else.
    """
    comment = _comment_of(db, kit, artefact, comment_id)
    if comment.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only the comment's author may {verb}.")
    return comment


def _holds_manage(
    db: Session, user: User, artefact_type: str, project_id: uuid.UUID | None, organization_id: uuid.UUID | None,
) -> bool:
    """Whether `user` holds `manage` on the type in the project, or for an organisation-owned record at organisation scope."""
    if project_id is not None:
        held = get_effective_permissions(db, user.id, project_id=project_id)
    else:
        held = get_effective_permissions(db, user.id, organization_id=organization_id)
    return permission_satisfied(held, encode_permission(artefact_type, "manage"))


def may_moderate(db: Session, kit: AttachmentKit, artefact: Any, user: User) -> bool:
    """Whether `user` holds `manage` on the artefact's type where the artefact lives: in its project, or for an
    organisation-owned artefact at organisation scope (the right to delete another person's comment)."""
    return kit.moderates(db, user, getattr(artefact, "project_id", None), getattr(artefact, "organization_id", None))


def add_comment(db: Session, kit: AttachmentKit, artefact: Any, user: User, body: str, **scope_ids):
    """Adds and audit-logs a comment.

    Raises:
        HTTPException: 422 when the record already holds `MAX_COMMENTS_PER_RECORD` comments."""
    total = db.scalar(
        select(func.count()).select_from(RecordComment)
        .where(RecordComment.artefact_type == kit.artefact_type, RecordComment.record_id == artefact.id)
    ) or 0
    if total >= MAX_COMMENTS_PER_RECORD:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This record has reached its comment limit.")
    comment = RecordComment(
        **owner_columns(artefact), artefact_type=kit.artefact_type, record_id=artefact.id, author_id=user.id, body=body,
    )
    db.add(comment)
    db.flush()
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_added",
              actor_id=user.id, detail=_comment_detail(comment), **scope_ids)
    if kit.on_added is not None:
        kit.on_added(db, comment, artefact, user)
    record_notices.queue_comment_notice(db, comment.id)
    db.commit()
    db.refresh(comment)
    return comment_to_out(db, kit, comment, user)


def list_comments(db: Session, kit: AttachmentKit, artefact: Any, viewer: User | None = None) -> list:
    """Comments on an artefact, oldest first; `viewer` makes each comment say whether they may delete it."""
    comments = db.scalars(
        select(RecordComment)
        .where(
            RecordComment.artefact_type == kit.artefact_type, RecordComment.record_id == artefact.id,
            RecordComment.pin_id.is_(None),
        )
        .order_by(RecordComment.created_at, RecordComment.id)
    ).all()
    return comments_out(db, comments, out=kit.comment_out, fk=kit.fk, viewer=viewer, kit=kit)


def edit_comment(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, body: str, **scope_ids):
    """Author-only edit; audit-logged."""
    comment = get_own_comment(db, kit, artefact, comment_id, user, verb="edit it")
    comment.body = body
    comment.edited_at = datetime.now(UTC)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_edited",
              actor_id=user.id, detail=_comment_detail(comment), **scope_ids)
    db.commit()
    db.refresh(comment)
    return comment_to_out(db, kit, comment, user)


def react_to_comment(
    db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, *, reacted: bool, **scope_ids,
) -> None:
    """Sets or clears the user's reaction to a comment of the artefact; repeating either is harmless. Audit-logged with
    the comment id.

    Raises:
        HTTPException: 404 if the comment is absent.
    """
    comment = _comment_of(db, kit, artefact, comment_id)
    set_reaction(db, comment.id, user.id, reacted=reacted)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id,
              action="comment_reacted" if reacted else "comment_reaction_removed",
              actor_id=user.id, detail={"comment_id": str(comment.id)}, **scope_ids)
    db.commit()


def delete_comment(db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Deletes a comment and its files: its author, or a person holding `manage` on the type (`may_moderate`);
    audit-logged with ids only.

    Raises:
        HTTPException: 404 if absent, 403 for another person's comment without `manage`.
    """
    comment = _comment_of(db, kit, artefact, comment_id)
    if comment.author_id != user.id and not may_moderate(db, kit, artefact, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author or a manager may delete it.")
    drop_files(db, [comment.id])
    db.delete(comment)
    log_event(db, entity_type=kit.artefact_type, entity_id=artefact.id, action="comment_deleted",
              actor_id=user.id, detail={"comment_id": str(comment_id)}, **scope_ids)
    db.commit()


async def attach_to_comment(
    db: Session, kit: AttachmentKit, artefact: Any, comment_id: uuid.UUID, user: User, file: UploadFile, *,
    organization_id: uuid.UUID, **scope_ids,
) -> FileAsset:
    """Author-only comment attachment. Always an ordinary org upload; a project artefact's comment files authorise
    through the shared comment-file download rule, an org artefact's through org membership."""
    comment = get_own_comment(db, kit, artefact, comment_id, user, verb="attach a file to it")
    data = await file.read()
    asset = upload_file(
        db, organization_id=organization_id, uploaded_by=user.id, filename=file.filename or "file",
        content_type=file.content_type or "application/octet-stream", data=data,
        is_org_resource=getattr(artefact, "project_id", None) is None,
    )
    db.flush()
    db.add(RecordCommentFile(comment_id=comment.id, file_id=asset.id, uploaded_by=user.id))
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
        select(RecordCommentFile).where(RecordCommentFile.comment_id == comment.id, RecordCommentFile.file_id == file_id)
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
    """Resolves a `FileAsset` id to the project of the **project-scoped** artefact it is directly attached to. Org
    artefacts' files are org shared resources and never resolved here; a comment's files are resolved by the download
    endpoint itself (`RecordCommentFile`)."""
    direct = db.scalar(select(kit.file_model).where(kit.file_model.file_id == file_id))
    if direct is None:
        return None
    artefact = db.get(artefact_model, getattr(direct, kit.fk))
    return artefact.project_id if artefact is not None else None
