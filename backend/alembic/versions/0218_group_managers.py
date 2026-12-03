"""Group managers: users and groups that maintain a group's members

Revision ID: 0218
Revises: 0217
Create Date: 2026-12-03

Adds `group_managers`, one table for organisation groups and project groups. No group has a manager after the upgrade.
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0218"
down_revision: str | None = "0217"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS group_managers (
            id UUID PRIMARY KEY,
            org_group_id UUID REFERENCES org_groups(id) ON DELETE CASCADE,
            project_group_id UUID REFERENCES project_groups(id) ON DELETE CASCADE,
            manager_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
            manager_org_group_id UUID REFERENCES org_groups(id) ON DELETE CASCADE,
            manager_project_group_id UUID REFERENCES project_groups(id) ON DELETE CASCADE,
            may_appoint BOOLEAN NOT NULL DEFAULT false,
            appointed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_group_manager_exactly_one_group
                CHECK ((org_group_id IS NOT NULL)::int + (project_group_id IS NOT NULL)::int = 1),
            CONSTRAINT ck_group_manager_exactly_one_manager
                CHECK ((manager_user_id IS NOT NULL)::int + (manager_org_group_id IS NOT NULL)::int
                       + (manager_project_group_id IS NOT NULL)::int = 1),
            CONSTRAINT ck_group_manager_org_group_no_project_group
                CHECK (org_group_id IS NULL OR manager_project_group_id IS NULL)
        )
        """
    )
    for column in (
        "org_group_id", "project_group_id", "manager_user_id", "manager_org_group_id", "manager_project_group_id",
    ):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_group_managers_{column} ON group_managers ({column})")
    unique_indexes = {
        "uq_group_manager_org_user": ("org_group_id", "manager_user_id"),
        "uq_group_manager_org_group": ("org_group_id", "manager_org_group_id"),
        "uq_group_manager_project_user": ("project_group_id", "manager_user_id"),
        "uq_group_manager_project_org_group": ("project_group_id", "manager_org_group_id"),
        "uq_group_manager_project_project_group": ("project_group_id", "manager_project_group_id"),
    }
    for name, (group_column, manager_column) in unique_indexes.items():
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON group_managers ({group_column}, {manager_column}) "
            f"WHERE {group_column} IS NOT NULL AND {manager_column} IS NOT NULL"
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS group_managers")
