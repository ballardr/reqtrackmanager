"""Settings for roles that also carry another module's roles

Revision ID: 0260
Revises: 0259
Create Date: 2026-12-31

Adds the choice of an organisation and of a project for each link between the roles of two modules
(`models.module_role`). No row means the default of the link, so nothing is stored for existing organisations. Guarded so
a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0260"
down_revision: str | None = "0259"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS organization_module_role_links (
        organization_id UUID NOT NULL,
        module_key VARCHAR(100) NOT NULL,
        link_key VARCHAR(100) NOT NULL,
        enabled BOOLEAN NOT NULL,
        updated_by UUID,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (organization_id, module_key, link_key),
        FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
        FOREIGN KEY (updated_by) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_organization_module_role_links_organization_id "
    "ON organization_module_role_links (organization_id)",
    """
    CREATE TABLE IF NOT EXISTS project_module_role_links (
        project_id UUID NOT NULL,
        module_key VARCHAR(100) NOT NULL,
        link_key VARCHAR(100) NOT NULL,
        enabled BOOLEAN NOT NULL,
        updated_by UUID,
        id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (project_id, module_key, link_key),
        FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE,
        FOREIGN KEY (updated_by) REFERENCES users (id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_project_module_role_links_project_id ON project_module_role_links (project_id)",
)

#: The new tables, each after those it refers to.
_TABLES = (
    "organization_module_role_links",
    "project_module_role_links",
)


def upgrade() -> None:
    """Adds the two settings tables."""
    for statement in _STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    """Removes the settings; roles granted directly are untouched."""
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
