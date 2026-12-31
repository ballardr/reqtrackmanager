"""
Module: services.record_comments

The one comment service of the product's module records: ordinary comments with attached files for every type, and
pinned drawing threads for a type that opts in through `ModuleDefinition.record_comments`.

Responsibilities:
- Read a record's comments, files and pins in a fixed number of statements (`read_thread`, `files_of`).
- Add, reply, edit, delete, resolve, move and re-anchor comments and pins; validate a pin against the type's provider.
- Attach a file to a comment and remove it (`attach_file`, `remove_file`); a file goes with its comment.
- Count a comment's reactions and set or clear the viewer's reaction (`reaction_state`, `set_reaction`).
- Clear a record's comments, their files and its subscriptions when the record is deleted (`forget_record_comments`).
- `owner_columns`: the owner columns of a record's comment rows (its project, else its organisation).

Design decisions:
- Access follows the record's visibility and the project view right; editing is the author only; deleting and moving
  a pin need the author or `manage` on the record's type.
- Comments save at once, outside the record's version lock, and each mutation audits ids and counts, never text.
- An organisation-owned record stores `organization_id` instead of `project_id`.

Dependencies: `models.record_comment`, `models.user`, `services.audit`, `modules.registry`.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.project import Project
from app.models.record_comment import (
    PIN_ANCHOR_KINDS,
    RecordComment,
    RecordCommentFile,
    RecordCommentPin,
    RecordCommentReaction,
)
from app.models.user import User
from app.modules.registry import RecordCommentProvider, get_record_comment_providers
from app.services import engagement
from app.services.audit import log_event
from app.services.files import delete_file, upload_file
from app.services.link_graph import ArtefactResolver
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, permission_satisfied
from app.services.record_notices import queue_comment_notice

#: Most comments one record may hold, a guard against a runaway client rather than a working limit.
MAX_COMMENTS_PER_RECORD = 5000
#: Longest comment body (the declared Markdown limit of the column, `services.long_text_core.NOTE_LIMIT`).
MAX_COMMENT_LENGTH = 20_000
#: Longest anchor key (the column's width).
MAX_ANCHOR_KEY_LENGTH = 80


@dataclass(frozen=True)
class PinSpec:
    """Where a pin sits: a free spot (`none`) or a box or line of the drawing (`node`, `edge`) and its position."""

    anchor_kind: str
    anchor_key: str | None
    x: float
    y: float


@dataclass(frozen=True)
class CommentRow:
    """A comment with its author's name and what the viewer may do with it."""

    comment: RecordComment
    author_display_name: str
    can_edit: bool
    can_delete: bool
    attachments: list[FileAsset] = field(default_factory=list)
    reaction_count: int = 0
    reacted_by_me: bool = False


@dataclass(frozen=True)
class PinRow:
    """A pin with the number of comments in its thread, the resolver's name and what the viewer may do with it."""

    pin: RecordCommentPin
    comment_count: int
    resolved_by_display_name: str | None
    can_move: bool
    can_delete: bool


@dataclass(frozen=True)
class Thread:
    """Everything the comments of one record hold: the comments in order and the pins."""

    comments: list[CommentRow]
    pins: list[PinRow]


def provider_or_404(artefact_type: str) -> RecordCommentProvider:
    """The provider of a type that has generic comments.

    Raises:
        HTTPException: 404 when the type has none (unregistered, or its comments are its own tables)."""
    provider = get_record_comment_providers().get(artefact_type)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")
    return provider


