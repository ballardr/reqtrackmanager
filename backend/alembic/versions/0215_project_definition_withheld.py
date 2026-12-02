"""Project definition sharing: the kinds of policy a project does not share with its child projects

Revision ID: 0215
Revises: 0214
Create Date: 2026-12-01

Creates `project_definition_withheld`. A project shares its own policy with child projects unless a row says otherwise,
so the table starts empty. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0215"
down_revision: str | None = "0214"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_definition_withheld (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            kind VARCHAR(40) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_project_definition_withheld UNIQUE (project_id, kind)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_definition_withheld_project_id ON project_definition_withheld (project_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS project_definition_withheld")
