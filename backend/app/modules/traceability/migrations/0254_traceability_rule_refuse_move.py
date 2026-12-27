"""Traceability rules can refuse a change of status

Revision ID: 0254
Revises: 0253
Create Date: 2026-12-27

Adds `refuse_move` (a Blocking rule also refuses a record's move forward on its state path while the record does not meet
it) and `refuse_move_states` (the states whose entry is checked; null is every forward move) to
`governance_traceability_rules`. Every existing rule keeps refusing no move. Widens
`governance_configuration_requirements.sub_component`, which also holds the name of a sub-type a row requires.
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0254"
down_revision: str | None = "0253"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Adds both columns, with existing rules refusing no move, and widens the part of a configuration requirement."""
    op.execute(
        "ALTER TABLE governance_traceability_rules ADD COLUMN IF NOT EXISTS refuse_move BOOLEAN NOT NULL DEFAULT false"
    )
    op.execute("ALTER TABLE governance_traceability_rules ADD COLUMN IF NOT EXISTS refuse_move_states JSONB")
    op.execute("ALTER TABLE governance_configuration_requirements ALTER COLUMN sub_component TYPE VARCHAR(128)")


def downgrade() -> None:
    """Removes both columns and the sub-type rows, which the narrower column's version cannot read."""
    op.execute("DELETE FROM governance_configuration_requirements WHERE kind = 'type'")
    op.execute("ALTER TABLE governance_configuration_requirements ALTER COLUMN sub_component TYPE VARCHAR(64)")
    op.execute("ALTER TABLE governance_traceability_rules DROP COLUMN IF EXISTS refuse_move_states")
    op.execute("ALTER TABLE governance_traceability_rules DROP COLUMN IF EXISTS refuse_move")
