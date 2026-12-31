"""Configuration applications: which value of a project setting a governance profile last applied

Revision ID: 0247
Revises: 0246
Create Date: 2026-12-21

Creates `configuration_applications`, one row per project and setting. Guarded so a database built from the current
models passes. The downgrade drops the table.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0247"
down_revision: str | None = "0246"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS configuration_applications (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            setting_key VARCHAR(160) NOT NULL,
            value JSONB NOT NULL,
            CONSTRAINT uq_configuration_applications_project_setting UNIQUE (project_id, setting_key)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_configuration_applications_project_id ON configuration_applications (project_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS configuration_applications")
