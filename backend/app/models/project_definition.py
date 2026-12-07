"""
Module: models.project_definition

Whether a project shares its own policy of one kind with the child projects that may not define their own.

Design decisions:
- `kind` is a registered string (`services.project_definitions`), never a closed enum a module would have to hand-edit.
- A project shares by default; a row is stored only while it does not.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin

DEFINITION_KIND_MAX_LENGTH = 40


class ProjectDefinitionWithheld(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One kind of policy a project does not share with its child projects.

    Attributes:
        project_id: The project whose rows are withheld.
        kind: The registered definition kind.
    """

    __tablename__ = "project_definition_withheld"
    __table_args__ = (UniqueConstraint("project_id", "kind", name="uq_project_definition_withheld"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(DEFINITION_KIND_MAX_LENGTH))
