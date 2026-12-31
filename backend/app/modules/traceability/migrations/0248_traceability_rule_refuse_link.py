"""Traceability rules may refuse a link that breaks them when it is made

Revision ID: 0248
Revises: 0247
Create Date: 2026-12-20

A Required rule with a maximum can refuse a link that would exceed it at the moment the link is made. A rule that exists
before this change keeps the option off, so no link that is valid today is refused after an upgrade. Guarded so a database
built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0248"
down_revision: str | None = "0247"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE governance_traceability_rules ADD COLUMN IF NOT EXISTS refuse_link BOOLEAN NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE governance_traceability_rules DROP COLUMN IF EXISTS refuse_link")