def can_manage(
    db: Session, resolver: ArtefactResolver, artefact_type: str, *, user_id: uuid.UUID, organization_id: uuid.UUID,
    owner_project_id: uuid.UUID | None,
) -> bool:
    """Whether the user may moderate the record's threads (delete another person's comment or move their pin).

    A project's record needs `manage` on the type in that project. An organisation-owned record's threads are shared by
    every project that opens it, so they need `manage` held at organisation scope (an organisation administrator holds
    it); rights held in the project the record is opened from do not count.

    Args:
        db: Active session (read only).
        resolver: The viewer's resolver for the request project.
        artefact_type: The commented type.
        user_id: The viewer.
        organization_id: The request project's organisation, which owns an organisation record visible there.
        owner_project_id: The record's project, or `None` for an organisation-owned record.
    """
    if owner_project_id is not None:
        return resolver.holds(artefact_type, "manage")
    held = get_effective_permissions(db, user_id, organization_id=organization_id)
    return permission_satisfied(held, encode_permission(artefact_type, "manage"))


def _owner(project: Project, owner_project_id: uuid.UUID | None) -> dict[str, uuid.UUID | None]:
    """The owner columns for a record: its project, or the organisation for an organisation-owned record."""
    if owner_project_id is None:
        return {"project_id": None, "organization_id": project.organization_id}
    return {"project_id": owner_project_id, "organization_id": None}


