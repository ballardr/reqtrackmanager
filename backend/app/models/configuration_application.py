"""
Module: models.configuration_application

Remembers that a governance profile applied a value of a project setting to a project.

Responsibilities:
- `ConfigurationApplication`: one row per project and setting, holding the value last applied.

Design decisions:
- An `apply` requirement writes the required value once and leaves the project free to change it afterwards. The row is
  what tells a later reconciliation that the value was already applied, so the project's later choice is not overwritten;
  a different required value, or an explicit "Apply now" that clears the row, applies again.
- The row is derived state: it is neither exported with a project nor copied from a template, and a project that has none
  is applied to the next time it is reconciled.
- `setting_key` is the registry key (`<module>:<setting>`), a plain string, so a module's setting needs no core change.
- The value is configuration (a rule, a model key, a terminology word), never a secret or Restricted-classified data.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin


class ConfigurationApplication(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The value of one setting a profile last applied to one project.

    Attributes:
        project_id: The project; the row goes with it.
        setting_key: The setting's registry key.
        value: The value applied (a string, a list or a mapping, as the setting stores it).
    """

    __tablename__ = "configuration_applications"
    __table_args__ = (UniqueConstraint("project_id", "setting_key", name="uq_configuration_applications_project_setting"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True,
    )
    setting_key: Mapped[str] = mapped_column(String(160))
    value: Mapped[Any] = mapped_column(JSONB)
