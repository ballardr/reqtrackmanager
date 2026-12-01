"""Organisation audit log: the organisation control flag and index of the audit trail

Revision ID: 0214
Revises: 0213
Create Date: 2026-12-01

`audit_events.organization_control` marks an organisation control that names a project (an exemption from a lifecycle or
approval separation requirement), which the organisation audit log lists beside the events that name no project; the
index serves that log. Existing exemption events are flagged. No other column of an existing event changes, and an event
replayed from a bundle is never flagged. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0214"
down_revision: str | None = "0213"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS organization_control BOOLEAN NOT NULL DEFAULT false")
    op.execute("CREATE INDEX IF NOT EXISTS ix_audit_events_org_time ON audit_events (organization_id, created_at)")
    op.execute(
        """
        UPDATE audit_events SET organization_control = true
        WHERE project_id IS NOT NULL AND organization_id IS NOT NULL
          AND entity_type IN ('lifecycle_settings', 'approval_separation')
          AND action IN ('exemption_added', 'exemption_removed', 'skip_exemption_added', 'skip_exemption_removed')
          AND NOT coalesce(jsonb_exists(detail, 'imported_from_bundle'), false)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_audit_events_org_time")
    op.execute("ALTER TABLE audit_events DROP COLUMN IF EXISTS organization_control")
