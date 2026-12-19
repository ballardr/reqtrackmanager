"""Traceability rules choose where a Required rule is enforced

Revision ID: 0234
Revises: 0233
Create Date: 2026-12-19

A rule may name the points at which an unmet Required rule refuses something (a stage baseline, a manual baseline, a
person's approval, an automated approval). A null list is every point the baseline policy enables, so every existing rule
keeps its meaning. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0234"
down_revision: str | None = "0233"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE governance_traceability_rules ADD COLUMN IF NOT EXISTS enforce_at JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE governance_traceability_rules DROP COLUMN IF EXISTS enforce_at")