def check_pin(
    db: Session, provider: RecordCommentProvider, project: Project, record_id: uuid.UUID, spec: PinSpec,
) -> None:
    """Validates a pin's position and anchor.

    Raises:
        HTTPException: 422 for a non-finite position, an anchor kind the type does not offer, a key on a free pin or no
            key on an anchored one, a key longer than the column, or a key the provider does not recognise."""
    if not (math.isfinite(spec.x) and math.isfinite(spec.y)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A comment position must be a finite number.")
    if spec.anchor_kind not in PIN_ANCHOR_KINDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown comment anchor.")
    if spec.anchor_kind == "none":
        if spec.anchor_key is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A free comment has no anchor key.")
        return
    key = spec.anchor_key
    if spec.anchor_kind not in provider.anchor_kinds:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This record cannot anchor a comment there.")
    if not key or len(key) > MAX_ANCHOR_KEY_LENGTH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A comment anchor needs a key.")
    if provider.validate_anchor is None or not provider.validate_anchor(db, project.id, record_id, spec.anchor_kind, key):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That item is not on this record.")


def _allows_pins(provider: RecordCommentProvider) -> bool:
    """Whether the type's records have a drawing a comment can be pinned on."""
    return bool(provider.anchor_kinds)


def read_thread(
    db: Session, artefact_type: str, record_id: uuid.UUID, *, viewer_id: uuid.UUID, manager: bool,
) -> Thread:
    """The record's comments, files and pins with names and the viewer's rights, in four statements however many rows.

    Args:
        db: Active session (read only).
        artefact_type: The commented type.
        record_id: The commented record (already opened by the caller).
        viewer_id: The user reading; decides `can_edit`, `can_delete` and `can_move`.
        manager: Whether the viewer holds `manage` on the type (`can_manage`)."""
    comments = list(
        db.scalars(
            select(RecordComment)
            .where(RecordComment.artefact_type == artefact_type, RecordComment.record_id == record_id)
            .order_by(RecordComment.created_at, RecordComment.id)
        ).all()
    )
    pins = list(
        db.scalars(
            select(RecordCommentPin)
            .where(RecordCommentPin.artefact_type == artefact_type, RecordCommentPin.record_id == record_id)
            .order_by(RecordCommentPin.created_at, RecordCommentPin.id)
        ).all()
    )
    user_ids = {c.author_id for c in comments if c.author_id} | {p.resolved_by for p in pins if p.resolved_by}
    names = (
        {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    )
    counts: dict[uuid.UUID, int] = {}
    for comment in comments:
        if comment.pin_id is not None:
            counts[comment.pin_id] = counts.get(comment.pin_id, 0) + 1
    files = files_of(db, [c.id for c in comments])
    reaction_counts, reacted = reaction_state(db, [c.id for c in comments], viewer_id)
    return Thread(
        comments=[
            CommentRow(
                comment=c,
                author_display_name=names.get(c.author_id, "Unknown user") if c.author_id else "Unknown user",
                can_edit=c.author_id == viewer_id,
                can_delete=manager or c.author_id == viewer_id,
                attachments=files.get(c.id, []),
                reaction_count=reaction_counts.get(c.id, 0),
                reacted_by_me=c.id in reacted,
            )
            for c in comments
        ],
        pins=[
            PinRow(
                pin=p, comment_count=counts.get(p.id, 0),
                resolved_by_display_name=names.get(p.resolved_by) if p.resolved_by else None,
                can_move=manager or p.created_by == viewer_id, can_delete=manager or p.created_by == viewer_id,
            )
            for p in pins
        ],
    )


def reaction_state(
    db: Session, comment_ids: Sequence[uuid.UUID], viewer_id: uuid.UUID | None,
) -> tuple[dict[uuid.UUID, int], set[uuid.UUID]]:
    """How many reactions each comment has and which of them the viewer made, in two statements however many comments.

    Args:
        db: Active session (read only).
        comment_ids: The comments.
        viewer_id: The person reading, or `None` when no one reacts (no comment is then marked as reacted).

    Returns:
        The reaction count of each comment that has any, and the ids the viewer reacted to.
    """
    if not comment_ids:
        return {}, set()
    counts = {
        comment_id: total for comment_id, total in db.execute(
            select(RecordCommentReaction.comment_id, func.count(RecordCommentReaction.id))
            .where(RecordCommentReaction.comment_id.in_(comment_ids)).group_by(RecordCommentReaction.comment_id)
        ).all()
    }
    reacted = set(db.scalars(
        select(RecordCommentReaction.comment_id)
        .where(RecordCommentReaction.comment_id.in_(comment_ids), RecordCommentReaction.user_id == viewer_id)
    )) if viewer_id is not None else set()
    return counts, reacted


def set_reaction(db: Session, comment_id: uuid.UUID, user_id: uuid.UUID, *, reacted: bool) -> None:
    """Sets or clears a user's reaction to a comment; repeating either is harmless. Flushes, and the caller commits."""
    if reacted:
        db.execute(
            pg_insert(RecordCommentReaction).values(id=uuid.uuid4(), comment_id=comment_id, user_id=user_id)
            .on_conflict_do_nothing(constraint="uq_record_comment_reactions_comment_user")
        )
    else:
        db.execute(delete(RecordCommentReaction).where(
            RecordCommentReaction.comment_id == comment_id, RecordCommentReaction.user_id == user_id,
        ))


def owner_columns(artefact: object) -> dict[str, uuid.UUID | None]:
    """The owner columns of a record's comment rows: its project, else its organisation (an organisation-owned record).

    Args:
        artefact: A record with `project_id` and, for a type an organisation can own, `organization_id`.
    """
    project_id = getattr(artefact, "project_id", None)
    if project_id is not None:
        return {"project_id": project_id, "organization_id": None}
    return {"project_id": None, "organization_id": getattr(artefact, "organization_id", None)}


def files_of(db: Session, comment_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[FileAsset]]:
    """The files attached to several comments, `{comment id: files in attach order}`, in one statement.

    Args:
        db: Active session (read only).
        comment_ids: The comments; one without files is absent from the result.
    """
    found: dict[uuid.UUID, list[FileAsset]] = {}
    if not comment_ids:
        return found
    for comment_id, asset in db.execute(
        select(RecordCommentFile.comment_id, FileAsset).join(FileAsset, RecordCommentFile.file_id == FileAsset.id)
        .where(RecordCommentFile.comment_id.in_(list(comment_ids)))
        .order_by(FileAsset.created_at, FileAsset.id)
    ).all():
        found.setdefault(comment_id, []).append(asset)
    return found


def drop_files(db: Session, comment_ids: Sequence[uuid.UUID]) -> int:
    """Deletes the stored files attached to the comments (their links go with the comments); returns how many."""
    if not comment_ids:
        return 0
    assets = list(db.scalars(
        select(FileAsset).join(RecordCommentFile, RecordCommentFile.file_id == FileAsset.id)
        .where(RecordCommentFile.comment_id.in_(list(comment_ids))).order_by(FileAsset.id)
    ))
    for asset in assets:
        delete_file(db, asset)
    return len(assets)


async def attach_file(
    db: Session, *, project: Project, owner_project_id: uuid.UUID | None, user: User, artefact_type: str,
    record_id: uuid.UUID, comment_id: uuid.UUID, file: UploadFile, log_filename: bool = True,
) -> FileAsset:
    """Attaches an uploaded file to the user's own comment. The caller commits.

    The file is stored in the record's organisation; an organisation-owned record's file is an organisation shared
    resource, so any member of the organisation may read it.

    Args:
        db: Active session.
        project: The request project (decides the organisation that owns the stored file).
        owner_project_id: The record's project, or `None` for an organisation-owned record.
        user: The uploader; must be the comment's author.
        artefact_type: The commented type.
        record_id: The commented record.
        comment_id: The comment.
        file: The upload.
        log_filename: Whether the audit event carries the filename (off for a record about identifiable people).

    Raises:
        HTTPException: 404 for an unknown comment, 403 when someone else wrote it.
    """
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    if comment.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author may attach a file to it.")
    data = await file.read()
    asset = upload_file(
        db, organization_id=project.organization_id, uploaded_by=user.id, filename=file.filename or "file",
        content_type=file.content_type or "application/octet-stream", data=data,
        is_org_resource=owner_project_id is None,
    )
    db.flush()
    db.add(RecordCommentFile(comment_id=comment.id, file_id=asset.id, uploaded_by=user.id))
    _audit(db, project, user.id, artefact_type, record_id, "comment_file_attached", (
        {"filename": asset.filename} if log_filename else {"file_id": str(asset.id)}
    ))
    return asset


def remove_file(
    db: Session, *, project: Project, user: User, artefact_type: str, record_id: uuid.UUID, comment_id: uuid.UUID,
    file_id: uuid.UUID,
) -> None:
    """Removes a file from the user's own comment and deletes it. The caller commits.

    Raises:
        HTTPException: 404 for an unknown comment or a file not attached to it, 403 when someone else wrote the comment."""
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    if comment.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author may remove its attachments.")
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
    _audit(db, project, user.id, artefact_type, record_id, "comment_file_removed", {"file_id": str(file_id)})


def _audit(
    db: Session, project: Project, actor_id: uuid.UUID, artefact_type: str, record_id: uuid.UUID, action: str,
    detail: dict[str, str | int | bool],
) -> None:
    """Writes one audit event against the record: ids and counts, never the comment text."""
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=action, actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id, detail=detail,
    )


def _pin_in(db: Session, artefact_type: str, record_id: uuid.UUID, pin_id: uuid.UUID) -> RecordCommentPin:
    """The pin of this record (404 for another record's, so ids never cross records)."""
    pin = db.get(RecordCommentPin, pin_id)
    if pin is None or pin.artefact_type != artefact_type or pin.record_id != record_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment thread not found.")
    return pin


def _comment_in(db: Session, artefact_type: str, record_id: uuid.UUID, comment_id: uuid.UUID) -> RecordComment:
    """The comment of this record (404 for another record's)."""
    comment = db.get(RecordComment, comment_id)
    if comment is None or comment.artefact_type != artefact_type or comment.record_id != record_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comment not found.")
    return comment


def add_comment(
    db: Session, *, project: Project, owner_project_id: uuid.UUID | None, user: User, artefact_type: str,
    record_id: uuid.UUID, body: str, pin_id: uuid.UUID | None = None, new_pin: PinSpec | None = None,
) -> RecordComment:
    """Adds a comment: an ordinary one, a reply in an existing thread (`pin_id`), or the first of a new pin
    (`new_pin`). The caller commits.

    Raises:
        HTTPException: 404 for an unknown thread; 422 when both a thread and a new pin are given, the type has no
            drawing, the pin is invalid (`check_pin`) or the record already holds `MAX_COMMENTS_PER_RECORD`."""
    provider = provider_or_404(artefact_type)
    if pin_id is not None and new_pin is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Reply to a thread or start one, not both.")
    total = db.scalar(
        select(func.count()).select_from(RecordComment)
        .where(RecordComment.artefact_type == artefact_type, RecordComment.record_id == record_id)
    ) or 0
    if total >= MAX_COMMENTS_PER_RECORD:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This record has reached its comment limit.")
    owner = _owner(project, owner_project_id)
    pin: RecordCommentPin | None = None
    if pin_id is not None:
        pin = _pin_in(db, artefact_type, record_id, pin_id)
    elif new_pin is not None:
        if not _allows_pins(provider):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This record has no drawing to comment on.")
        check_pin(db, provider, project, record_id, new_pin)
        pin = RecordCommentPin(
            **owner, artefact_type=artefact_type, record_id=record_id, anchor_kind=new_pin.anchor_kind,
            anchor_key=new_pin.anchor_key, x=new_pin.x, y=new_pin.y, created_by=user.id,
        )
        db.add(pin)
        db.flush()
    comment = RecordComment(
        **owner, artefact_type=artefact_type, record_id=record_id, pin_id=pin.id if pin else None,
        author_id=user.id, body=body,
    )
    db.add(comment)
    db.flush()
    _audit(db, project, user.id, artefact_type, record_id, "comment_added", {
        "comment_id": str(comment.id), "pinned": pin is not None, "reply": pin_id is not None,
    })
    queue_comment_notice(db, comment.id)
    return comment


def edit_comment(
    db: Session, *, project: Project, user: User, artefact_type: str, record_id: uuid.UUID, comment_id: uuid.UUID,
    body: str,
) -> RecordComment:
    """Replaces the body of the user's own comment. The caller commits.

    Raises:
        HTTPException: 404 for an unknown comment, 403 when someone else wrote it."""
    provider_or_404(artefact_type)
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    if comment.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author may edit it.")
    comment.body = body
    comment.edited_at = datetime.now(UTC)
    _audit(db, project, user.id, artefact_type, record_id, "comment_edited", {"comment_id": str(comment.id)})
    return comment


def delete_comment(
    db: Session, *, project: Project, user: User, manager: bool, artefact_type: str, record_id: uuid.UUID,
    comment_id: uuid.UUID,
) -> None:
    """Deletes a comment (its author or a manager); the last comment of a thread takes the pin with it. The caller
    commits.

    Raises:
        HTTPException: 404 for an unknown comment, 403 for another person's comment without `manage`."""
    provider_or_404(artefact_type)
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    if not (manager or comment.author_id == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author or a manager may delete it.")
    pin_id = comment.pin_id
    drop_files(db, [comment.id])
    db.delete(comment)
    db.flush()
    emptied = False
    if pin_id is not None and not db.scalar(select(func.count()).select_from(RecordComment).where(RecordComment.pin_id == pin_id)):
        db.execute(delete(RecordCommentPin).where(RecordCommentPin.id == pin_id))
        emptied = True
    _audit(db, project, user.id, artefact_type, record_id, "comment_deleted", {
        "comment_id": str(comment_id), "thread_removed": emptied,
    })


def react(
    db: Session, *, project: Project, user: User, artefact_type: str, record_id: uuid.UUID, comment_id: uuid.UUID,
    reacted: bool,
) -> None:
    """Sets or clears the user's reaction to a comment of the record and audits it (ids only). The caller commits.

    Raises:
        HTTPException: 404 for an unknown comment."""
    provider_or_404(artefact_type)
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    set_reaction(db, comment.id, user.id, reacted=reacted)
    _audit(db, project, user.id, artefact_type, record_id, "comment_reacted" if reacted else "comment_reaction_removed", {
        "comment_id": str(comment.id),
    })


def delete_pin(
    db: Session, *, project: Project, user: User, manager: bool, artefact_type: str, record_id: uuid.UUID,
    pin_id: uuid.UUID,
) -> None:
    """Deletes a whole pinned thread (the pin's creator or a manager). The caller commits.

    Raises:
        HTTPException: 404 for an unknown thread, 403 for someone else's thread without `manage`."""
    provider_or_404(artefact_type)
    pin = _pin_in(db, artefact_type, record_id, pin_id)
    if not (manager or pin.created_by == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the thread's author or a manager may delete it.")
    thread = list(db.scalars(select(RecordComment.id).where(RecordComment.pin_id == pin_id).order_by(RecordComment.id)))
    removed = len(thread)
    drop_files(db, thread)
    db.delete(pin)
    _audit(db, project, user.id, artefact_type, record_id, "comment_thread_deleted", {
        "pin_id": str(pin_id), "comments": removed,
    })


def update_pin(
    db: Session, *, project: Project, user: User, manager: bool, artefact_type: str, record_id: uuid.UUID,
    pin_id: uuid.UUID, spec: PinSpec | None = None, resolved: bool | None = None,
) -> RecordCommentPin:
    """Moves or re-anchors a pin (its creator or a manager) and/or resolves or reopens its thread (anyone who can
    comment). The caller commits.

    Raises:
        HTTPException: 404 for an unknown thread; 403 when moving someone else's pin without `manage`; 422 for an
            invalid position or anchor."""
    provider = provider_or_404(artefact_type)
    pin = _pin_in(db, artefact_type, record_id, pin_id)
    if spec is not None:
        if not (manager or pin.created_by == user.id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the thread's author or a manager may move it.")
        check_pin(db, provider, project, record_id, spec)
        pin.anchor_kind, pin.anchor_key, pin.x, pin.y = spec.anchor_kind, spec.anchor_key, spec.x, spec.y
        _audit(db, project, user.id, artefact_type, record_id, "comment_pin_moved", {
            "pin_id": str(pin.id), "anchor_kind": spec.anchor_kind,
        })
    if resolved is not None and resolved != (pin.resolved_at is not None):
        pin.resolved_at = datetime.now(UTC) if resolved else None
        pin.resolved_by = user.id if resolved else None
        _audit(db, project, user.id, artefact_type, record_id,
               "comment_thread_resolved" if resolved else "comment_thread_reopened", {"pin_id": str(pin.id)})
    return pin


def pin_comment(
    db: Session, *, project: Project, owner_project_id: uuid.UUID | None, user: User, manager: bool,
    artefact_type: str, record_id: uuid.UUID, comment_id: uuid.UUID, spec: PinSpec,
) -> RecordCommentPin:
    """Places an ordinary comment on the drawing (its author or a manager), opening a thread of one. The caller
    commits.

    Raises:
        HTTPException: 404 for an unknown comment; 403 for another person's comment without `manage`; 422 when the
            comment is already in a thread, the type has no drawing or the pin is invalid."""
    provider = provider_or_404(artefact_type)
    comment = _comment_in(db, artefact_type, record_id, comment_id)
    if not (manager or comment.author_id == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the comment's author or a manager may pin it.")
    if comment.pin_id is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That comment is already on the drawing.")
    if not _allows_pins(provider):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This record has no drawing to comment on.")
    check_pin(db, provider, project, record_id, spec)
    pin = RecordCommentPin(
        **_owner(project, owner_project_id), artefact_type=artefact_type, record_id=record_id,
        anchor_kind=spec.anchor_kind, anchor_key=spec.anchor_key, x=spec.x, y=spec.y, created_by=comment.author_id,
    )
    db.add(pin)
    db.flush()
    comment.pin_id = pin.id
    _audit(db, project, user.id, artefact_type, record_id, "comment_pinned", {
        "comment_id": str(comment.id), "pin_id": str(pin.id),
    })
    return pin


@dataclass(frozen=True)
class AnchoredThread:
    """A pinned thread on another record's drawing that is anchored to a box or line: the record it sits on (named by
    the record's own label), the pin and its comments in order."""

    record_type: str
    record_id: uuid.UUID
    record_label: str
    pin: PinRow
    comments: list[CommentRow]


def anchored_threads(
    db: Session, resolver: ArtefactResolver, project: Project, record_id: uuid.UUID, *, viewer_id: uuid.UUID,
) -> list[AnchoredThread]:
    """The pinned threads, across drawings of the project, anchored to a box or line that is `record_id` (a thread on a
    drawing the viewer cannot open is left out). Read in a fixed number of statements, the drawings' labels through
    the resolver.

    Args:
        db: Active session (read only).
        resolver: The viewer's resolver for `project` (decides which drawings they may open).
        project: The request project; only its drawings are read.
        record_id: The element or connection the pins are anchored to.
        viewer_id: The user reading; decides each comment's rights (always read-only here, so they are false).
    """
    pins = list(db.scalars(
        select(RecordCommentPin)
        .where(
            RecordCommentPin.project_id == project.id, RecordCommentPin.anchor_key == str(record_id),
            RecordCommentPin.anchor_kind != "none", RecordCommentPin.artefact_type.in_(list(get_record_comment_providers())),
        )
        .order_by(RecordCommentPin.created_at, RecordCommentPin.id)
    ))
    if not pins:
        return []
    by_type: dict[str, set[uuid.UUID]] = {}
    for pin in pins:
        by_type.setdefault(pin.artefact_type, set()).add(pin.record_id)
    resolver.resolve(by_type)
    pins = [p for p in pins if resolver.visible((p.artefact_type, p.record_id)) is not None]
    if not pins:
        return []
    comments = list(db.scalars(
        select(RecordComment).where(RecordComment.pin_id.in_([p.id for p in pins]))
        .order_by(RecordComment.created_at, RecordComment.id)
    ))
    user_ids = {c.author_id for c in comments if c.author_id} | {p.resolved_by for p in pins if p.resolved_by}
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    rows: dict[uuid.UUID, list[CommentRow]] = {}
    for comment in comments:
        assert comment.pin_id is not None
        rows.setdefault(comment.pin_id, []).append(CommentRow(
            comment=comment, author_display_name=names.get(comment.author_id, "Unknown user") if comment.author_id else "Unknown user",
            can_edit=False, can_delete=False,
        ))
    out: list[AnchoredThread] = []
    for pin in pins:
        summary = resolver.visible((pin.artefact_type, pin.record_id))
        assert summary is not None
        out.append(AnchoredThread(
            record_type=pin.artefact_type, record_id=pin.record_id, record_label=summary.label,
            pin=PinRow(
                pin=pin, comment_count=len(rows.get(pin.id, ())),
                resolved_by_display_name=names.get(pin.resolved_by) if pin.resolved_by else None,
                can_move=False, can_delete=False,
            ),
            comments=rows.get(pin.id, []),
        ))
    return out


def forget_record_comments(db: Session, artefact_type: str, record_id: uuid.UUID) -> None:
    """Removes every comment and pin of a record being deleted (no foreign key reaches a record, so a delete path
    calls this beside `forget_record_placements`), with the files attached to them, and the subscriptions to the
    record. Does not commit."""
    engagement.forget_record_subscriptions(db, artefact_type, record_id)
    drop_files(db, list(db.scalars(
        select(RecordComment.id).where(RecordComment.artefact_type == artefact_type, RecordComment.record_id == record_id)
        .order_by(RecordComment.id)
    )))
    db.execute(delete(RecordComment).where(RecordComment.artefact_type == artefact_type, RecordComment.record_id == record_id))
    db.execute(
        delete(RecordCommentPin).where(RecordCommentPin.artefact_type == artefact_type, RecordCommentPin.record_id == record_id)
    )
