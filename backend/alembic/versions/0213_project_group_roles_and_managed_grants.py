"""Module and custom roles of project groups, and the records of requirement-owned group access

Revision ID: 0213
Revises: 0212
Create Date: 2026-12-01

`project_group_module_roles` and `project_group_custom_role_grants` give a project group the roles an organisation group
can already hold. `managed_grants` records the group presence and roles a registered requirement owns in a project, and
`managed_project_groups` which project group a requirement that defines its own group uses. No existing access changes.
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0213"
down_revision: str | None = "0212"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COMMON = (
    "id UUID PRIMARY KEY DEFAULT gen_random_uuid(), "
    "created_at TIMESTAMPTZ NOT NULL DEFAULT now(), "
    "updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS project_group_module_roles (
            {_COMMON},
            project_group_id UUID NOT NULL REFERENCES project_groups(id) ON DELETE CASCADE,
            module_key VARCHAR(100) NOT NULL,
            role_key VARCHAR(100) NOT NULL,
            granted_by UUID REFERENCES users(id),
            CONSTRAINT project_group_module_roles_project_group_id_module_key_role_key_key
                UNIQUE (project_group_id, module_key, role_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_project_group_module_roles_project_group_id "
        "ON project_group_module_roles (project_group_id)"
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS project_group_custom_role_grants (
            {_COMMON},
            project_group_id UUID NOT NULL REFERENCES project_groups(id) ON DELETE CASCADE,
            custom_role_id UUID NOT NULL REFERENCES custom_role_definitions(id) ON DELETE CASCADE,
            granted_by UUID REFERENCES users(id),
            CONSTRAINT project_group_custom_role_grants_project_group_id_custom_ro_key
                UNIQUE (project_group_id, custom_role_id)
        )
        """
    )
    for column in ("project_group_id", "custom_role_id"):
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_project_group_custom_role_grants_{column} "
            f"ON project_group_custom_role_grants ({column})"
        )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS managed_grants (
            {_COMMON},
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            source_key VARCHAR(100) NOT NULL,
            requirement_id UUID NOT NULL,
            source_name VARCHAR(200) NOT NULL,
            group_type VARCHAR(16) NOT NULL,
            group_id UUID NOT NULL,
            kind VARCHAR(16) NOT NULL,
            role_key VARCHAR(200) NOT NULL DEFAULT '',
            preexisting BOOLEAN NOT NULL DEFAULT false,
            CONSTRAINT uq_managed_grants
                UNIQUE (project_id, source_key, requirement_id, group_type, group_id, kind, role_key)
        )
        """
    )
    for column in ("project_id", "group_id"):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_managed_grants_{column} ON managed_grants ({column})")
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS managed_project_groups (
            {_COMMON},
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            source_key VARCHAR(100) NOT NULL,
            source_id UUID NOT NULL,
            requirement_id UUID NOT NULL,
            requested_name VARCHAR(255) NOT NULL,
            project_group_id UUID NOT NULL REFERENCES project_groups(id) ON DELETE CASCADE,
            CONSTRAINT uq_managed_project_groups_requirement UNIQUE (project_id, source_key, requirement_id),
            CONSTRAINT uq_managed_project_groups_group UNIQUE (project_group_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_managed_project_groups_project_id ON managed_project_groups (project_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS managed_project_groups")
    op.execute("DROP TABLE IF EXISTS managed_grants")
    op.execute("DROP TABLE IF EXISTS project_group_custom_role_grants")
    op.execute("DROP TABLE IF EXISTS project_group_module_roles")
