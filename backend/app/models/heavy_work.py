"""
Module: models.heavy_work

What the limit on each organisation's heavy work counts (`services.heavy_work`): the operations running at this moment, in
any process, and how many were refused in each recent hour.

Design decisions: neither table refers to `organizations` by foreign key, because the check would wait for a transaction
that holds the organisation's row; a row of a deleted organisation lapses within a minute, a refusal count within a day. Both
hold counts and keys only.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class HeavyOperation(Base):
    """One heavy operation at work for an organisation. Its place lapses when `heartbeat_at` stops moving.

    Attributes:
        organization_id: Whose place it takes.
        kind: What it is: export, import, report, check or matrix.
        started_at / heartbeat_at: When it began, and when its process last said it is alive.
    """

    __tablename__ = "heavy_operations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HeavyWorkRefusal(Base):
    """How many requests of an organisation were refused in one hour because it was at its limit."""

    __tablename__ = "heavy_work_refusals"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    refused: Mapped[int] = mapped_column(Integer, nullable=False)
