"""Configuration requirements: the modules and configuration checks a profile or a project requires of a project

Revision ID: 0246
Revises: 0245
Create Date: 2026-12-20

Creates `governance_configuration_requirements`, one row per owner (a profile or a project), kind (`module`, `check` or
`setting`), key and part. A `setting` row carries the required value and an enforcement (`check`, `apply` or `lock`).
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0246"
down_revision: str | None = "0245"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_configuration_requirements (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            kind VARCHAR(16) NOT NULL,
            key VARCHAR(128) NOT NULL,
            sub_component VARCHAR(64),
            level VARCHAR(16) NOT NULL DEFAULT 'required',
            value JSONB,
            enforcement VARCHAR(8) NOT NULL DEFAULT 'check',
            CONSTRAINT ck_governance_configuration_requirements_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_configuration_requirements_profile_id "
        "ON governance_configuration_requirements (profile_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_configuration_requirements_project_id "
        "ON governance_configuration_requirements (project_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_configuration_requirements_profile "
        "ON governance_configuration_requirements (profile_id, kind, key, sub_component) NULLS NOT DISTINCT "
        "WHERE profile_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_configuration_requirements_project "
        "ON governance_configuration_requirements (project_id, kind, key, sub_component) NULLS NOT DISTINCT "
        "WHERE project_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS governance_configuration_requirements")
