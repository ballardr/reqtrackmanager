"""System Architecture: folders for state machine diagrams

Revision ID: 0258
Revises: 0257
Create Date: 2026-12-29

Adds `architecture_state_machine_diagrams.folder_id`, the folder of the project's `diagram` tree (shared with block
diagrams) a state machine diagram is filed in. None is filed on upgrade, so each stays at the top level.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0258"
down_revision: str | None = "0257"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Adds the column and its index."""
    op.execute(
        "ALTER TABLE architecture_state_machine_diagrams ADD COLUMN IF NOT EXISTS folder_id UUID "
        "REFERENCES architecture_folders(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_architecture_state_machine_diagrams_folder_id "
        "ON architecture_state_machine_diagrams (folder_id)"
    )


def downgrade() -> None:
    """Removes the column; every state machine diagram returns to the top level."""
    op.execute("DROP INDEX IF EXISTS ix_architecture_state_machine_diagrams_folder_id")
    op.execute("ALTER TABLE architecture_state_machine_diagrams DROP COLUMN IF EXISTS folder_id")
