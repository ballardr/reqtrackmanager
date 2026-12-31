"""Stored schedule of recurring installation-wide work

Revision ID: 0255
Revises: 0254
Create Date: 2026-12-28

Creates `scheduled_runs`. It starts empty, so the first check after the upgrade finds each piece of work due.
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0255"
down_revision: str | None = "0254"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Creates the table."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS scheduled_runs (
            key VARCHAR(100) PRIMARY KEY,
            last_run_at TIMESTAMPTZ,
            claimed_at TIMESTAMPTZ
        )
        """
    )


def downgrade() -> None:
    """Drops the table."""
    op.execute("DROP TABLE IF EXISTS scheduled_runs")
