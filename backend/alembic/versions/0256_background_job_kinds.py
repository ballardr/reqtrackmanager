"""Background jobs of any kind share the report run queue

Revision ID: 0256
Revises: 0255
Create Date: 2026-12-28

Adds `generated_reports.kind` (existing pack runs become `report_pack`, every other row stays `report`) and
`heartbeat_at`, lets the layout columns be empty for a kind that is not a report, widens `output_size` past 2 GiB and
indexes when each organisation's jobs began. The downgrade deletes the rows of the other kinds, which the earlier schema
cannot hold; their stored files are left in storage. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0256"
down_revision: str | None = "0255"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Adds the columns and the index, and marks the existing pack runs."""
    op.execute("ALTER TABLE generated_reports ADD COLUMN IF NOT EXISTS kind VARCHAR(64) NOT NULL DEFAULT 'report'")
    op.execute("UPDATE generated_reports SET kind = 'report_pack' WHERE params->>'kind' = 'pack'")
    op.execute("ALTER TABLE generated_reports ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ")
    for column in ("layout_id", "layout_version", "tree_hash"):
        op.execute(f"ALTER TABLE generated_reports ALTER COLUMN {column} DROP NOT NULL")
    op.execute("ALTER TABLE generated_reports ALTER COLUMN output_size TYPE BIGINT")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_generated_reports_org_started ON generated_reports (organization_id, started_at) "
        "WHERE started_at IS NOT NULL"
    )


def downgrade() -> None:
    """Removes the rows of other kinds, then restores the earlier columns."""
    op.execute("DROP INDEX IF EXISTS ix_generated_reports_org_started")
    op.execute("DELETE FROM generated_reports WHERE kind NOT IN ('report', 'report_pack') OR output_size > 2147483647")
    op.execute("ALTER TABLE generated_reports ALTER COLUMN output_size TYPE INTEGER")
    for column in ("layout_id", "layout_version", "tree_hash"):
        op.execute(f"ALTER TABLE generated_reports ALTER COLUMN {column} SET NOT NULL")
    op.execute("ALTER TABLE generated_reports DROP COLUMN IF EXISTS heartbeat_at")
    op.execute("ALTER TABLE generated_reports DROP COLUMN IF EXISTS kind")
