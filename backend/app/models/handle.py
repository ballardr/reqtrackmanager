"""
Module: models.handle

A person's handle in one organisation (`@vanbergj`): short, unique within the organisation and never given to anyone
else once taken.

Design decisions:
- A row per handle ever held: the person's current handle has `released_at` null and `handle` set; a handle the person
  gave up, or that was erased, keeps only `handle_hash`, so the name is not reissued and is no longer readable.
- `handle_hash` is a keyed hash of the organisation and the handle (`services.handles.hash_handle`), unique per
  organisation, so uniqueness is one database constraint whether the handle is current or released.
- `user_id` is cleared (not the row deleted) when a person is erased, for the same reason.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, event, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class OrganizationHandle(UUIDPKMixin, TimestampMixin, Base):
    """One handle held, or once held, by a person in an organisation.

    Attributes:
        organization_id: The organisation the handle is unique in.
        user_id: The person; null once erased.
        handle: The lower-case handle while current; null once released or erased.
        handle_hash: Keyed hash of the organisation and the handle, kept for ever so the handle is not reissued.
        source: How the handle was made: `generated` (from the organisation's rule and the stored name parts),
            `guessed` (from a display name split in two, as no name parts were stored) or `manual` (typed by the
            person or an administrator).
        released_at: When the handle stopped being the person's current one; null while current.
    """

    __tablename__ = "organization_handles"
    __table_args__ = (
        UniqueConstraint("organization_id", "handle_hash", name="uq_organization_handles_hash"),
        Index(
            "uq_organization_handles_current", "organization_id", "user_id", unique=True,
            postgresql_where=text("released_at IS NULL AND user_id IS NOT NULL"),
        ),
        Index("ix_organization_handles_user", "user_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    handle: Mapped[str | None] = mapped_column(String(32), nullable=True)
    handle_hash: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(12), default="generated")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --- Session hook -----------------------------------------------------------------------------------------------
# Every new organisation membership (`UserOrgRole`) gives the person a handle in that organisation, whichever code path
# added it. The hook collects the new memberships after a flush and, once the flush has finished, hands them to
# `services.handles.ensure_handle`; the rows it adds are written by the flush that the commit runs next.

_PENDING_KEY = "handles_pending_memberships"


def _collect_new_memberships(session: Session, _flush_context: object) -> None:
    """Remembers the `(organisation, user)` pairs of memberships written by this flush."""
    from app.models.organization import UserOrgRole

    pairs = {(o.organization_id, o.user_id) for o in session.new if isinstance(o, UserOrgRole)}
    if pairs:
        session.info.setdefault(_PENDING_KEY, set()).update(pairs)


def _give_new_members_handles(session: Session, _flush_context: object) -> None:
    """Generates handles for the memberships collected by `_collect_new_memberships`."""
    pairs: set[tuple[uuid.UUID, uuid.UUID]] = session.info.pop(_PENDING_KEY, set())
    if not pairs:
        return
    from app.services import handles

    chosen: dict[uuid.UUID, set[str]] = {}
    for organization_id, user_id in sorted(pairs, key=lambda p: (str(p[0]), str(p[1]))):
        handles.ensure_handle(session, organization_id, user_id, chosen.setdefault(organization_id, set()))


event.listen(Session, "after_flush", _collect_new_memberships)
event.listen(Session, "after_flush_postexec", _give_new_members_handles)
