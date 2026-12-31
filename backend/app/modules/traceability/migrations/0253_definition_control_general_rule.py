"""The control of what projects define has a general rule

Revision ID: 0253
Revises: 0252
Create Date: 2026-12-26

Adds `allowed` to `governance_definition_restrictions`, so a row can allow a kind of policy as well as refuse it. The row of
kind `*` is the organisation's general rule, which every kind without a row of its own takes. Every existing row is a
refusal, and an organisation with no general row allows every kind.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0253"
down_revision: str | None = "0252"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Adds the column; existing rows keep refusing their kind."""
    # A database built from the current models already has the column.
    op.execute(
        "ALTER TABLE governance_definition_restrictions ADD COLUMN IF NOT EXISTS allowed BOOLEAN NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    """Removes the general rules and the rows that allow a kind, then the column."""
    op.execute("DELETE FROM governance_definition_restrictions WHERE allowed OR kind = '*'")
    op.execute("ALTER TABLE governance_definition_restrictions DROP COLUMN IF EXISTS allowed")
