"""
Module: models.scheduled_run

`ScheduledRun`: when a recurring piece of installation-wide work last ran and whether a process is running it, so the
schedule survives a restart and one process runs it (`services.scheduled_runs`). One row per piece of work. Rows describe
the installation, belong to no organisation or project and so are in no export bundle.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ScheduledRun(Base):
    """The schedule of one recurring piece of work.

    Attributes:
        key: The work's name.
        last_run_at: The time the last completed run counts from (UTC); `None` until one completes.
        claimed_at: When the process running it now last showed progress (UTC); `None` while nobody runs it.
    """

    __tablename__ = "scheduled_runs"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
