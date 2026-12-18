"""Notifications about an organisation-owned record carry the organisation

Revision ID: 0231
Revises: 0230
Create Date: 2026-12-18

Adds `notifications.organization_id`, set for a notification about a record the organisation owns (it has no
project), so the notification opens the organisation page of the record. Existing rows keep it empty. Guarded so a
database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0231"
down_revision: str | None = "0230"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE notifications ADD COLUMN IF NOT EXISTS organization_id UUID "
        "REFERENCES organizations(id) ON DELETE CASCADE"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE notifications DROP COLUMN IF EXISTS organization_id")
