"""System Architecture: a new diagram's lines default to curved

Revision ID: 0219
Revises: 0218
Create Date: 2026-12-05

Changes the column default of `line_shape` on `architecture_diagrams` and `architecture_state_machine_diagrams` from
`straight` to `curved`. Existing diagrams keep the shape they were stored with.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0219"
down_revision: str | None = "0218"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("architecture_diagrams", "architecture_state_machine_diagrams")


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN line_shape SET DEFAULT 'curved'")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN line_shape SET DEFAULT 'straight'")
