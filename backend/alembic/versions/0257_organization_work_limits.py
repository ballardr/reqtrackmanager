"""A limit on each organisation's heavy work, and "no limit" for storage

Revision ID: 0257
Revises: 0256
Create Date: 2026-12-28

Adds the organisation's own work limit and the server default (both empty: an upgraded deployment has no limit), an
explicit "no limit" for work and for storage, and the two tables the limit counts in (`models.heavy_work`). Guarded so a
database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0257"
down_revision: str | None = "0256"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Adds the columns and the tables."""
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS work_limit INTEGER")
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS work_limit_unlimited BOOLEAN NOT NULL DEFAULT false")
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS storage_quota_unlimited BOOLEAN NOT NULL DEFAULT false")
    op.execute("ALTER TABLE server_settings ADD COLUMN IF NOT EXISTS default_work_limit INTEGER")
    op.execute(
        "CREATE TABLE IF NOT EXISTS heavy_operations (id UUID PRIMARY KEY, organization_id UUID NOT NULL, kind VARCHAR(16) NOT NULL, "
        "started_at TIMESTAMPTZ NOT NULL DEFAULT now(), heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_heavy_operations_organization_id ON heavy_operations (organization_id)")
    op.execute(
        "CREATE TABLE IF NOT EXISTS heavy_work_refusals (organization_id UUID NOT NULL, hour TIMESTAMPTZ NOT NULL, "
        "refused INTEGER NOT NULL, PRIMARY KEY (organization_id, hour))"
    )


def downgrade() -> None:
    """Removes the limits; an organisation set to no storage limit follows the server default again."""
    op.execute("DROP TABLE IF EXISTS heavy_work_refusals")
    op.execute("DROP TABLE IF EXISTS heavy_operations")
    op.execute("ALTER TABLE server_settings DROP COLUMN IF EXISTS default_work_limit")
    for column in ("storage_quota_unlimited", "work_limit_unlimited", "work_limit"):
        op.execute(f"ALTER TABLE organizations DROP COLUMN IF EXISTS {column}")
